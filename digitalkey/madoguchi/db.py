# SPDX-License-Identifier: AGPL-3.0-or-later
"""窓口のサーバーの SQLite(窓口仕様書 3.3)。表を作る SQL、DB の開き方、時刻の形。

標準ライブラリだけで書いています。サーバー(server.py)と運営者の命令(unei.py)が使います。毎朝の一覧
(deploy/madoguchi/toiawase_daily.py)は digitalkey を import せず、この表の形を前提に読むだけです。
表の形を変える時は、窓口仕様書 3.3 を先に直します。
"""
from __future__ import annotations

import os
import secrets
import sqlite3
import string
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

KINDS = ("質問", "相談", "教室", "そのほか")
STATUSES = ("新しい", "返事済み", "閉じた")
NUMBER_CHARS = string.ascii_lowercase + string.digits
NUMBER_LEN = 15

SCHEMA = """
CREATE TABLE IF NOT EXISTS kouza (
    number TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    sub TEXT NOT NULL,
    email TEXT NOT NULL DEFAULT '',
    created TEXT NOT NULL,
    last_signin TEXT NOT NULL,
    UNIQUE (provider, sub));
CREATE TABLE IF NOT EXISTS fuda (
    hash TEXT PRIMARY KEY,
    number TEXT NOT NULL REFERENCES kouza(number) ON DELETE CASCADE,
    expires TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS toiawase (
    id TEXT PRIMARY KEY,
    number TEXT NOT NULL REFERENCES kouza(number) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    reply INTEGER NOT NULL,
    status TEXT NOT NULL,
    created TEXT NOT NULL,
    updated TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS toiawase_number ON toiawase (number, created);
CREATE INDEX IF NOT EXISTS toiawase_status ON toiawase (status, created);
CREATE TABLE IF NOT EXISTS shoukai (
    number TEXT PRIMARY KEY REFERENCES kouza(number) ON DELETE CASCADE,
    issuer TEXT NOT NULL,
    made_at TEXT NOT NULL,
    sheet TEXT NOT NULL,
    placed TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS signin (
    state TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    nonce TEXT NOT NULL,
    next TEXT NOT NULL,
    bind TEXT NOT NULL,
    created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hikikae (
    hash TEXT PRIMARY KEY,
    number TEXT NOT NULL REFERENCES kouza(number) ON DELETE CASCADE,
    bind TEXT NOT NULL,
    created TEXT NOT NULL);
"""


def stamp(t: float) -> str:
    """UNIX の秒を、UTC の `YYYY-MM-DDTHH:MM:SSZ` にする(表の時刻の形)。"""
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def day(t: float) -> str:
    """UNIX の秒を、UTC の `YYYY-MM-DD` にする(口座の last_signin)。"""
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")


def new_number() -> str:
    """窓口の番号(と問い合わせの id): 小文字の英字と数字の 15 文字の乱数(窓口仕様書 3.4)。"""
    return "".join(secrets.choice(NUMBER_CHARS) for _ in range(NUMBER_LEN))


class DBError(Exception):
    """DB のファイルを開けない、権限が広い。文に中身を入れない。"""


def check_private(path: Path, what: str) -> None:
    """持ち主のほか(群とほか)に読み書き実行のどれかがあれば DBError。"""
    try:
        st = os.stat(path)
    except OSError:
        raise DBError(f"{what}が読めません({path})") from None
    if st.st_mode & 0o077:
        raise DBError(f"{what}の権限が広すぎます。chmod 600 にしてください({path})")


class Store:
    """一つの SQLite のつなぎを、サーバーのスレッドで共に使う(一度に一つの文)。"""

    def __init__(self, path: str | os.PathLike, create: bool = True) -> None:
        path = Path(path)
        if path.exists():
            check_private(path, "DB のファイル")
        elif create:
            try:
                os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            except OSError:
                raise DBError(f"DB のファイルを作れません({path})") from None
        else:
            raise DBError(f"DB のファイルが読めません({path})")
        self.path = path
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)

    def one(self, sql: str, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchone()

    def all(self, sql: str, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def run(self, sql: str, args=()) -> int:
        with self.lock:
            return self.db.execute(sql, args).rowcount

    @contextmanager
    def tx(self):
        """一つのトランザクション。中で例外が出たら戻す。"""
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")

    def close(self) -> None:
        with self.lock:
            self.db.close()


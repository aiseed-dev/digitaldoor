#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""毎朝の一覧。窓口(お問い合わせと照会)に届いた、扱いが「新しい」のお問い合わせの件数と、一件ごとの日時・種類・件名を
標準出力に出す(窓口仕様書 9 章)。

deb2 で動かすサイトの運用の道具です。Python の標準ライブラリだけで動き(入れる物は無い)、deb2 の公開のクローン
(~/dev/digitaldoor)の .venv の python で動かします。digitalkey は import しません。

    .venv/bin/python deploy/madoguchi/toiawase_daily.py --db ~/.local/share/madoguchi/madoguchi.db

窓口のサーバーと同じ deb2 の SQLite を、読むだけの形(mode=ro)で開きます。ネットワーク、口座、札を使いません。
窓口のサーバーと同じ OS の利用者で動かします(SQLite の -wal と -shm のファイルを読むため)。

出す形:

    新しいお問い合わせ 2 件(2026-11-12 07:00 現在)
    2026-11-11 21:03<TAB>質問<TAB>件名の文
    2026-11-12 06:40<TAB>教室<TAB>件名の文

  - 一行目の時刻と、一件ごとの受けた日時は、動かしたコンピューターの地方時です。並びは古い順です。
  - 件名と種類の改行、タブ、制御文字は空白に直し、80 文字を超える件名は 80 文字で切って「…」を付けます。
  - 0 件の時は `新しいお問い合わせはありません(<時刻> 現在)` の一行です。
  - 本文、メールアドレス、窓口の番号、id は出しません。中身は運営者の命令 `digitalkey madoguchi toiawase show` で読みます。

終了コード: 0 読めた(0 件を含む)、1 止まった(DB のファイルが無い、読めない、表が無い)、2 引数の誤り。
エラーは `エラー: ` で始まる行で標準エラーに出し(deploy/web/crontab.example の監視の決まりと同じ)、
追跡は --debug の時だけ出します。
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import traceback
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

SUBJECT_MAX = 80        # 件名を切る長さ(文字)
SHOWN = "%Y-%m-%d %H:%M"
NEW = "新しい"


class Stop(Exception):
    """利用者に見せる短いエラーで止まる。"""


def clean(text, limit: int | None = None) -> str:
    """改行、タブ、制御文字(Unicode の C で始まる種類)を空白に直し、limit を超えれば切って「…」を付ける。"""
    s = "".join(" " if unicodedata.category(c).startswith("C") else c for c in str(text or ""))
    if limit is not None and len(s) > limit:
        s = s[:limit] + "…"
    return s


def when(created) -> str:
    """表の created(UTC、`YYYY-MM-DDTHH:MM:SSZ`)を地方時の `YYYY-MM-DD HH:MM` に。読めなければ ?。"""
    try:
        d = datetime.strptime(str(created or ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return "?"
    return d.astimezone().strftime(SHOWN)


def read_new(path: Path) -> list[tuple]:
    """扱いが 新しい のお問い合わせの (created, kind, subject) を、受けた順に読む。読むだけの形で開く。"""
    if not path.is_file():
        raise Stop(f"DB のファイルが読めません({path})")
    try:
        con = sqlite3.connect(f"file:{quote(str(path.resolve()))}?mode=ro", uri=True)
    except sqlite3.Error:
        raise Stop(f"DB のファイルが読めません({path})") from None
    try:
        return con.execute("SELECT created, kind, subject FROM toiawase WHERE status = ? ORDER BY created, rowid",
                           (NEW,)).fetchall()
    except sqlite3.OperationalError:
        raise Stop(f"お問い合わせの表が読めません({path})") from None
    finally:
        con.close()


def run(args) -> int:
    rows = read_new(Path(os.path.expanduser(args.db)))
    now = datetime.now().strftime(SHOWN)
    if not rows:
        print(f"新しいお問い合わせはありません({now} 現在)")
        return 0
    print(f"新しいお問い合わせ {len(rows)} 件({now} 現在)")
    for created, kind, subject in rows:
        print(f"{when(created)}\t{clean(kind)}\t{clean(subject, SUBJECT_MAX)}")
    return 0


def build() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="toiawase_daily.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True, help="窓口のサーバーの SQLite のファイル(読むだけ)")
    ap.add_argument("--debug", action="store_true", help="失敗の時、例外の追跡も出す")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build().parse_args(argv)
    try:
        return run(args)
    except Stop as e:
        if args.debug:
            traceback.print_exc()
        sys.stderr.write(f"エラー: {e}\n")
        return 1
    except Exception as e:   # 思っていなかった誤り。種類だけを出す
        if args.debug:
            traceback.print_exc()
        sys.stderr.write(f"エラー: 思っていなかった誤りで止まりました({type(e).__name__})\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())

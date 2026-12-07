"""窓口仕様書 9 章、3.7、11.3: 毎朝の一覧(deploy/madoguchi/toiawase_daily.py)と運営者の命令。

DB はサーバーの表を作る働き(digitalkey.madoguchi.db.Store)で作り、架空の問い合わせを入れる。
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import socket
import sqlite3

import pytest

from madoguchi_common import REPO, Result

T_OLD, T_MID, T_NEW = "2026-12-01T00:03:00Z", "2026-12-01T21:40:00Z", "2026-12-02T01:00:00Z"


def _daily_module():
    spec = importlib.util.spec_from_file_location("toiawase_daily", REPO / "deploy/madoguchi/toiawase_daily.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    """口座二つ、問い合わせ三つ(新しい 二つ、返事済み 一つ)、コピー一枚の DB。サーバーと同じく作って閉じる。"""
    from digitalkey.madoguchi.db import Store
    monkeypatch.setenv("TZ", "UTC")
    import time
    time.tzset()
    path = tmp_path / "madoguchi.db"
    s = Store(path)
    s.run("INSERT INTO kouza VALUES ('hana00000000001', 'google', 'g-hana', 'hana@example.jp', ?, ?)", (T_OLD, T_OLD))
    s.run("INSERT INTO kouza VALUES ('taro00000000001', 'apple', 'a-taro', '', ?, ?)", (T_OLD, T_OLD))
    rows = [("id000000000000a", "hana00000000001", "質問", "架空の\n件名\tです", "架空の本文A", 1, "新しい", T_MID),
            ("id000000000000b", "taro00000000001", "教室", "古い件名", "架空の本文B", 0, "新しい", T_OLD),
            ("id000000000000c", "hana00000000001", "相談", "返した件名", "架空の本文C", 1, "返事済み", T_NEW)]
    for r in rows:
        s.run("INSERT INTO toiawase VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (*r, r[-1]))
    s.run("INSERT INTO shoukai VALUES ('hana00000000001', '3f2a9c0d1e4b5a67', '2026-12-10T12:00', '{}', ?)", (T_OLD,))
    s.close()
    yield path
    monkeypatch.delenv("TZ")
    time.tzset()


def _digest(path) -> str:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return hashlib.sha256("\n".join(map(repr, con.iterdump())).encode()).hexdigest()
    finally:
        con.close()


@pytest.fixture
def daily(capsys):
    mod = _daily_module()

    def run(*argv) -> Result:
        try:
            code = mod.main([str(a) for a in argv])
        except SystemExit as e:
            code = e.code
        out, err = capsys.readouterr()
        return Result(0 if code is None else code, out, err)
    return run


@pytest.fixture
def unei(capsys):
    from digitalkey.madoguchi import cli

    def run(*argv) -> Result:
        try:
            code = cli.main([str(a) for a in argv])
        except SystemExit as e:
            code = e.code
        out, err = capsys.readouterr()
        return Result(0 if code is None else code, out, err)
    return run


# ---- 毎朝の一覧 ----

def test_daily_lists_new_oldest_first(daily, db_path):
    """11.3 の 1、2: 新しい の二つを古い順に出す。本文、メールアドレス、窓口の番号、id は出ない。件名の改行とタブは空白。"""
    res = daily("--db", db_path)
    assert res.code == 0, res.err
    assert res.lines[0].startswith("新しいお問い合わせ 2 件(") and res.lines[0].endswith(" 現在)")
    assert res.lines[1:] == ["2026-12-01 00:03\t教室\t古い件名", "2026-12-01 21:40\t質問\t架空の 件名 です"]
    for bad in ("架空の本文", "hana@example.jp", "hana00000000001", "taro00000000001", "id000000000000"):
        assert bad not in res.out


def test_daily_none(daily, db_path):
    """11.3 の 3: 0 件なら `新しいお問い合わせはありません` で始まる一行、終了コード 0。"""
    con = sqlite3.connect(db_path)
    con.execute("UPDATE toiawase SET status = '閉じた'")
    con.commit()
    con.close()
    res = daily("--db", db_path)
    assert res.code == 0
    assert len(res.lines) == 1 and res.lines[0].startswith("新しいお問い合わせはありません(")


def test_daily_missing_db(daily, tmp_path):
    """11.3 の 4: DB のファイルが無い時、`エラー: ` で始まる行が標準エラーに出て、終了コード 1。"""
    res = daily("--db", tmp_path / "none.db")
    assert res.code == 1 and res.err.startswith("エラー: ") and res.out == ""
    assert not (tmp_path / "none.db").exists()
    other = tmp_path / "other.db"
    sqlite3.connect(other).close()
    res = daily("--db", other)
    assert res.code == 1 and res.err.startswith("エラー: ")


def test_daily_no_network_and_read_only(daily, db_path, monkeypatch):
    """11.3 の 5: 毎朝の一覧はネットワークを使わない。動かした後、DB の中身は変わらない。"""
    def forbidden(*a, **k):
        raise AssertionError("ネットワークを使った")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    before = _digest(db_path)
    assert daily("--db", db_path).code == 0
    assert _digest(db_path) == before


def test_daily_while_server_holds_the_db(daily, db_path):
    """9 章: 窓口のサーバーが DB を開いて書いている間(WAL)でも読め、書いたばかりの一件も出る。"""
    from digitalkey.madoguchi.db import Store
    s = Store(db_path, create=False)
    try:
        s.run("UPDATE toiawase SET status = '新しい' WHERE id = 'id000000000000c'")
        res = daily("--db", db_path)
        assert res.code == 0, res.err
        assert res.lines[0].startswith("新しいお問い合わせ 3 件")
    finally:
        s.close()


# ---- 運営者の命令 ----

def test_toiawase_list_and_show(unei, db_path):
    """11.3 の 6: list は件名までを一件一行で出し、メールアドレスを出さない。show だけがメールアドレスと本文を出す。"""
    res = unei("toiawase", "list", "--db", db_path)
    assert res.code == 0
    assert [ln.split("\t")[1] for ln in res.lines] == ["id000000000000b", "id000000000000a"]
    assert "hana@example.jp" not in res.out and "架空の本文" not in res.out
    assert len(unei("toiawase", "list", "--all", "--db", db_path).lines) == 3
    res = unei("toiawase", "show", "id000000000000a", "--db", db_path)
    assert res.code == 0
    assert "宛先: hana@example.jp" in res.lines and "架空の本文A" in res.lines
    assert "件名: 架空の 件名 です" in res.lines
    assert "宛先: (メールアドレスを受け取っていません)" in unei("toiawase", "show", "id000000000000b",
                                                         "--db", db_path).lines
    assert unei("toiawase", "show", "nosuch", "--db", db_path).code == 1


def test_toiawase_mark(unei, db_path):
    """11.3 の 6: mark で扱いが変わり、updated が書き換わる。決まりの外の扱いは終了コード 2。"""
    assert unei("toiawase", "mark", "id000000000000a", "返事済み", "--db", db_path).code == 0
    con = sqlite3.connect(db_path)
    status, updated = con.execute("SELECT status, updated FROM toiawase WHERE id = 'id000000000000a'").fetchone()
    con.close()
    assert status == "返事済み" and updated != T_MID
    assert unei("toiawase", "mark", "id000000000000a", "済み", "--db", db_path).code == 2


def test_deletes_need_yes(unei, db_path):
    """3.7: 消す命令は --yes が無ければ何も消さずに終了コード 1。"""
    before = _digest(db_path)
    for argv in (("toiawase", "delete", "id000000000000a"), ("kouza", "delete", "hana00000000001"),
                 ("shoukai", "clear")):
        res = unei(*argv, "--db", db_path)
        assert res.code == 1 and "--yes" in res.err
    assert _digest(db_path) == before


def test_toiawase_delete(unei, db_path):
    """3.7: toiawase delete --yes で一件が消える。"""
    assert unei("toiawase", "delete", "id000000000000a", "--yes", "--db", db_path).code == 0
    assert len(unei("toiawase", "list", "--all", "--db", db_path).lines) == 2


def test_kouza_delete_cascades(unei, db_path):
    """11.3 の 6: kouza delete でその人の口座、問い合わせ、コピーが全部消え、ほかの人の物は残る。"""
    res = unei("kouza", "delete", "hana00000000001", "--yes", "--db", db_path)
    assert res.code == 0 and "問い合わせ 2 件、照会のコピー 1 枚" in res.out
    con = sqlite3.connect(db_path)
    counts = [con.execute(f"SELECT COUNT(*) FROM {t} WHERE number = 'hana00000000001'").fetchone()[0]
              for t in ("kouza", "toiawase", "shoukai")]
    left = con.execute("SELECT COUNT(*) FROM toiawase").fetchone()[0]
    con.close()
    assert counts == [0, 0, 0] and left == 1


def test_shoukai_clear(unei, db_path):
    """11.3 の 6: shoukai clear --yes でコピーが無くなる。"""
    res = unei("shoukai", "clear", "--yes", "--db", db_path)
    assert res.code == 0 and res.lines == ["消した 1"]
    con = sqlite3.connect(db_path)
    assert con.execute("SELECT COUNT(*) FROM shoukai").fetchone()[0] == 0
    con.close()


def test_db_from_environment_and_missing(unei, db_path, tmp_path, monkeypatch):
    """3.7: DB の道は MADOGUCHI_DB でも渡せる。無い DB は作らずに終了コード 1。"""
    monkeypatch.setenv("MADOGUCHI_DB", str(db_path))
    assert unei("toiawase", "list").code == 0
    monkeypatch.setenv("MADOGUCHI_DB", str(tmp_path / "none.db"))
    assert unei("toiawase", "list").code == 1
    assert not (tmp_path / "none.db").exists()
    monkeypatch.delenv("MADOGUCHI_DB")
    assert unei("toiawase", "list").code == 1


def test_db_permission_checked(unei, db_path):
    """3.1: 権限の広い DB のファイルは開かない。"""
    os.chmod(db_path, 0o644)
    res = unei("toiawase", "list", "--db", db_path)
    assert res.code == 1 and "権限" in res.err

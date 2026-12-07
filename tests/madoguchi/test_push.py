"""窓口仕様書 8 章、11.2: 置きに行く道具 `digitalkey madoguchi push` と、札を作る `digitalkey madoguchi token`。

窓口のサーバーを偽の提供者と一緒に uvicorn で 127.0.0.1 の空いているポートに立て、道具が本当の HTTP で送る。
入る値は、試しが `token` で作った権限 600 の env のファイルで渡す。名前は架空の物。
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from madoguchi_common import ISSUER, OTHER_ISSUER, Result, item, make_env, sign_in, write_env, write_items

AT = "2026-12-10T12:00"
LATER = "2026-12-11T09:00"


class Recorder:
    """uvicorn が受けた要求を (method, path, query, headers, body) で控える ASGI の包み。"""

    def __init__(self, app) -> None:
        self.app = app
        self.seen: list[tuple[str, str, str, dict, bytes]] = []

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chunks: list[bytes] = []

        async def rec():
            m = await receive()
            if m["type"] == "http.request":
                chunks.append(m.get("body", b""))
            return m

        await self.app(scope, rec, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        self.seen.append((scope["method"], scope["path"], scope["query_string"].decode(), headers, b"".join(chunks)))


@dataclass
class Live:
    url: str
    env_file: Path
    token: str
    app: object
    client: object
    rec: Recorder
    numbers: list[str] = field(default_factory=list)

    def accounts(self, n: int) -> list[str]:
        """口座を n 個作り、窓口の番号を返す(TestClient でサインインする。uvicorn の側の控えには残らない)。"""
        out = [sign_in(self.client, "google", f"google-p{len(self.numbers) + i}").number for i in range(n)]
        self.numbers += out
        return out

    def copies(self) -> dict[str, dict]:
        return {r["number"]: dict(r) | {"sheet": json.loads(r["sheet"])}
                for r in self.app.state.db.all("SELECT * FROM shoukai")}


@pytest.fixture
def live(fake, tmp_path, home):
    """窓口のサーバーを uvicorn で立て、token で作った env のファイルと一緒に返す。"""
    import uvicorn
    from fastapi.testclient import TestClient

    from digitalkey.madoguchi import fuda
    from digitalkey.madoguchi.server import create_app
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    env_file = tmp_path / "madoguchi.env"
    assert fuda.main(["--out", str(env_file), "--url", url]) == 0
    token = dict(ln.split("=", 1) for ln in env_file.read_text(encoding="utf-8").splitlines()
                 if ln and not ln.startswith("#"))["MADOGUCHI_TOKEN"]
    app = create_app(make_env(fake[1], tmp_path, MADOGUCHI_SHOUKAI_TOKEN_SHA256=hashlib.sha256(token.encode()).hexdigest()))
    rec = Recorder(app)
    server = uvicorn.Server(uvicorn.Config(rec, log_level="warning", access_log=False, lifespan="off"))
    t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    t.start()
    for _ in range(500):
        if server.started:
            break
        time.sleep(0.01)
    assert server.started
    yield Live(url, env_file, token, app, TestClient(app, follow_redirects=False), rec)
    server.should_exit = True
    t.join(5)
    sock.close()
    app.state.db.close()


@pytest.fixture
def push(capsys, home):
    """push.main(["push", ...]) を呼び、Result を返す。"""
    def run(*argv) -> Result:
        from digitalkey.madoguchi import push as mod
        try:
            code = mod.main(["push", *[str(a) for a in argv]])
        except SystemExit as e:
            code = e.code
        out, err = capsys.readouterr()
        return Result(0 if code is None else code, out, err)
    return run


def _place(live, owner, at=AT, state="効いている", issuer=ISSUER):
    """今あるコピーを、サーバーの DB に直に置く。"""
    x = item(owner, at, state, issuer)
    live.app.state.db.run("INSERT INTO shoukai (number, issuer, made_at, sheet, placed) VALUES (?, ?, ?, ?, ?)",
                          (owner, issuer, at, json.dumps(x["sheet"], ensure_ascii=False), "2026-12-10T12:00:00Z"))


# ---- R-AC-13 ----

def test_r_ac_13_no_listen(live, push, tmp_path, monkeypatch, capsys):
    """R-AC-13 11.2 の 1: push と token は socket の bind と listen を呼ばない(待ち受けるポートを開かない)。"""
    from digitalkey.madoguchi import fuda
    a, = live.accounts(1)
    f = write_items(tmp_path / "shoukai.json", [item(a)])

    def forbidden(*args, **kw):
        raise AssertionError("待ち受けるポートを開いた")

    monkeypatch.setattr(socket.socket, "bind", forbidden)
    monkeypatch.setattr(socket.socket, "listen", forbidden)
    res = push("--file", f, "--env", live.env_file)
    assert res.code == 0, res.err
    assert res.lines[-1] == "作った 1、直した 0、消した 0、同じ 0"
    assert fuda.main(["--out", str(tmp_path / "other.env")]) == 0
    capsys.readouterr()


def test_r_ac_13_only_one_request(live, push, tmp_path):
    """R-AC-13 11.2 の 2: 道具が出す要求は、基の URL の PUT /api/kikai/shoukai だけ(--dry-run は ?dry_run=1)。"""
    a, b = live.accounts(2)
    f = write_items(tmp_path / "shoukai.json", [item(a), item(b)])
    assert push("--file", f, "--env", live.env_file, "--dry-run").code == 0
    assert push("--file", f, "--env", live.env_file).code == 0
    assert [(m, p, q) for m, p, q, _, _ in live.rec.seen] == [("PUT", "/api/kikai/shoukai", "dry_run=1"),
                                                             ("PUT", "/api/kikai/shoukai", "")]
    for _, _, _, h, body in live.rec.seen:
        assert h["authorization"] == "Bearer " + live.token
        assert json.loads(body) == [item(a), item(b)]


def test_r_ac_13_no_secrets_in_file_and_body(live, push, tmp_path):
    """R-AC-13 11.2 の 3、設計書 22.10 の R-AC-13 の 2: kanri の置き場から portal export で作ったコピーのファイルと、
    道具が送った本文に、資格情報の sig の値、識別の全部、発行者の公開鍵の 16 進、鍵のファイルの道が入っていない。"""
    u, got, out = _export(live, tmp_path)
    res = push("--file", out, "--env", live.env_file)
    assert res.code == 0, res.err
    key_file = json.loads((u.root / "kanri.json").read_text(encoding="utf-8"))["鍵のファイル"]
    secrets_ = [got.資格情報["sig"], got.実体.識別, json.loads(got.資格情報["body"])["id"], u.public_key.hex(), key_file,
                (u.root / "鍵" / "発行者.key").read_bytes().hex()]
    texts = [out.read_text(encoding="utf-8")] + [body.decode("utf-8") for *_, body in live.rec.seen]
    assert len(texts) == 2
    for t in texts:
        for s in secrets_:
            assert s not in t
    assert len(live.copies()) == 1


def _export(live, tmp_path, block=None):
    """kanri の置き場を作り、一人を窓口の番号に結んで、portal export でコピーのファイルを出す。"""
    from datetime import datetime

    from digitalkey.kanri import Unit
    from digitalkey.kanri import cli as kanri_cli
    owner, = live.accounts(1)
    at = datetime.fromisoformat("2026-11-20T00:00")
    u = Unit.create(tmp_path / "kanri", admin="adm", admin_name="管理者A")
    u.assign_role("adm", "名簿の係", reason="兼務", by="adm", role="管理者")
    u.register_subject("apr", "承認者A", "社員", False, by="adm", role="名簿の係")
    u.assign_role("apr", "承認する人", reason="承認の係", by="adm", role="管理者")
    u.register_subject("s1", "社員A", "社員", False, by="adm", role="名簿の係")
    u.register_door("玄関", ["署名つき資格情報", "門番を通す錠"], by="adm", role="管理者")
    r = u.request("s1", "扉", "玄関", "2026-12-01T09:00", "2027-01-01T00:00", "業務", by="adm", role="名簿の係")
    a = u.decide(r.id, "承認", "確かめた", by="apr", role="承認する人")
    u.issue(a.id, "s1", "扉", "玄関", "2026-12-01T09:00", "2027-01-01T00:00", by="adm", role="管理者", at=at)
    got = u.issue_entity(r.id, "署名つき資格情報", by="adm", role="管理者", at=at)
    u.issue_entity(r.id, "門番を通す錠", by="adm", role="管理者", at=at)
    u.link_portal("s1", owner, "対面", by="adm", role="名簿の係")
    out = tmp_path / "shoukai.json"
    if block is not None:
        block[0] = True
    assert kanri_cli.main(["portal", "export", "--dir", str(u.root), "--out", str(out), "--at", AT]) in (0, None)
    if block is not None:
        block[0] = False
    return u, got, out


# ---- R-AC-19 ----

def test_r_ac_19_only_push_uses_network(live, push, tmp_path, monkeypatch):
    """R-AC-19 11.2 の 1: portal export から push までの筋書きで、portal export の間はネットワークを塞いでも通り、
    ネットワークを使うのは push だけ。"""
    real = socket.socket.connect
    block = [False]
    used = []

    def connect(self, address):
        if block[0]:
            raise AssertionError("portal export がネットワークを使った")
        used.append(address)
        return real(self, address)

    _, _, out = _export(live, tmp_path, block)       # 口座を作るサインインは塞ぐ前に済む
    monkeypatch.setattr(socket.socket, "connect", connect)
    res = push("--file", out, "--env", live.env_file)
    assert res.code == 0, res.err
    assert used and all(a[0] == "127.0.0.1" for a in used)


def test_r_ac_19_export_with_network_blocked(live, tmp_path, monkeypatch):
    """R-AC-19 11.2 の 1: portal export は、connect を全部塞いでも通る。"""
    real = socket.socket.connect
    block = [False]

    def connect(self, address):
        if block[0]:
            raise AssertionError("portal export がネットワークを使った")
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    _, _, out = _export(live, tmp_path, block)
    assert json.loads(out.read_text(encoding="utf-8"))


# ---- R-CM-13 ----

def test_r_cm_13_no_token_argument(push):
    """R-CM-13 11.2 の 1: --help の文に札の引数が無い。--token を渡すと終了コード 2。"""
    res = push("--help")
    assert res.code == 0
    for bad in ("--token", "--password", "--secret"):
        assert bad not in res.out
    assert push("--file", "x.json", "--token", "abc").code == 2


def test_r_cm_13_refused_hides_token(live, push, tmp_path):
    """R-CM-13 11.2 の 2: 入れない時(サーバーが 401)、--debug を付けても、出力に札の値が現れない。終了コード 1。"""
    a, = live.accounts(1)
    wrong = "wrong-token-value-" + "y" * 30
    env = write_env(tmp_path / "wrong.env", {"MADOGUCHI_URL": live.url, "MADOGUCHI_TOKEN": wrong})
    f = write_items(tmp_path / "shoukai.json", [item(a)])
    res = push("--file", f, "--env", env, "--debug")
    assert res.code == 1
    assert "エラー: 窓口に入れませんでした(HTTP 401)" in res.err_lines
    for s in (wrong, live.token):
        assert s not in res.out and s not in res.err
    assert live.copies() == {}


@pytest.mark.parametrize("mode,ok", [(0o644, False), (0o640, False), (0o600, True), (0o400, True)])
def test_r_cm_13_env_file_mode(live, push, tmp_path, mode, ok):
    """R-CM-13 11.2 の 3: env のファイルの権限が 644 などなら、要求を出さずに終了コード 1。600 と 400 は通る。"""
    a, = live.accounts(1)
    env = write_env(tmp_path / "m.env", {"MADOGUCHI_URL": live.url, "MADOGUCHI_TOKEN": live.token}, mode)
    f = write_items(tmp_path / "shoukai.json", [item(a)])
    res = push("--file", f, "--env", env)
    if ok:
        assert res.code == 0, res.err
    else:
        assert res.code == 1
        assert any("権限が広すぎます" in ln for ln in res.err_lines)
        assert live.rec.seen == []
    assert live.token not in res.err


def test_r_cm_13_environment_wins(live, push, tmp_path, monkeypatch):
    """R-CM-13 11.2 の 4: 環境変数があれば、ファイルの同じ名前より環境変数が勝つ。"""
    a, = live.accounts(1)
    env = write_env(tmp_path / "e.env", {"MADOGUCHI_URL": "https://auth.example.test", "MADOGUCHI_TOKEN": "wrong"})
    monkeypatch.setenv("MADOGUCHI_URL", live.url)
    monkeypatch.setenv("MADOGUCHI_TOKEN", live.token)
    res = push("--file", write_items(tmp_path / "s.json", [item(a)]), "--env", env)
    assert res.code == 0, res.err


def test_r_cm_13_token_command(tmp_path, capsys, home):
    """R-CM-13 11.2 の 5: token は札を標準出力に出さず、ハッシュの一行だけを出す。--out が既にあれば拒み、
    作ったファイルの権限は 600。"""
    from digitalkey.madoguchi import fuda
    out = tmp_path / "t.env"
    assert fuda.main(["--out", str(out)]) == 0
    printed, err = capsys.readouterr()
    values = dict(ln.split("=", 1) for ln in out.read_text(encoding="utf-8").splitlines() if ln and ln[0] != "#")
    assert values["MADOGUCHI_URL"] == "https://auth.aiseed.dev"
    token = values["MADOGUCHI_TOKEN"]
    assert len(token) >= 40
    assert printed == f"ハッシュ {hashlib.sha256(token.encode()).hexdigest()}\n" and err == ""
    assert os.stat(out).st_mode & 0o777 == 0o600
    before = out.read_bytes()
    assert fuda.main(["--out", str(out)]) == 1
    printed, err = capsys.readouterr()
    assert printed == "" and err.startswith("エラー: ") and out.read_bytes() == before
    assert fuda.main(["--out", str(tmp_path / "u.env"), "--url", "http://example.com"]) == 2
    assert not (tmp_path / "u.env").exists()
    with pytest.raises(SystemExit):
        fuda.main(["--help"])
    assert "--token" not in capsys.readouterr().out


# ---- 働きの確かめ(番号なし) ----

def test_create_update_same(live, push, tmp_path):
    """11.2 の働きの 1: A(時刻 と made_at だけ違う)、B(鍵の状態が違う)、C(無い)の時、出力は
    `作った 1、直した 1、消した 0、同じ 1`。A に触れない。"""
    a, b, c = live.accounts(3)
    _place(live, a)
    _place(live, b)
    f = write_items(tmp_path / "shoukai.json", [item(a, LATER), item(b, LATER, "止まった"), item(c, LATER)])
    res = push("--file", f, "--env", live.env_file)
    assert res.code == 0, res.err
    assert res.lines == ["作った 1、直した 1、消した 0、同じ 1"]
    now = live.copies()
    assert now[a]["made_at"] == AT
    assert now[b]["made_at"] == LATER and now[b]["sheet"]["鍵"][0]["状態"] == "止まった"
    assert now[c]["sheet"] == item(c, LATER)["sheet"]


def test_delete_missing(live, push, tmp_path):
    """8.4: ファイルから B を外すと B を消す。"""
    a, b = live.accounts(2)
    _place(live, a)
    _place(live, b)
    res = push("--file", write_items(tmp_path / "s.json", [item(a)]), "--env", live.env_file)
    assert res.code == 0, res.err
    assert res.lines == ["作った 0、直した 0、消した 1、同じ 1"]
    assert list(live.copies()) == [a]


def test_dry_run(live, push, tmp_path):
    """11.2 の働きの 2: --dry-run は何も変えず、`作る`、`直す`、`消す` の行と、最後の行を出す。"""
    a, b, c, d = live.accounts(4)
    for x in (a, b, d):
        _place(live, x)
    before = live.copies()
    f = write_items(tmp_path / "s.json", [item(a, LATER), item(b, LATER, "止まった"), item(c)])
    res = push("--file", f, "--env", live.env_file, "--dry-run")
    assert res.code == 0, res.err
    assert live.copies() == before
    assert set(res.lines[:-1]) == {f"作る {c}", f"直す {b}", f"消す {d}"}
    assert res.lines[-1] == "作る 1、直す 1、消す 1、同じ 1(試しなので、何も変えていません)"


def test_other_issuer_stops(live, push, tmp_path):
    """11.2 の働きの 3: 違う issuer のコピーがあれば、何も変えずに終了コード 1。"""
    a, b = live.accounts(2)
    _place(live, a, issuer=OTHER_ISSUER)
    before = live.copies()
    res = push("--file", write_items(tmp_path / "s.json", [item(b)]), "--env", live.env_file)
    assert res.code == 1
    assert "エラー: ほかの発行者のコピーがあります" in res.err_lines
    assert live.copies() == before


def test_owner_without_account(live, push, tmp_path):
    """11.2 の働きの 4: 口座の無い owner があると、ほかは置かれ、標準エラーに `置けませんでした <番号>` の行が出て、終了コード 1。"""
    a, = live.accounts(1)
    res = push("--file", write_items(tmp_path / "s.json", [item(a), item("nosuchnumber123")]), "--env", live.env_file)
    assert res.code == 1
    assert res.lines == ["作った 1、直した 0、消した 0、同じ 0"]
    assert "エラー: 置けませんでした nosuchnumber123(口座がありません)" in res.err_lines
    assert list(live.copies()) == [a]


def _bad(case: str, f: Path) -> None:
    a, b = "aaaa1111", "bbbb2222"
    good = [item(a), item(b)]
    if case == "not_json":
        f.write_text("[{", encoding="utf-8")
        return
    if case == "not_utf8":
        f.write_bytes(json.dumps(good, ensure_ascii=False).encode("cp932"))
        return
    x = item(a)
    data: object = [x]
    if case == "not_list":
        data = {"owner": a}
    elif case == "item_not_dict":
        data = [x, "b"]
    elif case == "missing_key":
        del x["made_at"]
    elif case == "extra_key":
        x["name"] = "架空の呼び名"
    elif case == "bad_format":
        x["sheet"]["形式"] = "digitalkey-shoukai/2"
    elif case == "dup_owner":
        data = [item(a), item(a)]
    elif case == "owner_symbol":
        data = [item("abc-123")]
    elif case == "owner_long":
        data = [item("a" * 41)]
    elif case == "issuer_upper":
        data = [item(a, issuer=ISSUER.upper())]
    elif case == "issuer_mixed":
        data = [item(a), item(b, issuer=OTHER_ISSUER)]
    elif case == "made_at_bad":
        data = [item(a, at="2026-12-10 12:00")]
    elif case == "sheet_not_dict":
        x["sheet"] = []
    write_items(f, data)


@pytest.mark.parametrize("case", ["not_json", "not_utf8", "not_list", "item_not_dict", "missing_key", "extra_key",
                                  "bad_format", "dup_owner", "owner_symbol", "owner_long", "issuer_upper",
                                  "issuer_mixed", "made_at_bad", "sheet_not_dict"])
def test_bad_file_no_request(live, push, tmp_path, case):
    """11.2 の働きの 5、8.3: コピーのファイルの形が違う時、要求を出さずに終了コード 1、
    `エラー: コピーのファイルが読めません(<理由>)`。"""
    f = tmp_path / "s.json"
    _bad(case, f)
    res = push("--file", f, "--env", live.env_file)
    assert res.code == 1
    assert any(ln.startswith("エラー: コピーのファイルが読めません(") for ln in res.err_lines), res.err
    assert live.rec.seen == []


@pytest.mark.parametrize("dry", [False, True])
def test_empty_file_stops(live, push, tmp_path, dry):
    """11.2 の働きの 5、8.3: 列が空の時は、要求を出さずに止まる(終了コード 1)。今あるコピーは消えない。"""
    a, = live.accounts(1)
    _place(live, a)
    res = push("--file", write_items(tmp_path / "e.json", []), "--env", live.env_file, *(["--dry-run"] if dry else []))
    assert res.code == 1
    assert "エラー: コピーが空です。何も変えていません" in res.err_lines
    assert live.rec.seen == [] and list(live.copies()) == [a]


def test_bad_url(live, push, tmp_path):
    """11.2 の働きの 6: --url http://example.com は終了コード 2。"""
    f = write_items(tmp_path / "s.json", [item("aaaa1111")])
    assert push("--file", f, "--env", live.env_file, "--url", "http://example.com").code == 2
    assert push("--file", f, "--env", live.env_file, "--url", "ftp://127.0.0.1").code == 2
    assert live.rec.seen == []


def test_missing_values(push, tmp_path, home):
    """8.2: 札が無ければ、要求を出さずに終了コード 1。--file が無ければ 2。"""
    env = write_env(tmp_path / "n.env", {"MADOGUCHI_URL": "http://127.0.0.1:1"})
    res = push("--file", write_items(tmp_path / "s.json", [item("aaaa1111")]), "--env", env)
    assert res.code == 1 and any("MADOGUCHI_TOKEN" in ln for ln in res.err_lines)
    assert push().code == 2


def test_default_env_path(live, push, tmp_path, home):
    """8.2: --env を省くと ~/.config/digitaldoor/madoguchi.env を読む。"""
    a, = live.accounts(1)
    write_env(home / ".config" / "digitaldoor" / "madoguchi.env",
              {"MADOGUCHI_URL": live.url, "MADOGUCHI_TOKEN": live.token})
    assert push("--file", write_items(tmp_path / "s.json", [item(a)])).code == 0


def test_network_failure(push, tmp_path, home):
    """8.2: つながらない時は終了コード 1 で、`窓口につながりません` の行。"""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    env = write_env(tmp_path / "x.env", {"MADOGUCHI_URL": f"http://127.0.0.1:{port}", "MADOGUCHI_TOKEN": "t" * 40})
    res = push("--file", write_items(tmp_path / "s.json", [item("aaaa1111")]), "--env", env)
    assert res.code == 1 and any(ln.startswith("エラー: 窓口につながりません") for ln in res.err_lines)
    assert "t" * 40 not in res.err


def test_dispatch_from_digitalkey_cli(capsys, home):
    """8.1: `digitalkey madoguchi push --help` が push の説明を出す。`digitalkey madoguchi --help` は命令の一覧を出す。"""
    from digitalkey.cli import main
    for argv, want in ((["madoguchi", "push", "--help"], "--dry-run"), (["madoguchi", "--help"], "serve")):
        try:
            code = main(argv)
        except SystemExit as e:
            code = e.code
        out, _ = capsys.readouterr()
        assert code in (0, None)
        assert want in out

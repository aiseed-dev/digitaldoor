"""窓口仕様書 3 章、4 章、11.1: 窓口のサーバー(digitalkey.madoguchi.server)。

本物のサーバーのアプリを fastapi.testclient で呼び、偽の Google と Apple(fake_id.py)につなぐ。
名前とメールアドレスは架空の物。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time

import jwt
import pytest

from madoguchi_common import (BASE, ISSUER, ORIGIN, OTHER_ISSUER, RETURN, TOKEN, auth, come_back, item, make_env,
                              query, sha, sign_in, start)

NUMBER_RE = re.compile(r"[a-z0-9]{15}")


def _dump(app) -> str:
    """DB の全部の表の全部の行を、一つの文にする。"""
    db = app.state.db
    out = []
    for (name,) in db.all("SELECT name FROM sqlite_master WHERE type = 'table'"):
        out += [json.dumps(dict(r), ensure_ascii=False) for r in db.all(f"SELECT * FROM {name}")]
    return "\n".join(out)


def _columns(app) -> dict[str, list[str]]:
    db = app.state.db
    return {name: [c["name"] for c in db.all(f"PRAGMA table_info({name})")]
            for (name,) in db.all("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _put(client, items, dry=False, token=TOKEN):
    return client.put("/api/kikai/shoukai" + ("?dry_run=1" if dry else ""), json=items, headers=auth(token))


def _send(client, token, **over):
    body = {"kind": "質問", "subject": "架空の件名", "body": "架空の本文", "reply": True} | over
    return client.post("/api/toiawase", json=body, headers=auth(token))


# ---- R-AC-13 ----

def test_r_ac_13_tables_hold_only_listed_columns(app, client, fake):
    """R-AC-13 11.1 の 1: DB の表と列は 3.3 のとおり。Apple の戻りに付けた user(名前)と、提供者の札
    (access token、id_token)は、どの表にも無い。"""
    from digitalkey.madoguchi.fake_id import code
    verifier, q = start(client, "apple")
    user = json.dumps({"name": {"firstName": "架空の名", "lastName": "架空の姓"}, "email": "hana@example.jp"})
    r = come_back(client, "apple", q, code(q["nonce"], "apple-hana", "hana@example.jp"), user=user,
                  id_token="not-used-id-token-value")
    assert r.status_code == 303
    t = client.post("/api/session", json={"code": query(r.headers["location"])["code"], "verifier": verifier})
    assert t.status_code == 200
    assert _columns(app) == {
        "kouza": ["number", "provider", "sub", "email", "created", "last_signin"],
        "fuda": ["hash", "number", "expires"],
        "toiawase": ["id", "number", "kind", "subject", "body", "reply", "status", "created", "updated"],
        "shoukai": ["number", "issuer", "made_at", "sheet", "placed"],
        "signin": ["state", "provider", "nonce", "next", "bind", "created"],
        "hikikae": ["hash", "number", "bind", "created"]}
    text = _dump(app)
    for bad in ("架空の名", "架空の姓", "fake-access", "not-used-id-token-value", "eyJ"):
        assert bad not in text


def test_r_ac_13_tokens_are_separated(client):
    """R-AC-13 11.1 の 2: 役 shoukai の札では人の API に入れず、人の札では /api/kikai/ に入れない。"""
    s = sign_in(client, "google", "google-hana", "hana@example.jp")
    for path in ("/api/me", "/api/toiawase", "/api/shoukai"):
        assert client.get(path, headers=auth(TOKEN)).status_code == 401, path
    assert _put(client, [item(s.number)], token=s.token).status_code == 401
    assert _put(client, [item(s.number)], token="").status_code == 401


def test_r_ac_13_placed_copy_is_the_body(client):
    """R-AC-13 11.1 の 3: 置いたコピーは本文と同じで、サーバーは本文のほかの物を足さない。"""
    s = sign_in(client, "google", "google-hana", "hana@example.jp")
    x = item(s.number)
    assert _put(client, [x]).json()["created"] == [s.number]
    got = client.get("/api/shoukai", headers=auth(s.token)).json()["copy"]
    assert got == {"made_at": x["made_at"], "issuer": x["issuer"], "sheet": x["sheet"]}


# ---- R-EB-37 ----

def test_r_eb_37_account_without_link_adds_no_subject(client, fake):
    """R-EB-37 11.1 の 1: サインインで口座ができても、サーバーが外へ向かうのは偽の提供者(公開の設定、鍵、札の口)だけ。
    閉じるコンピューターへは何も送らない(サーバーに、外へ置きに行く口は無い)。"""
    before = len(fake[0].seen)
    sign_in(client, "google", "google-hana", "hana@example.jp")
    kinds = [k for k, _, _ in fake[0].seen[before:]]
    assert set(kinds) <= {"auth", "token"}


def test_r_eb_37_copy_needs_an_account(client):
    """R-EB-37 11.1 の 2: 口座の無い owner のコピーは置かれず、failed に「口座がありません」で出る。ほかは置かれる。"""
    s = sign_in(client, "google", "google-hana", "hana@example.jp")
    r = _put(client, [item(s.number), item("nosuchnumber123")])
    assert r.status_code == 200
    assert r.json()["created"] == [s.number]
    assert r.json()["failed"] == [{"owner": "nosuchnumber123", "reason": "口座がありません"}]


# ---- R-CM-13 ----

def test_r_cm_13_db_has_hashes_only(app, client):
    """R-CM-13 11.1 の 1: 人の札、引き換えの番号、置きに行く道具の札の文字列は、DB のファイルのどこにも無い。"""
    from digitalkey.madoguchi.fake_id import code
    verifier, q = start(client, "google")
    r = come_back(client, "google", q, code(q["nonce"], "google-hana", "hana@example.jp"))
    one = query(r.headers["location"])["code"]
    token = client.post("/api/session", json={"code": one, "verifier": verifier}).json()["token"]
    assert _put(client, [item(client.get("/api/me", headers=auth(token)).json()["number"])]).status_code == 200
    app.state.db.db.execute("PRAGMA wal_checkpoint(FULL)")
    raw = b"".join(p.read_bytes() for p in app.state.db.path.parent.glob("madoguchi.db*"))
    for secret in (token, one, verifier, TOKEN):
        assert secret.encode() not in raw
    assert sha(token).encode() in raw


def test_r_cm_13_no_secret_arguments(capsys):
    """R-CM-13 11.1 の 2: サーバーの起動の引数に、シークレットと札を受ける物が無い。"""
    from digitalkey.madoguchi import server
    with pytest.raises(SystemExit):
        server.main(["--help"])
    out = capsys.readouterr().out
    for bad in ("--secret", "--token", "--password", "--client-secret", "--key"):
        assert bad not in out


# ---- サインイン(番号なし) ----

@pytest.mark.parametrize("provider", ["google", "apple"])
def test_sign_in_round_trip(client, provider):
    """11.1 のサインインの 1: /login → 偽の頁 → /callback → next?code= → /api/session → /api/me。
    窓口の番号は 15 文字の小文字の英字と数字。同じ sub で二度サインインすると同じ番号。"""
    a = sign_in(client, provider, f"{provider}-hana", "hana@example.jp")
    assert NUMBER_RE.fullmatch(a.number)
    me = client.get("/api/me", headers=auth(a.token)).json()
    assert me == {"number": a.number, "provider": provider, "email": "hana@example.jp"}
    b = sign_in(client, provider, f"{provider}-hana", "hana@example.jp")
    assert b.number == a.number and b.token != a.token


def test_google_and_apple_are_separate_accounts(client):
    """1 章: Google と Apple の口座は、メールアドレスが同じでも一つにまとめない。"""
    g = sign_in(client, "google", "same-sub", "hana@example.jp")
    a = sign_in(client, "apple", "same-sub", "hana@example.jp")
    assert g.number != a.number


def test_apple_client_secret_shape(client, fake):
    """11.1 のサインインの 2: Apple の札の口に渡したクライアントのシークレットは ES256 で、iss、sub、aud、kid が決まりの値。"""
    from digitalkey.madoguchi import fake_id
    sign_in(client, "apple", "apple-hana", "hana@example.jp")
    form = [f for k, n, f in fake[0].seen if k == "token" and n == "apple"][-1]
    head = jwt.get_unverified_header(form["client_secret"])
    claims = jwt.decode(form["client_secret"], fake_id.APPLE_P8.public_key(), algorithms=["ES256"],
                        audience="https://appleid.apple.com")
    assert head["alg"] == "ES256" and head["kid"] == fake_id.KEY_ID
    assert claims["iss"] == fake_id.TEAM and claims["sub"] == fake_id.SERVICES_ID
    assert 0 < claims["exp"] - claims["iat"] < 15777000
    assert form["redirect_uri"] == BASE + "/callback/apple"


def test_authorize_requests_ask_no_name(client, fake):
    """11.1 のサインインの 3: Apple は response_mode=form_post と scope=email、Google は scope が openid email。
    名前(Google の profile、Apple の name)を求めない。"""
    _, qa = start(client, "apple")
    _, qg = start(client, "google")
    assert qa["response_mode"] == "form_post" and qa["scope"] == "email"
    assert "response_mode" not in qg and qg["scope"] == "openid email"
    assert qa["redirect_uri"] == BASE + "/callback/apple" and qg["redirect_uri"] == BASE + "/callback/google"
    assert qa["state"] != qg["state"] and qa["nonce"] and qg["nonce"]


@pytest.mark.parametrize("next_url", [RETURN.rstrip("/"), "https://evil.example.test/contact/", RETURN + "x",
                                      RETURN + "?a=1", ""])
def test_next_must_match_exactly(client, next_url):
    """11.1 のサインインの 4: next が MADOGUCHI_RETURN_URLS と完全に同じでなければ 400。"""
    r = client.get("/login/google", params={"next": next_url, "bind": sha("v")})
    assert r.status_code == 400


def test_bind_is_required(client):
    """4.3 の 1: bind が 64 桁の小文字の 16 進でなければ 400。"""
    for bind in ("", "abc", sha("v").upper()):
        assert client.get("/login/google", params={"next": RETURN, "bind": bind}).status_code == 400


def test_state_is_used_once_and_expires(app, client):
    """11.1 のサインインの 5: 同じ state で二度戻ると二度目は 400。10 分を過ぎた state は 400。"""
    from digitalkey.madoguchi.fake_id import code
    _, q = start(client, "google")
    c = code(q["nonce"], "google-hana", "hana@example.jp")
    assert come_back(client, "google", q, c).status_code == 303
    again = come_back(client, "google", q, c)
    assert again.status_code == 400 and "やり直して" in again.text
    _, q2 = start(client, "google")
    real = app.state.clock
    app.state.clock = lambda: real() + 601
    assert come_back(client, "google", q2, code(q2["nonce"], "google-hana")).status_code == 400


def test_state_of_other_provider_is_rejected(client):
    """4.4 の 1: Google で始めた state を Apple の戻りで使うと 400。"""
    from digitalkey.madoguchi.fake_id import code
    _, q = start(client, "google")
    assert come_back(client, "apple", q, code(q["nonce"], "x")).status_code == 400


BROKEN = [
    {"override": {"nonce": "other"}},
    {"override": {"aud": "someone-else"}},
    {"override": {"iss": "http://127.0.0.1:1/google"}},
    {"override": {"exp": int(time.time()) - 3600, "iat": int(time.time()) - 7200}},
    {"other_key": True},
    {"override": {"sub": None}},
]


@pytest.mark.parametrize("provider", ["google", "apple"])
@pytest.mark.parametrize("extra", BROKEN)
def test_broken_id_tokens_are_refused(app, client, provider, extra):
    """11.1 のサインインの 6: id_token の nonce、aud、iss が違う、exp が過ぎた、ほかの鍵で署名した、sub が無い時は、
    口座にならず、next?error=signin に戻る。"""
    from digitalkey.madoguchi.fake_id import code
    _, q = start(client, provider)
    r = come_back(client, provider, q, code(q["nonce"], f"{provider}-bad", "bad@example.jp", **extra))
    assert r.status_code == 303 and r.headers["location"] == RETURN + "?error=signin"
    assert app.state.db.one("SELECT COUNT(*) FROM kouza")[0] == 0
    assert app.state.db.one("SELECT COUNT(*) FROM hikikae")[0] == 0


def test_google_bare_issuer_is_accepted(client, fake):
    """11.1 のサインインの 6: Google の iss が https:// の無い形でも通る(Google の説明書の二つの形)。"""
    bare = fake[1]["GOOGLE_ISSUER"].split("://", 1)[1]
    s = sign_in(client, "google", "google-bare", "bare@example.jp", override={"iss": bare})
    assert NUMBER_RE.fullmatch(s.number)


def test_apple_bare_issuer_is_refused(client, fake):
    """4.6: Apple の iss は https://appleid.apple.com の形だけ(試しでは偽の issuer だけ)。"""
    from digitalkey.madoguchi.fake_id import code
    _, q = start(client, "apple")
    bare = fake[1]["APPLE_ISSUER"].split("://", 1)[1]
    r = come_back(client, "apple", q, code(q["nonce"], "apple-bare", override={"iss": bare}))
    assert r.headers["location"] == RETURN + "?error=signin"


def test_unverified_email_is_not_kept(client):
    """11.1 のサインインの 7: email_verified が偽の時、口座の email は空。Apple の文字列の "true" は預かる。"""
    g = sign_in(client, "google", "google-unverified", "u@example.jp", override={"email_verified": False})
    assert client.get("/api/me", headers=auth(g.token)).json()["email"] == ""
    a = sign_in(client, "apple", "apple-string", "relay@privaterelay.appleid.com", override={"email_verified": "true"})
    assert client.get("/api/me", headers=auth(a.token)).json()["email"] == "relay@privaterelay.appleid.com"


def test_email_follows_the_provider(client):
    """3.3: サインインのたびに、email をその時に提供者が確かめたアドレスに書き換える。"""
    sign_in(client, "google", "google-moves", "old@example.jp")
    s = sign_in(client, "google", "google-moves", "new@example.jp")
    assert client.get("/api/me", headers=auth(s.token)).json()["email"] == "new@example.jp"


def test_exchange_code_once_within_a_minute_and_with_verifier(app, client):
    """11.1 のサインインの 8: 引き換えの番号は一度だけ、1 分まで。verifier が bind と合わなければ 400 で、番号は消える。"""
    from digitalkey.madoguchi.fake_id import code

    def one():
        verifier, q = start(client, "google")
        r = come_back(client, "google", q, code(q["nonce"], "google-hana", "hana@example.jp"))
        return verifier, query(r.headers["location"])["code"]

    v, c = one()
    assert client.post("/api/session", json={"code": c, "verifier": v}).status_code == 200
    assert client.post("/api/session", json={"code": c, "verifier": v}).status_code == 400
    v, c = one()
    assert client.post("/api/session", json={"code": c, "verifier": "other"}).status_code == 400
    assert client.post("/api/session", json={"code": c, "verifier": v}).status_code == 400
    v, c = one()
    real = app.state.clock
    app.state.clock = lambda: real() + 61
    assert client.post("/api/session", json={"code": c, "verifier": v}).status_code == 400
    app.state.clock = real
    assert client.post("/api/session", json={"code": "", "verifier": ""}).status_code == 400
    assert client.post("/api/session", content=b"not json").status_code == 400


@pytest.mark.parametrize("provider", ["google", "apple"])
def test_cancel_returns_error_cancel(client, provider):
    """11.1 のサインインの 9: 断った戻り(error が付く、code が無い)は next?error=cancel。"""
    _, q = start(client, provider)
    r = come_back(client, provider, q, None, error="user_cancelled_authorize")
    assert r.status_code == 303 and r.headers["location"] == RETURN + "?error=cancel"


def test_apple_enabled_by_settings_only(fake, tmp_path, home):
    """11.1 のサインインの 10: APPLE_SERVICES_ID が無い時、providers は google だけで /login/apple は 404。
    設定を足すと google と apple(コードは同じ)。"""
    from fastapi.testclient import TestClient

    from digitalkey.madoguchi.server import create_app
    only_google = {k: v for k, v in make_env(fake[1], tmp_path).items() if not k.startswith("APPLE_")}
    a = create_app(only_google)
    c = TestClient(a, follow_redirects=False)
    assert c.get("/api/config").json()["providers"] == ["google"]
    assert c.get("/login/apple", params={"next": RETURN, "bind": sha("v")}).status_code == 404
    assert c.post("/callback/apple", data={"code": "x", "state": "y"}).status_code in (404, 405)
    a.state.db.close()
    b = create_app(make_env(fake[1], tmp_path))
    assert TestClient(b).get("/api/config").json()["providers"] == ["google", "apple"]
    b.state.db.close()


def test_config_shape(client):
    """4.1: providers、kinds、limits。"""
    assert client.get("/api/config").json() == {
        "providers": ["google", "apple"], "kinds": ["質問", "相談", "教室", "そのほか"],
        "limits": {"subject": 200, "body": 5000}}


def test_logout_and_expiry(app, client):
    """11.1 のサインインの 11: サインアウトの後、同じ札は 401。寿命を過ぎた札は 401。"""
    s = sign_in(client, "google", "google-hana", "hana@example.jp")
    assert client.post("/api/logout", headers=auth(s.token)).status_code == 200
    assert client.get("/api/me", headers=auth(s.token)).status_code == 401
    s = sign_in(client, "google", "google-hana", "hana@example.jp")
    real = app.state.clock
    app.state.clock = lambda: real() + 12 * 3600 + 1
    assert client.get("/api/me", headers=auth(s.token)).status_code == 401
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": s.token}).status_code == 401


# ---- お問い合わせとコピー(番号なし) ----

def test_toiawase_send_list_delete(client):
    """11.1 のお問い合わせの 1: 送る、一覧、消す。ほかの人の問い合わせは一覧に出ず、消すと 404。"""
    a = sign_in(client, "google", "google-hana", "hana@example.jp")
    b = sign_in(client, "google", "google-taro", "taro@example.jp")
    r = _send(client, a.token)
    assert r.status_code == 200, r.text
    one = r.json()
    assert set(one) == {"id", "kind", "subject", "body", "reply", "status", "created"}
    assert one["status"] == "新しい" and one["reply"] is True
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", one["created"])
    second = _send(client, a.token, subject="二つ目").json()
    assert [x["id"] for x in client.get("/api/toiawase", headers=auth(a.token)).json()] == [second["id"], one["id"]]
    assert client.get("/api/toiawase", headers=auth(b.token)).json() == []
    assert client.delete(f"/api/toiawase/{one['id']}", headers=auth(b.token)).status_code == 404
    assert client.delete(f"/api/toiawase/{one['id']}", headers=auth(a.token)).status_code == 200
    assert client.delete(f"/api/toiawase/{one['id']}", headers=auth(a.token)).status_code == 404


def test_status_is_set_by_server(client):
    """11.1 のお問い合わせの 2: 本文に status を入れても、作られた一件は 新しい。"""
    a = sign_in(client, "google", "google-hana", "hana@example.jp")
    assert _send(client, a.token, status="閉じた").json()["status"] == "新しい"


@pytest.mark.parametrize("over", [{"kind": "ほか"}, {"subject": ""}, {"subject": "  \n"}, {"body": ""},
                                  {"subject": "あ" * 201}, {"body": "あ" * 5001}, {"reply": "yes"},
                                  {"subject": 3}])
def test_toiawase_checks(client, over):
    """11.1 のお問い合わせの 3: 種類が 4 つのほか、件名か本文が空、上限を超える、reply が真偽でない時は 422 と日本語の文の列。"""
    a = sign_in(client, "google", "google-hana", "hana@example.jp")
    r = _send(client, a.token, **over)
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], list) and r.json()["detail"]
    assert client.get("/api/toiawase", headers=auth(a.token)).json() == []


def test_reply_needs_email(client):
    """11.1 のお問い合わせの 3、4.8: reply が真で email が空の口座は 422。偽なら送れる。"""
    a = sign_in(client, "google", "google-noemail", "", override={"email_verified": False})
    r = _send(client, a.token)
    assert r.status_code == 422 and "返事を送るメールアドレスを受け取っていません" in r.json()["detail"]
    assert _send(client, a.token, reply=False).status_code == 200


def test_per_day_limit(fake, tmp_path, home):
    """11.1 のお問い合わせの 4: 一日の件数を超えると 429。"""
    from fastapi.testclient import TestClient

    from digitalkey.madoguchi.server import create_app
    a = create_app(make_env(fake[1], tmp_path, MADOGUCHI_PER_DAY="2"))
    c = TestClient(a, follow_redirects=False)
    s = sign_in(c, "google", "google-hana", "hana@example.jp")
    assert _send(c, s.token).status_code == 200
    assert _send(c, s.token).status_code == 200
    assert _send(c, s.token).status_code == 429
    a.state.db.close()


def test_body_size_limit(fake, tmp_path, home):
    """4.8: 人の API の本文の上限を超えると 413。"""
    from fastapi.testclient import TestClient

    from digitalkey.madoguchi.server import create_app
    a = create_app(make_env(fake[1], tmp_path, MADOGUCHI_BODY_BYTES="200"))
    c = TestClient(a, follow_redirects=False)
    s = sign_in(c, "google", "google-hana", "hana@example.jp")
    assert _send(c, s.token, body="あ" * 100).status_code == 413
    a.state.db.close()


def test_my_copy_only(client):
    """11.1 のお問い合わせの 5: GET /api/shoukai は本人の物だけ。無ければ {"copy": null}。"""
    a = sign_in(client, "google", "google-hana", "hana@example.jp")
    b = sign_in(client, "google", "google-taro", "taro@example.jp")
    assert _put(client, [item(a.number)]).status_code == 200
    assert client.get("/api/shoukai", headers=auth(a.token)).json()["copy"]["issuer"] == ISSUER
    assert client.get("/api/shoukai", headers=auth(b.token)).json() == {"copy": None}


def test_place_copies(app, client):
    """11.1 のお問い合わせの 6、8.4: A(時刻 と made_at だけ違う)、B(鍵の状態が違う)、C(無い)を置くと、
    created が C、updated が B、same が 1。B を外すと deleted。dry_run では変わらない。違う issuer は 409、空は 400。"""
    a, b, c = (sign_in(client, "google", f"google-{n}", f"{n}@example.jp") for n in ("a", "b", "c"))
    assert _put(client, [item(a.number), item(b.number)]).json()["created"] == [a.number, b.number]
    later = "2026-12-11T09:00"
    files = [item(a.number, later), item(b.number, later, "止まった"), item(c.number, later)]
    dry = _put(client, files, dry=True).json()
    assert dry == {"created": [c.number], "updated": [b.number], "deleted": [], "same": 1, "failed": [],
                   "dry_run": True}
    assert app.state.db.one("SELECT COUNT(*) FROM shoukai")[0] == 2
    got = _put(client, files).json()
    assert got == dict(dry, dry_run=False)
    rows = {r["number"]: r for r in app.state.db.all("SELECT * FROM shoukai")}
    assert rows[a.number]["made_at"] == "2026-12-10T12:00"          # A に触れない
    assert rows[b.number]["made_at"] == later and json.loads(rows[b.number]["sheet"])["鍵"][0]["状態"] == "止まった"
    gone = _put(client, [item(a.number, later), item(c.number, later)]).json()
    assert gone["deleted"] == [b.number] and gone["same"] == 2
    assert _put(client, [item(a.number, issuer=OTHER_ISSUER)]).status_code == 409
    assert _put(client, []).status_code == 400
    assert _put(client, [{"owner": a.number}]).status_code == 400
    assert app.state.db.one("SELECT COUNT(*) FROM shoukai")[0] == 2


def test_delete_account_cascades(app, client):
    """11.1 のお問い合わせの 7: DELETE /api/account の後、その人の口座、札、問い合わせ、コピーが無い。"""
    a = sign_in(client, "google", "google-hana", "hana@example.jp")
    b = sign_in(client, "google", "google-taro", "taro@example.jp")
    _send(client, a.token)
    _send(client, b.token)
    _put(client, [item(a.number), item(b.number)])
    assert client.delete("/api/account", headers=auth(a.token)).status_code == 200
    db = app.state.db
    for table in ("kouza", "fuda", "toiawase", "shoukai"):
        assert db.one(f"SELECT COUNT(*) FROM {table} WHERE number = ?", (a.number,))[0] == 0, table
        assert db.one(f"SELECT COUNT(*) FROM {table} WHERE number = ?", (b.number,))[0] >= 1, table
    assert client.get("/api/me", headers=auth(a.token)).status_code == 401


# ---- 守り(番号なし) ----

def test_cors_only_for_the_page(client):
    """11.1 の守りの 1: Origin が頁の origin の時だけ許しが付き、Allow-Credentials は付かない。"""
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    ok = client.options("/api/toiawase", headers={"Origin": ORIGIN, **pre})
    assert ok.headers.get("access-control-allow-origin") == ORIGIN
    assert "access-control-allow-credentials" not in ok.headers
    bad = client.options("/api/toiawase", headers={"Origin": "https://evil.example.test", **pre})
    assert bad.headers.get("access-control-allow-origin") != "https://evil.example.test"
    g = client.get("/api/config", headers={"Origin": "https://evil.example.test"})
    assert "access-control-allow-origin" not in g.headers


def test_rate_limit_and_ip_header(fake, tmp_path, home):
    """11.1 の守りの 2: 回数の制限を小さくすると 429。MADOGUCHI_CLIENT_IP_HEADER は 127.0.0.1 から来た時だけ読む。"""
    from fastapi.testclient import TestClient

    from digitalkey.madoguchi.server import create_app
    a = create_app(make_env(fake[1], tmp_path, MADOGUCHI_RATE_COUNT="2", MADOGUCHI_CLIENT_IP_HEADER="CF-Connecting-IP"))
    params = {"next": RETURN, "bind": sha("v")}
    local = TestClient(a, follow_redirects=False, client=("127.0.0.1", 50000))
    for ip in ("192.0.2.1", "192.0.2.2"):
        h = {"CF-Connecting-IP": ip}
        assert local.get("/login/google", params=params, headers=h).status_code == 303
        assert local.get("/login/google", params=params, headers=h).status_code == 303
        assert local.get("/login/google", params=params, headers=h).status_code == 429
    far = TestClient(a, follow_redirects=False, client=("198.51.100.7", 50000))
    for n in range(3):
        r = far.get("/login/google", params=params, headers={"CF-Connecting-IP": f"192.0.2.{10 + n}"})
        assert r.status_code == (429 if n == 2 else 303)    # ヘッダを信じず、198.51.100.7 で数える
    a.state.db.close()


def test_refuses_bad_settings(fake, tmp_path, home):
    """11.1 の守りの 3: 足りない設定、半分だけの提供者、権限の広い APPLE_KEY_FILE と DB では起動しない。"""
    from digitalkey.madoguchi.db import DBError
    from digitalkey.madoguchi.server import ConfigError, create_app
    good = make_env(fake[1], tmp_path)
    for name in ("MADOGUCHI_BASE_URL", "MADOGUCHI_RETURN_URLS", "MADOGUCHI_DB"):
        with pytest.raises(ConfigError, match=name):
            create_app({k: v for k, v in good.items() if k != name})
    with pytest.raises(ConfigError, match="APPLE_KEY_FILE"):
        create_app({k: v for k, v in good.items() if k != "APPLE_KEY_FILE"})
    with pytest.raises(ConfigError, match="127.0.0.1"):
        create_app(dict(good, GOOGLE_ISSUER="https://accounts.example.test"))
    with pytest.raises(ConfigError):
        create_app(dict(good, MADOGUCHI_SHOUKAI_TOKEN_SHA256="not-a-hash"))
    wide = tmp_path / "wide.p8"
    wide.write_text(open(good["APPLE_KEY_FILE"], encoding="utf-8").read(), encoding="utf-8")
    os.chmod(wide, 0o644)
    with pytest.raises(ConfigError, match="権限"):
        create_app(dict(good, APPLE_KEY_FILE=str(wide)))
    db = tmp_path / "open.db"
    sqlite3.connect(db).close()
    os.chmod(db, 0o644)
    with pytest.raises(DBError, match="権限"):
        create_app(dict(good, MADOGUCHI_DB=str(db)))


def test_db_file_is_private(app):
    """3.1: サーバーが作った DB のファイルの権限は 600。"""
    assert os.stat(app.state.db.path).st_mode & 0o777 == 0o600


def test_security_headers_and_stale_page(client):
    """12 章: 応答に nosniff と CSP(default-src 'none')。古い state の頁は固定の文で、要求の値を入れない。"""
    r = client.get("/callback/google", params={"state": "<script>x</script>", "code": "c"})
    assert r.status_code == 400
    assert "<script>x" not in r.text and "やり直して" in r.text
    assert r.headers["content-security-policy"].startswith("default-src 'none'")
    assert r.headers["x-content-type-options"] == "nosniff"

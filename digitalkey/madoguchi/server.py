# SPDX-License-Identifier: AGPL-3.0-or-later
"""窓口のサーバー(お問い合わせと照会。窓口仕様書 3 章、4 章)。

    digitalkey madoguchi serve [--port 8790]          # deb2 で、Caddy の後ろ(127.0.0.1 だけで待ち受ける)
    digitalkey madoguchi serve --fake [--port 8790]   # 手元で、偽の Google と Apple と頁の写しで試す

Google と Apple のサインイン(OpenID Connect の認可コードの流れ)を、このサーバーが直に受けます。サインインの後は、
1 回だけ使える引き換えの番号(1 分で切れる)を付けて頁に戻し、頁は POST /api/session で札に替えます。札はアドレスに
出ません。データベース(SQLite 一つ)には、札と引き換えの番号のハッシュだけを置きます。名前は求めません。預かるのは、
提供者の人ごとの番号(sub)、提供者が確かめたメールアドレス、お問い合わせと照会用のコピーだけです。

設定は環境変数で渡します(deb2 では systemd の EnvironmentFile。権限 600 のファイル。見本は
deploy/madoguchi/madoguchi-server.env.example)。秘密の値は引数で受けません。

  MADOGUCHI_BASE_URL              このサーバーの外からのアドレス(本番 https://auth.aiseed.dev)
  MADOGUCHI_RETURN_URLS           サインインの後に戻してよい頁(空白で区切る。完全に同じ物だけ)。CORS の origin も、ここから
  MADOGUCHI_DB                    SQLite のファイル(権限 600。無ければ作る)
  GOOGLE_CLIENT_ID、GOOGLE_CLIENT_SECRET            あれば Google を有効にする
  APPLE_SERVICES_ID、APPLE_TEAM_ID、APPLE_KEY_ID、APPLE_KEY_FILE   あれば Apple を有効にする(鍵のファイルは権限 600)
  MADOGUCHI_SHOUKAI_TOKEN_SHA256  置きに行く道具の札の SHA-256(空白で区切って複数)。`digitalkey madoguchi token` が出す
  MADOGUCHI_CLIENT_IP_HEADER      本人の IP を運ぶヘッダの名(例 CF-Connecting-IP)。127.0.0.1 から来た要求の時だけ読む
  MADOGUCHI_SESSION_HOURS(12)、MADOGUCHI_SUBJECT_MAX(200)、MADOGUCHI_BODY_MAX(5000)、MADOGUCHI_PER_DAY(20)、
  MADOGUCHI_RATE_COUNT(30)、MADOGUCHI_RATE_SECONDS(60)、MADOGUCHI_BODY_BYTES(65536)、MADOGUCHI_KIKAI_BYTES(10485760)
                                  札の寿命(時間)、件名と本文の上限(文字)、一つの口座が 24 時間に送れる数、一つの IP が
                                  口の組ごとに呼べる回数と秒、要求の本文の上限(バイト)。括弧の中は既定の値

API(人の札は Authorization: Bearer <札>):

  GET  /api/config                      有効な提供者、種類、長さの上限
  GET  /login/{google|apple}?next=&bind=   サインインを始める(bind は頁の控えの SHA-256)
  GET  /callback/google、POST /callback/apple   提供者からの戻り(Apple は form_post)
  POST /api/session {code, verifier}    引き換えの番号を札に替える
  POST /api/logout                      札を消す
  GET  /api/me                          窓口の番号、提供者、確かめたメールアドレス
  DELETE /api/account                   自分の口座を消す(問い合わせとコピーも消える)
  GET、POST /api/toiawase、DELETE /api/toiawase/{id}   自分のお問い合わせ
  GET  /api/shoukai                     自分の照会用のコピー
  PUT  /api/kikai/shoukai[?dry_run=1]   照会用のコピーを置く(役 shoukai の札だけ)

要求ごとのアクセスの記録は書きません(戻りの URL と札を記録に残さないため)。
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import secrets
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from pathlib import Path

import jwt
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse

from . import copies
from .db import KINDS, STATUSES, DBError, Store, check_private, day, new_number, stamp

STATE_SECONDS = 600         # サインインの途中(state)が使える長さ
CODE_SECONDS = 60           # 引き換えの番号が使える長さ
PURGE_SECONDS = 60          # 切れた物を消す間隔
PROVIDER_TIMEOUT = 10       # 提供者を待つ秒
LEEWAY = 60                 # id_token の時刻の許す幅(秒)
APPLE_SECRET_SECONDS = 300  # Apple のクライアントのシークレット(JWT)の長さ。Apple の上限は 15777000 秒
DEFAULT_PORT = 8790
NEW = STATUSES[0]
DEFAULTS = {
    "MADOGUCHI_SESSION_HOURS": 12,
    "MADOGUCHI_SUBJECT_MAX": 200,
    "MADOGUCHI_BODY_MAX": 5000,
    "MADOGUCHI_PER_DAY": 20,
    "MADOGUCHI_RATE_COUNT": 30,
    "MADOGUCHI_RATE_SECONDS": 60,
    "MADOGUCHI_BODY_BYTES": 65536,
    "MADOGUCHI_KIKAI_BYTES": 10 * 1024 * 1024,
}
PROVIDER_ORDER = ("google", "apple")
BIND_RE = re.compile(r"[0-9a-f]{64}")
HASH_RE = re.compile(r"[0-9a-f]{64}")
LOCAL = ("127.0.0.1", "::1")
LOCAL_ISSUER = "http://127.0.0.1:"


class ConfigError(Exception):
    """設定の誤り。起動しない。文に秘密の値を入れない。"""


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


# ---- 提供者(窓口仕様書 4.3〜4.6) -------------------------------------------------


class Provider:
    """OpenID Connect の提供者。接続先は公開の設定(discovery)から読む。"""

    name = ""
    scope = ""
    form_post = False

    def __init__(self, issuer: str, client_id: str) -> None:
        self.issuer = issuer.rstrip("/")
        self.client_id = client_id
        self.accepted_iss = {self.issuer}
        self._conf = None
        self._jwks = None
        self._lock = threading.Lock()

    def conf(self) -> dict:
        with self._lock:
            if self._conf is None:
                url = self.issuer + "/.well-known/openid-configuration"
                with urllib.request.urlopen(url, timeout=PROVIDER_TIMEOUT) as r:
                    conf = json.load(r)
                if str(conf.get("issuer", "")).rstrip("/") != self.issuer:
                    raise RuntimeError("discovery の issuer が合いません")
                self._jwks = jwt.PyJWKClient(conf["jwks_uri"], timeout=PROVIDER_TIMEOUT)
                self._conf = conf
            return self._conf

    def authorize_url(self, redirect_uri: str, state: str, nonce: str) -> str:
        q = {"response_type": "code", "client_id": self.client_id, "redirect_uri": redirect_uri,
             "scope": self.scope, "state": state, "nonce": nonce}
        if self.form_post:
            q["response_mode"] = "form_post"
        return self.conf()["authorization_endpoint"] + "?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)

    def client_secret(self) -> str:
        raise NotImplementedError

    def exchange(self, code: str, redirect_uri: str) -> str:
        """code を札の口で id_token に替える(4.5)。"""
        body = urllib.parse.urlencode({
            "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
            "client_id": self.client_id, "client_secret": self.client_secret()}).encode()
        req = urllib.request.Request(self.conf()["token_endpoint"], data=body, headers={
            "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=PROVIDER_TIMEOUT) as r:
            token = json.load(r).get("id_token")
        if not isinstance(token, str) or not token:
            raise RuntimeError("id_token がありません")
        return token

    def verify(self, id_token: str, nonce: str) -> dict:
        """id_token の署名(RS256)、iss、aud、exp、iat、nonce、sub を確かめ、中身を返す(4.6)。"""
        self.conf()
        key = self._jwks.get_signing_key_from_jwt(id_token)
        claims = jwt.decode(id_token, key.key, algorithms=["RS256"], audience=self.client_id, leeway=LEEWAY,
                            options={"require": ["exp", "iat", "sub", "iss", "aud"], "verify_iss": False})
        if claims.get("iss") not in self.accepted_iss:
            raise jwt.InvalidIssuerError("iss が合いません")
        if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
            raise jwt.InvalidTokenError("nonce が合いません")
        if not isinstance(claims.get("sub"), str) or not claims["sub"]:
            raise jwt.InvalidTokenError("sub がありません")
        return claims


class Google(Provider):
    name = "google"
    scope = "openid email"

    def __init__(self, env: dict) -> None:
        super().__init__(env.get("GOOGLE_ISSUER") or "https://accounts.google.com", env["GOOGLE_CLIENT_ID"])
        self._secret = env["GOOGLE_CLIENT_SECRET"]
        # Google の説明書: iss は https://accounts.google.com か accounts.google.com
        self.accepted_iss.add(self.issuer.split("://", 1)[-1])

    def client_secret(self) -> str:
        return self._secret


class Apple(Provider):
    name = "apple"
    scope = "email"
    form_post = True   # scope を求めたので、Apple の決まりで戻りは POST(form_post)

    def __init__(self, env: dict) -> None:
        super().__init__(env.get("APPLE_ISSUER") or "https://appleid.apple.com", env["APPLE_SERVICES_ID"])
        self.team, self.key_id = env["APPLE_TEAM_ID"], env["APPLE_KEY_ID"]
        path = Path(env["APPLE_KEY_FILE"]).expanduser()
        try:
            check_private(path, "Apple の鍵のファイル")
            self._key = path.read_text(encoding="utf-8")
        except DBError as e:
            raise ConfigError(str(e)) from None
        except (OSError, UnicodeDecodeError):
            raise ConfigError(f"Apple の鍵のファイルが読めません({path})") from None

    def client_secret(self) -> str:
        # Apple の決まり: .p8 の鍵で署名する ES256 の JWT。やり取りのたびに短い物を作る
        now = int(time.time())
        return jwt.encode({"iss": self.team, "iat": now, "exp": now + APPLE_SECRET_SECONDS,
                           "aud": "https://appleid.apple.com", "sub": self.client_id},
                          self._key, algorithm="ES256", headers={"kid": self.key_id})


def providers_from(env: dict) -> dict[str, Provider]:
    """設定から有効な提供者を作る。半分だけの設定は ConfigError。"""
    out: dict[str, Provider] = {}
    groups = {"google": (Google, ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")),
              "apple": (Apple, ("APPLE_SERVICES_ID", "APPLE_TEAM_ID", "APPLE_KEY_ID", "APPLE_KEY_FILE"))}
    for name in PROVIDER_ORDER:
        cls, names = groups[name]
        have = [n for n in names if env.get(n)]
        if not have:
            continue
        if len(have) != len(names):
            raise ConfigError(f"{name} の設定が足りません({'、'.join(n for n in names if not env.get(n))})")
        issuer = env.get(f"{name.upper()}_ISSUER", "")
        if issuer and not issuer.startswith(LOCAL_ISSUER):
            raise ConfigError(f"{name.upper()}_ISSUER は試しの http://127.0.0.1:<ポート> の形だけを受けます")
        out[name] = cls(env)
    return out


# ---- 回数の制限(12 章) --------------------------------------------------------------


class Limiter:
    """IP と口の組ごとに、一定の秒の間の回数を数える。プロセスの中だけに持つ。"""

    def __init__(self, count: int, seconds: int) -> None:
        self.count, self.seconds = count, seconds
        self.hits: dict[tuple[str, str], deque] = {}
        self.lock = threading.Lock()

    def hit(self, group: str, ip: str, now: float) -> bool:
        with self.lock:
            q = self.hits.setdefault((group, ip), deque())
            while q and q[0] <= now - self.seconds:
                q.popleft()
            if len(q) >= self.count:
                return False
            q.append(now)
            return True

    def prune(self, now: float) -> None:
        with self.lock:
            for k in [k for k, q in self.hits.items() if not q or q[-1] <= now - self.seconds]:
                del self.hits[k]


# ---- 設定 --------------------------------------------------------------------------


def settings_from(env: dict) -> dict:
    out = {}
    missing = [n for n in ("MADOGUCHI_BASE_URL", "MADOGUCHI_RETURN_URLS", "MADOGUCHI_DB") if not env.get(n)]
    if missing:
        raise ConfigError(f"設定が足りません({'、'.join(missing)})")
    for name, default in DEFAULTS.items():
        raw = env.get(name, "")
        if not raw:
            out[name] = default
            continue
        if not raw.isdigit() or int(raw) < 1:
            raise ConfigError(f"{name} は 1 以上の整数にしてください")
        out[name] = int(raw)
    hashes = env.get("MADOGUCHI_SHOUKAI_TOKEN_SHA256", "").split()
    if any(not HASH_RE.fullmatch(h) for h in hashes):
        raise ConfigError("MADOGUCHI_SHOUKAI_TOKEN_SHA256 は 64 桁の小文字の 16 進(空白で区切る)にしてください")
    out["hashes"] = hashes
    out["base"] = env["MADOGUCHI_BASE_URL"].rstrip("/")
    out["returns"] = env["MADOGUCHI_RETURN_URLS"].split()
    out["ip_header"] = env.get("MADOGUCHI_CLIENT_IP_HEADER", "").strip()
    out["db"] = env["MADOGUCHI_DB"]
    return out


def origins_of(urls: list[str]) -> list[str]:
    out = set()
    for u in urls:
        p = urllib.parse.urlsplit(u)
        if p.scheme in ("https", "http") and p.netloc:
            out.add(f"{p.scheme}://{p.netloc}")
    return sorted(out)


# ---- アプリ ------------------------------------------------------------------------


def create_app(env: dict | None = None, providers: dict | None = None, clock=time.time) -> FastAPI:
    """窓口のサーバーのアプリを作る。設定の誤りは ConfigError、DB の誤りは DBError。"""
    env = dict(os.environ if env is None else env)
    cfg = settings_from(env)
    provs = providers if providers is not None else providers_from(env)
    db = Store(Path(cfg["db"]).expanduser())
    base, returns = cfg["base"], cfg["returns"]
    limiter = Limiter(cfg["MADOGUCHI_RATE_COUNT"], cfg["MADOGUCHI_RATE_SECONDS"])
    last_purge = [0.0]

    app = FastAPI(title="窓口", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db, app.state.clock, app.state.limiter, app.state.cfg = db, clock, limiter, cfg
    app.add_middleware(CORSMiddleware, allow_origins=origins_of(returns), allow_credentials=False,
                       allow_methods=["GET", "POST", "DELETE"], allow_headers=["Authorization", "Content-Type"])

    @app.middleware("http")
    async def headers(request: Request, call_next):
        res = await call_next(request)
        res.headers.setdefault("X-Content-Type-Options", "nosniff")
        res.headers.setdefault("Referrer-Policy", "no-referrer")
        res.headers.setdefault("Cache-Control", "no-store")
        if not request.url.path.startswith(("/contact/", "/css/", "/js/")):   # 手元の写し(--fake)のほか
            res.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        return res

    def now() -> float:
        return app.state.clock()

    def purge(force: bool = False) -> None:
        t = now()
        if not force and t - last_purge[0] < PURGE_SECONDS:
            return
        last_purge[0] = t
        db.run("DELETE FROM fuda WHERE expires <= ?", (stamp(t),))
        db.run("DELETE FROM signin WHERE created <= ?", (stamp(t - STATE_SECONDS),))
        db.run("DELETE FROM hikikae WHERE created <= ?", (stamp(t - CODE_SECONDS),))
        limiter.prune(t)

    def client_ip(request: Request) -> str:
        host = request.client.host if request.client else ""
        if cfg["ip_header"] and host in LOCAL:
            v = request.headers.get(cfg["ip_header"], "")
            if v:
                return v.split(",")[0].strip()
        return host

    def limit(request: Request, group: str) -> None:
        if not limiter.hit(group, client_ip(request), now()):
            raise HTTPException(429, "続けて送りすぎました")

    async def read_body(request: Request, most: int) -> bytes:
        cl = request.headers.get("content-length", "")
        if cl.isdigit() and int(cl) > most:
            raise HTTPException(413, "長すぎます")
        buf = bytearray()
        async for chunk in request.stream():
            buf += chunk
            if len(buf) > most:
                raise HTTPException(413, "長すぎます")
        return bytes(buf)

    async def read_json(request: Request, most: int):
        raw = await read_body(request, most)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise HTTPException(400, "中身を読めませんでした") from None

    def bearer(authorization: str) -> str:
        if not authorization.startswith("Bearer "):
            return ""
        return authorization[7:].strip()

    def person(authorization: str):
        purge()
        t = bearer(authorization)
        row = db.one("SELECT kouza.*, fuda.hash AS fuda FROM fuda JOIN kouza USING (number) "
                     "WHERE fuda.hash = ? AND fuda.expires > ?", (digest(t), stamp(now()))) if t else None
        if not row:
            raise HTTPException(401, "サインインしてください")
        return row

    def machine(authorization: str) -> None:
        t = bearer(authorization)
        h = digest(t) if t else ""
        if not (t and any(secrets.compare_digest(h, x) for x in cfg["hashes"])):
            raise HTTPException(401, "札が合いません")

    def back(next_url: str, params: dict) -> RedirectResponse:
        sep = "&" if "?" in next_url else "?"
        return RedirectResponse(next_url + sep + urllib.parse.urlencode(params), 303)

    # ---- サインイン ----

    @app.get("/api/config")
    def config():
        return {"providers": [n for n in PROVIDER_ORDER if n in provs], "kinds": list(KINDS),
                "limits": {"subject": cfg["MADOGUCHI_SUBJECT_MAX"], "body": cfg["MADOGUCHI_BODY_MAX"]}}

    @app.get("/login/{name}")
    def login(name: str, request: Request, next: str = "", bind: str = ""):
        limit(request, "login")
        p = provs.get(name)
        if not p:
            raise HTTPException(404, "この方法ではサインインできません")
        if next not in returns:
            raise HTTPException(400, "戻り先が登録されていません")
        if not BIND_RE.fullmatch(bind):
            raise HTTPException(400, "サインインの控えがありません")
        purge()
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        try:
            url = p.authorize_url(f"{base}/callback/{name}", state, nonce)
        except Exception:
            raise HTTPException(502, "提供者につながりません") from None
        db.run("INSERT INTO signin VALUES (?, ?, ?, ?, ?, ?)", (state, name, nonce, next, bind, stamp(now())))
        return RedirectResponse(url, 303)

    def stale_page() -> HTMLResponse:
        link = html.escape(returns[0], quote=True) if returns else ""
        body = ('<!DOCTYPE html><html lang="ja"><meta charset="utf-8"><title>窓口</title>'
                "<p>サインインをやり直してください。</p>"
                + (f'<p><a href="{link}">お問い合わせと照会の頁へ</a></p>' if link else "") + "</html>")
        return HTMLResponse(body, 400)

    def finish(name: str, code: str, state: str, error: str):
        row = db.one("DELETE FROM signin WHERE state = ? RETURNING *", (state,)) if state else None
        if not row or row["provider"] != name or row["created"] <= stamp(now() - STATE_SECONDS):
            return stale_page()
        if error or not code:
            return back(row["next"], {"error": "cancel"})
        p = provs[name]
        try:
            claims = p.verify(p.exchange(code, f"{base}/callback/{name}"), row["nonce"])
        except Exception:
            return back(row["next"], {"error": "signin"})
        verified = claims.get("email_verified") in (True, "true")
        email = claims.get("email") if verified and isinstance(claims.get("email"), str) else ""
        t = now()
        one = secrets.token_urlsafe(32)
        with db.tx() as c:
            r = c.execute("SELECT number FROM kouza WHERE provider = ? AND sub = ?", (name, claims["sub"])).fetchone()
            if r:
                number = r["number"]
                c.execute("UPDATE kouza SET email = ?, last_signin = ? WHERE number = ?", (email, day(t), number))
            else:
                number = new_number()
                while c.execute("SELECT 1 FROM kouza WHERE number = ?", (number,)).fetchone():
                    number = new_number()
                c.execute("INSERT INTO kouza VALUES (?, ?, ?, ?, ?, ?)",
                          (number, name, claims["sub"], email, stamp(t), day(t)))
            c.execute("INSERT INTO hikikae VALUES (?, ?, ?, ?)", (digest(one), number, row["bind"], stamp(t)))
        return back(row["next"], {"code": one})

    if "google" in provs:
        @app.get("/callback/google")
        def callback_google(request: Request, code: str = "", state: str = "", error: str = ""):
            limit(request, "login")
            return finish("google", code, state, error)

    if "apple" in provs:
        @app.post("/callback/apple")
        async def callback_apple(request: Request):
            limit(request, "login")
            raw = await read_body(request, cfg["MADOGUCHI_BODY_BYTES"])
            try:
                form = dict(urllib.parse.parse_qsl(raw.decode("utf-8")))
            except UnicodeDecodeError:
                form = {}
            # 使うのは code、state、error だけ。id_token と user(名前)は読まない
            return finish("apple", form.get("code", ""), form.get("state", ""), form.get("error", ""))

    @app.post("/api/session")
    async def session(request: Request):
        limit(request, "session")
        body = await read_json(request, cfg["MADOGUCHI_BODY_BYTES"])
        code = str(body.get("code", "")) if isinstance(body, dict) else ""
        verifier = str(body.get("verifier", "")) if isinstance(body, dict) else ""
        row = db.one("DELETE FROM hikikae WHERE hash = ? RETURNING *", (digest(code),)) if code else None
        t = now()
        if (not row or row["created"] <= stamp(t - CODE_SECONDS) or not verifier
                or not secrets.compare_digest(digest(verifier), row["bind"])):
            raise HTTPException(400, "サインインをやり直してください")
        token = secrets.token_urlsafe(32)
        db.run("INSERT INTO fuda VALUES (?, ?, ?)",
               (digest(token), row["number"], stamp(t + cfg["MADOGUCHI_SESSION_HOURS"] * 3600)))
        return {"token": token}

    @app.post("/api/logout")
    def logout(authorization: str = Header("")):
        s = person(authorization)
        db.run("DELETE FROM fuda WHERE hash = ?", (s["fuda"],))
        return {"ok": True}

    @app.get("/api/me")
    def me(authorization: str = Header("")):
        s = person(authorization)
        return {"number": s["number"], "provider": s["provider"], "email": s["email"]}

    @app.delete("/api/account")
    def delete_account(request: Request, authorization: str = Header("")):
        s = person(authorization)
        limit(request, "write")
        db.run("DELETE FROM kouza WHERE number = ?", (s["number"],))
        return {"ok": True}

    # ---- お問い合わせ ----

    def as_item(r) -> dict:
        return {"id": r["id"], "kind": r["kind"], "subject": r["subject"], "body": r["body"],
                "reply": bool(r["reply"]), "status": r["status"], "created": r["created"]}

    @app.get("/api/toiawase")
    def my_toiawase(authorization: str = Header("")):
        s = person(authorization)
        rows = db.all("SELECT * FROM toiawase WHERE number = ? ORDER BY created DESC, rowid DESC", (s["number"],))
        return [as_item(r) for r in rows]

    @app.post("/api/toiawase")
    async def send(request: Request, authorization: str = Header("")):
        s = person(authorization)
        limit(request, "write")
        body = await read_json(request, cfg["MADOGUCHI_BODY_BYTES"])
        if not isinstance(body, dict):
            raise HTTPException(422, ["中身の形が違います"])
        kind, subject, text, reply = body.get("kind"), body.get("subject"), body.get("body"), body.get("reply")
        problems = []
        if kind not in KINDS:
            problems.append("種類は " + "、".join(KINDS) + " のどれかにしてください")
        for label, v, most in (("件名", subject, cfg["MADOGUCHI_SUBJECT_MAX"]),
                               ("本文", text, cfg["MADOGUCHI_BODY_MAX"])):
            if not isinstance(v, str) or not v.strip():
                problems.append(f"{label}を書いてください")
            elif len(v) > most:
                problems.append(f"{label}は {most} 文字までです")
        if not isinstance(reply, bool):
            problems.append("返事が要るかを選んでください")
        elif reply and not s["email"]:
            problems.append("返事を送るメールアドレスを受け取っていません")
        if problems:
            raise HTTPException(422, problems)
        t = now()
        n = db.one("SELECT COUNT(*) FROM toiawase WHERE number = ? AND created > ?",
                   (s["number"], stamp(t - 86400)))[0]
        if n >= cfg["MADOGUCHI_PER_DAY"]:
            raise HTTPException(429, "続けて送りすぎました")
        rid = new_number()
        db.run("INSERT INTO toiawase VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (rid, s["number"], kind, subject, text, int(reply), NEW, stamp(t), stamp(t)))
        return as_item(db.one("SELECT * FROM toiawase WHERE id = ?", (rid,)))

    @app.delete("/api/toiawase/{rid}")
    def remove(rid: str, request: Request, authorization: str = Header("")):
        s = person(authorization)
        limit(request, "write")
        if not db.run("DELETE FROM toiawase WHERE id = ? AND number = ?", (rid, s["number"])):
            raise HTTPException(404, "見つかりません")
        return {"ok": True}

    # ---- 照会用のコピー ----

    @app.get("/api/shoukai")
    def my_copy(authorization: str = Header("")):
        s = person(authorization)
        r = db.one("SELECT * FROM shoukai WHERE number = ?", (s["number"],))
        if not r:
            return {"copy": None}
        return {"copy": {"made_at": r["made_at"], "issuer": r["issuer"], "sheet": json.loads(r["sheet"])}}

    @app.put("/api/kikai/shoukai")
    async def place(request: Request, dry_run: str = "", authorization: str = Header("")):
        limit(request, "kikai")
        machine(authorization)
        data = await read_json(request, cfg["MADOGUCHI_KIKAI_BYTES"])
        try:
            items = copies.check(data)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        trial = dry_run not in ("", "0")
        issuer = items[0]["issuer"]
        t = stamp(now())
        out = {"created": [], "updated": [], "deleted": [], "same": 0, "failed": [], "dry_run": trial}
        with db.tx() as c:
            existing = {r["number"]: r for r in c.execute("SELECT * FROM shoukai ORDER BY rowid")}
            if any(r["issuer"] != issuer for r in existing.values()):
                raise HTTPException(409, "ほかの発行者のコピーがあります")
            accounts = {r["number"] for r in c.execute("SELECT number FROM kouza")}
            for x in items:
                owner = x["owner"]
                r = existing.get(owner)
                sheet = json.dumps(x["sheet"], ensure_ascii=False)
                if owner not in accounts:
                    out["failed"].append({"owner": owner, "reason": "口座がありません"})
                elif r is None:
                    out["created"].append(owner)
                    if not trial:
                        c.execute("INSERT INTO shoukai VALUES (?, ?, ?, ?, ?)", (owner, issuer, x["made_at"], sheet, t))
                elif r["issuer"] == issuer and copies.content(json.loads(r["sheet"])) == copies.content(x["sheet"]):
                    out["same"] += 1
                else:
                    out["updated"].append(owner)
                    if not trial:
                        c.execute("UPDATE shoukai SET issuer = ?, made_at = ?, sheet = ?, placed = ? WHERE number = ?",
                                  (issuer, x["made_at"], sheet, t, owner))
            owners = {x["owner"] for x in items}
            for number in existing:
                if number not in owners:
                    out["deleted"].append(number)
                    if not trial:
                        c.execute("DELETE FROM shoukai WHERE number = ?", (number,))
        return out

    return app


# ---- 手元で試す(--fake) -------------------------------------------------------------


def mount_page_copy(app: FastAPI, base: str) -> None:
    """頁(html/contact/)の写しを、同じ origin の /contact/ に出す。基の URL と CSP を手元の物に替える。"""
    from fastapi.staticfiles import StaticFiles

    root = Path(__file__).resolve().parents[2] / "html"
    page = root / "contact" / "index.html"
    if not page.is_file():
        return
    text = page.read_text(encoding="utf-8").replace("https://auth.aiseed.dev", base)

    @app.get("/contact/")
    def contact():
        return HTMLResponse(text)

    for sub in ("css", "js"):
        if (root / sub).is_dir():
            app.mount(f"/{sub}", StaticFiles(directory=root / sub), name=sub)


def main(argv: list[str] | None = None) -> int:
    """`digitalkey madoguchi serve ...` を動かす(argv は serve の後ろの語)。"""
    ap = argparse.ArgumentParser(prog="digitalkey madoguchi serve", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"127.0.0.1 で待ち受けるポート(既定 {DEFAULT_PORT})")
    ap.add_argument("--fake", action="store_true",
                    help="偽の Google と Apple と頁の写しで、手元で試す(DB は一時の場所。本物のサーバーでは使わない)")
    args = ap.parse_args(argv)
    import uvicorn

    tmp = None
    try:
        if args.fake:
            from . import fake_id
            tmp = tempfile.TemporaryDirectory()
            fake, env = fake_id.start(tmp.name)
            base = f"http://127.0.0.1:{args.port}"
            env |= {"MADOGUCHI_BASE_URL": base, "MADOGUCHI_RETURN_URLS": base + "/contact/",
                    "MADOGUCHI_DB": os.path.join(tmp.name, "madoguchi.db")}
            app = create_app(env)
            mount_page_copy(app, base)
            print(f"{base}/contact/ を開きます(偽の Google と Apple。試すためだけの物です)", flush=True)
        else:
            app = create_app()
    except (ConfigError, DBError) as e:
        sys.stderr.write(f"エラー: {e}\n")
        return 1
    try:
        uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False,
                    server_header=False, log_level="warning")
    finally:
        app.state.db.close()
        if tmp is not None:
            tmp.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())

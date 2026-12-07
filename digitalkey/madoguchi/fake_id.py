# SPDX-License-Identifier: AGPL-3.0-or-later
"""偽の Google と Apple(窓口仕様書 11 章)。窓口のサーバーを、本物の口座なしに手元で試すための物です。
本物のサーバーでは使いません。aiai の moushikomi/fake_id.py と同じ形です。

127.0.0.1 の空いているポートで、二つの提供者の公開の設定(discovery)、署名の鍵(JWKS)、認可の頁、札の口を出します。

- 認可の頁は何も聞かず、架空の人ごとのボタンを出します。Google は GET の戻り(問いに code と state)、
  Apple は POST の戻り(form_post)で返します。
- 札の口は、Google はクライアントのシークレットを、Apple は ES256 の JWT のクライアントのシークレット
  (iss、sub、aud、kid)を確かめ、自分の RSA の鍵で署名した id_token を返します。
- code の中に、id_token に入れる物を JSON で持たせます。テストは code() で、壊れた id_token
  (nonce、aud、iss が違う、exp が過ぎた、ほかの鍵で署名した、email_verified が偽)を出せます。
"""
from __future__ import annotations

import base64
import html
import http.server
import json
import os
import threading
import time
import urllib.parse

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
APPLE_P8 = ec.generate_private_key(ec.SECP256R1())
TEAM, KEY_ID, SERVICES_ID = "TEAM123456", "KEY1234567", "dev.example.madoguchi.web"
GOOGLE_ID, GOOGLE_SECRET = "google-client.example", "google-secret-for-tests"
PEOPLE = [("hana", "hana@example.jp"), ("taro", "taro@example.jp")]


def code(nonce: str, sub: str, email: str = "", **extra) -> str:
    """id_token に入れる物を持たせた、偽の code。extra: override(id_token の中身を上書き)、other_key(ほかの鍵で署名)。"""
    spec = {"nonce": nonce, "sub": sub, "email": email, **extra}
    return base64.urlsafe_b64encode(json.dumps(spec).encode()).decode()


class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, obj, status=200, kind="application/json"):
        data = obj.encode() if isinstance(obj, str) else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def issuer(self, name: str) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/{name}"

    def do_GET(self):
        path, _, query = self.path.partition("?")
        name, _, rest = path.strip("/").partition("/")
        if name not in ("google", "apple"):
            return self.send({}, 404)
        if rest == ".well-known/openid-configuration":
            iss = self.issuer(name)
            return self.send({"issuer": iss, "authorization_endpoint": iss + "/auth",
                              "token_endpoint": iss + "/token", "jwks_uri": iss + "/keys",
                              "id_token_signing_alg_values_supported": ["RS256"]})
        if rest == "keys":
            jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(RSA_KEY.public_key()))
            return self.send({"keys": [jwk | {"kid": "k1", "alg": "RS256", "use": "sig"}]})
        if rest == "auth":
            q = dict(urllib.parse.parse_qsl(query))
            self.server.seen.append(("auth", name, q))
            return self.sign_in_page(name, q)
        self.send({}, 404)

    def sign_in_page(self, name: str, q: dict):
        # 架空の人ごとのボタン。Apple は POST(form_post)、Google は GET で戻す
        buttons = []
        for sub, email in PEOPLE:
            c = code(q.get("nonce", ""), f"{name}-{sub}", email)
            if q.get("response_mode") == "form_post":
                buttons.append(
                    f'<form method="post" action="{html.escape(q.get("redirect_uri", ""))}">'
                    f'<input type="hidden" name="code" value="{c}">'
                    f'<input type="hidden" name="state" value="{html.escape(q.get("state", ""))}">'
                    f'<button>{email}</button></form>')
            else:
                url = q.get("redirect_uri", "") + "?" + urllib.parse.urlencode({"code": c, "state": q.get("state", "")})
                buttons.append(f'<p><a href="{html.escape(url)}">{email}</a></p>')
        cancel = q.get("redirect_uri", "") + "?" + urllib.parse.urlencode(
            {"error": "access_denied", "state": q.get("state", "")})
        if q.get("response_mode") != "form_post":
            buttons.append(f'<p><a href="{html.escape(cancel)}">断る</a></p>')
        self.send(f"<!doctype html><meta charset=utf-8><title>偽の {name}</title>"
                  f"<h1>偽の {name} のサインイン(試すためだけの物)</h1>{''.join(buttons)}",
                  kind="text/html; charset=utf-8")

    def do_POST(self):
        name, _, rest = self.path.strip("/").partition("/")
        form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        self.server.seen.append(("token", name, form))
        if rest != "token" or name not in ("google", "apple"):
            return self.send({}, 404)
        iss = self.issuer(name)
        if name == "apple":
            try:  # Apple のクライアントのシークレット: この Services ID の ES256 の JWT
                c = jwt.decode(form["client_secret"], APPLE_P8.public_key(), algorithms=["ES256"],
                               audience="https://appleid.apple.com")
                assert c["iss"] == TEAM and c["sub"] == form["client_id"] == SERVICES_ID
                assert jwt.get_unverified_header(form["client_secret"])["kid"] == KEY_ID
                assert c["exp"] - c["iat"] <= 15777000
            except Exception:
                return self.send({"error": "invalid_client"}, 400)
        elif form.get("client_secret") != GOOGLE_SECRET or form.get("client_id") != GOOGLE_ID:
            return self.send({"error": "invalid_client"}, 400)
        try:
            spec = json.loads(base64.urlsafe_b64decode(form["code"]))
        except Exception:
            return self.send({"error": "invalid_grant"}, 400)
        now = int(time.time())
        claims = {"iss": iss, "aud": form["client_id"], "sub": spec["sub"], "iat": now, "exp": now + 600,
                  "nonce": spec["nonce"], "email": spec.get("email", ""), "email_verified": True}
        claims |= spec.get("override", {})
        claims = {k: v for k, v in claims.items() if v is not None}
        key = OTHER_KEY if spec.get("other_key") else RSA_KEY
        self.send({"access_token": "fake-access", "token_type": "Bearer",
                   "id_token": jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})})


def start(folder: str, port: int = 0):
    """偽の提供者を立てる(空いているポートか、渡したポート)。(サーバー, 窓口のサーバーに渡す設定) を返す。
    サーバーの seen に、受けた認可の要求と札の口の本文が残る。止める時は shutdown()。"""
    fake = http.server.ThreadingHTTPServer(("127.0.0.1", port), Fake)
    fake.seen = []
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    key_file = os.path.join(folder, "AuthKey_fake.p8")
    fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(APPLE_P8.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    os.chmod(key_file, 0o600)
    p = fake.server_port
    env = {"GOOGLE_CLIENT_ID": GOOGLE_ID, "GOOGLE_CLIENT_SECRET": GOOGLE_SECRET,
           "GOOGLE_ISSUER": f"http://127.0.0.1:{p}/google",
           "APPLE_SERVICES_ID": SERVICES_ID, "APPLE_TEAM_ID": TEAM, "APPLE_KEY_ID": KEY_ID,
           "APPLE_KEY_FILE": key_file, "APPLE_ISSUER": f"http://127.0.0.1:{p}/apple"}
    return fake, env

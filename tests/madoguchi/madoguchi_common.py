"""窓口の試しで共に使う値と関数(conftest.py と試しの両方から import する)。

窓口仕様書 3、4、8、11 章と、設計書 22.7 の形だけを読んで書いた。名前と値は架空の物。
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

ENV_NAMES = ("MADOGUCHI_URL", "MADOGUCHI_TOKEN", "MADOGUCHI_DB")
BASE = "https://auth.example.test"
RETURN = "https://door.example.test/contact/"
ORIGIN = "https://door.example.test"
TOKEN = "kikai-token-for-tests-" + "x" * 30          # 置きに行く道具の札(試しの値)
ISSUER = "3f2a9c0d1e4b5a67"        # 設計書 22.7 の例の発行者の識別(架空)
OTHER_ISSUER = "0123456789abcdef"  # 架空
FMT = "digitalkey-shoukai/1"
T0 = "2026-12-01T09:00"
T1 = "2027-01-01T00:00"
PID = "20261111T101500-a1b2c3"     # 設計書 22.7 の例の権限の番号(架空)
REPO = Path(__file__).resolve().parents[2]


def sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def make_env(fake_env: dict, tmp_path: Path, **extra) -> dict:
    env = dict(fake_env)
    env.update({"MADOGUCHI_BASE_URL": BASE, "MADOGUCHI_RETURN_URLS": RETURN,
                "MADOGUCHI_DB": str(tmp_path / "madoguchi.db"), "MADOGUCHI_SHOUKAI_TOKEN_SHA256": sha(TOKEN)})
    env.update(extra)
    return env


def query(url: str) -> dict:
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


@dataclass
class Signed:
    token: str
    number: str


def start(client, provider: str, next_url: str = RETURN):
    """/login を呼び、(頁の控え, 提供者へ渡した問い) を返す。"""
    verifier = secrets.token_hex(32)
    r = client.get(f"/login/{provider}", params={"next": next_url, "bind": sha(verifier)})
    assert r.status_code == 303, r.text
    return verifier, query(r.headers["location"])


def come_back(client, provider: str, q: dict, code: str | None = None, **form):
    """提供者からの戻り。Google は GET、Apple は POST(form_post)。"""
    data = {"state": q["state"], **form}
    if code is not None:
        data["code"] = code
    if provider == "apple":
        return client.post("/callback/apple", data=data)
    return client.get("/callback/google", params=data)


def sign_in(client, provider: str, sub: str, email: str = "", **extra) -> Signed:
    """偽の提供者でサインインし、札と窓口の番号を返す。"""
    from digitalkey.madoguchi.fake_id import code
    verifier, q = start(client, provider)
    r = come_back(client, provider, q, code(q["nonce"], sub, email, **extra))
    assert r.status_code == 303, r.text
    loc = r.headers["location"]
    assert loc.startswith(RETURN + "?code="), loc
    t = client.post("/api/session", json={"code": query(loc)["code"], "verifier": verifier})
    assert t.status_code == 200, t.text
    token = t.json()["token"]
    me = client.get("/api/me", headers=auth(token))
    assert me.status_code == 200, me.text
    return Signed(token, me.json()["number"])


def auth(token: str) -> dict:
    return {"Authorization": "Bearer " + token}


def write_env(path: Path, values: dict[str, str], mode: int = 0o600) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    os.chmod(path, mode)
    return path


@dataclass
class Result:
    code: int
    out: str
    err: str

    @property
    def lines(self) -> list[str]:
        return self.out.splitlines()

    @property
    def err_lines(self) -> list[str]:
        return self.err.splitlines()


def sheet(at: str, state: str = "効いている", pid: str = PID) -> dict:
    """設計書 22.7 の形の sheet(手で書いた物)。"""
    return {"形式": FMT, "時刻": at,
            "権限": [{"番号": pid, "対象の種類": "扉", "対象": "玄関", "開始": T0, "終了": T1, "状態": "発行済み"}],
            "鍵": [{"権限": pid, "経路": "門番を通す錠", "扉": ["玄関"], "機器": "", "識別": "c07b…",
                   "状態": state, "効くまで": ""}]}


def item(owner: str, at: str = "2026-12-10T12:00", state: str = "効いている", issuer: str = ISSUER) -> dict:
    """コピーの一人分(設計書 22.7 の形)。"""
    return {"owner": owner, "issuer": issuer, "made_at": at, "sheet": sheet(at, state)}


def write_items(path: Path, items) -> Path:
    path.write_text(json.dumps(items, ensure_ascii=False) + "\n", encoding="utf-8")
    return path

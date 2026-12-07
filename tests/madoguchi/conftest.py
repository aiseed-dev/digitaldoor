"""窓口(お問い合わせと照会)の試しの下ごしらえ。窓口仕様書 11 章だけを読んで書いた。

本物の窓口のサーバー(digitalkey.madoguchi.server)を手元で動かし、偽の Google と Apple
(digitalkey.madoguchi.fake_id)につないで確かめる。外部のネットワークは使わない(127.0.0.1 と ::1 のほかへの接続は例外)。
名前とメールアドレスは架空の物。共に使う値と関数は madoguchi_common.py。
"""
from __future__ import annotations

import socket

import pytest

from madoguchi_common import ENV_NAMES, make_env


@pytest.fixture(autouse=True)
def _loopback_only(monkeypatch):
    """外部のネットワークへ出さない。127.0.0.1、::1、localhost のほかへの接続は例外にする。"""
    real = socket.socket.connect

    def connect(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise OSError(f"試しは外部のネットワークを使わない: {host}")
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)


@pytest.fixture(scope="module")
def fake(tmp_path_factory):
    """偽の Google と Apple を 127.0.0.1 の空いたポートに立てる。(サーバー, 設定)。"""
    from digitalkey.madoguchi import fake_id
    f, env = fake_id.start(str(tmp_path_factory.mktemp("fake")))
    yield f, env
    f.shutdown()


@pytest.fixture
def home(tmp_path, monkeypatch):
    """HOME を試しの置き場にし、MADOGUCHI_* の環境変数を消す(手元の本物の env のファイルを読まない)。"""
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    for n in ENV_NAMES:
        monkeypatch.delenv(n, raising=False)
    return h


@pytest.fixture
def env(fake, tmp_path, home):
    """窓口のサーバーの設定(偽の提供者、試しの DB、置きに行く道具の札のハッシュ)。"""
    return make_env(fake[1], tmp_path)


@pytest.fixture
def app(env):
    from digitalkey.madoguchi.server import create_app
    a = create_app(env)
    yield a
    a.state.db.close()


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient
    return TestClient(app, follow_redirects=False)

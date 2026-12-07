# SPDX-License-Identifier: AGPL-3.0-or-later
"""照会用のコピーのファイルの形の確かめ(窓口仕様書 8.3)と、中身の比べ方(8.6)。

標準ライブラリだけで書いています。置きに行く道具(push.py)と窓口のサーバー(server.py)が同じ確かめを使います。
"""
from __future__ import annotations

import re

SHEET_FORMAT = "digitalkey-shoukai/1"
ITEM_KEYS = {"owner", "issuer", "made_at", "sheet"}
OWNER_RE = re.compile(r"[A-Za-z0-9]{1,40}")
ISSUER_RE = re.compile(r"[0-9a-f]{16}")
MADE_AT_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}")


class Empty(ValueError):
    """列が空。"""


def check(data) -> list[dict]:
    """コピーの列の形を確かめる。外れたら ValueError(理由の短い文)、空の列は Empty。"""
    if not isinstance(data, list):
        raise ValueError("一番外が列ではありません")
    if not data:
        raise Empty("コピーが空です")
    seen: set[str] = set()
    issuer = None
    for n, x in enumerate(data, 1):
        if not isinstance(x, dict):
            raise ValueError(f"{n} 人目が辞書ではありません")
        if set(x) != ITEM_KEYS:
            raise ValueError(f"{n} 人目の鍵が owner、issuer、made_at、sheet の四つではありません")
        owner = x["owner"]
        if not (isinstance(owner, str) and OWNER_RE.fullmatch(owner)):
            raise ValueError(f"{n} 人目の owner は英数字だけで 1〜40 文字にしてください")
        if owner in seen:
            raise ValueError(f"owner {owner} が二度出ています")
        seen.add(owner)
        if not (isinstance(x["issuer"], str) and ISSUER_RE.fullmatch(x["issuer"])):
            raise ValueError(f"{n} 人目の issuer は 16 桁の小文字の 16 進にしてください")
        if issuer is None:
            issuer = x["issuer"]
        elif x["issuer"] != issuer:
            raise ValueError("issuer が人によって違います")
        if not (isinstance(x["made_at"], str) and MADE_AT_RE.fullmatch(x["made_at"])):
            raise ValueError(f"{n} 人目の made_at の形が違います(YYYY-MM-DDTHH:MM)")
        sheet = x["sheet"]
        if not isinstance(sheet, dict) or sheet.get("形式") != SHEET_FORMAT:
            raise ValueError(f"{n} 人目の sheet の 形式 が {SHEET_FORMAT} ではありません")
    return data


def content(sheet) -> object:
    """比べる中身。sheet から 時刻 を除いた物(8.6)。"""
    return {k: v for k, v in sheet.items() if k != "時刻"} if isinstance(sheet, dict) else sheet

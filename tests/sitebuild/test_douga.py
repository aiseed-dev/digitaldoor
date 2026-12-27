"""動画(html/video/、tools/douga/)が、台本と記事とホームで揃っているかの試験。"""
import json
import re
import sys
from html import escape
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HTML = ROOT / "html"
sys.path.insert(0, str(ROOT / "tools"))

from build.zu import figure  # noqa: E402

BOOK = json.loads((ROOT / "tools" / "douga" / "daihon.json").read_text(encoding="utf-8"))
MOVIES = BOOK["動画"]
IDS = [m["id"] for m in MOVIES]


@pytest.mark.parametrize("m", MOVIES, ids=IDS)
def test_files_exist_and_are_light(m):
    """動画と表紙がある。動画は 6 MB より軽く、読み終わる前に再生できる形(moov が前)。"""
    data = (HTML / "video" / f"{m['id']}.mp4").read_bytes()
    assert data[4:8] == b"ftyp" and len(data) < 6_000_000
    assert 0 < data.index(b"moov") < data.index(b"mdat")
    assert (HTML / "video" / f"{m['id']}.jpg").read_bytes()[:2] == b"\xff\xd8"


@pytest.mark.parametrize("m", MOVIES, ids=IDS)
def test_article_block_matches_the_script(m):
    """記事に差し込む形は、台本と同じ文を持ち、声の名前を出し、押すまで読み込まない。"""
    out = figure(m["図の名前"])
    assert f'src="/video/{m["id"]}.mp4"' in out and 'preload="none"' in out and "autoplay" not in out
    assert "".join(escape(x["字幕"]) for x in m["文"]) in out
    assert BOOK["声"]["名前"] in out


def test_home_shows_every_movie():
    """ホームに全部の動画があり、声の名前を出している。"""
    home = (HTML / "index.html").read_text(encoding="utf-8")
    assert re.findall(r'src="/video/([a-z]+)\.mp4"', home) == IDS
    assert home.count("<video ") == home.count('preload="none"') == len(IDS)
    assert BOOK["声"]["名前"] in home


def test_captions_fit_one_line():
    """字幕は一行に収まる長さ(45 px の字で 26 字まで)。"""
    assert all(len(x["字幕"]) <= 26 for m in MOVIES for x in m["文"])


def test_license_separates_the_voice():
    """声は、文章のライセンス(CC BY 4.0)と分けて書いてある。"""
    for p in (HTML / "license" / "index.html", ROOT / "LICENSE"):
        text = p.read_text(encoding="utf-8")
        assert BOOK["声"]["名前"] in text and "https://zunko.jp/con_ongen_kiyaku.html" in text

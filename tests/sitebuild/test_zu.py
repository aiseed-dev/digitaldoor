"""記事の図(articles/zu/、tools/build/zu.py)。"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from build.zu import ICONS, ZU_DIR, figure, process_zu_blocks  # noqa: E402

NAMES = sorted(p.stem for p in ZU_DIR.glob("*.html"))


def _used():
    names = []
    for f in ("guide.adoc", "blog.adoc"):
        names += re.findall(r"^\[\.zu\]\n(.+)$", (ROOT / "articles" / f).read_text(encoding="utf-8"), re.M)
    names += re.findall(r"<!-- 図: (.+?) -->", (ROOT / "docs" / "確かめの始め方.md").read_text(encoding="utf-8"))
    names += re.findall(r'"figure": "(.+?)"', (ROOT / "site.json").read_text(encoding="utf-8"))
    return names


@pytest.mark.parametrize("name", NAMES)
def test_figure_is_well_formed(name):
    """図は、説明を一つ持ち、開いた札を全部閉じ、外の物を読まない。"""
    out = figure(name)
    assert out.count("<figcaption>") == out.count("</figcaption>") == 1
    assert "{{" not in out and "http" not in out and "<script" not in out
    for tag in ("div", "ol", "ul", "li", "p", "b", "small", "h4", "svg", "span", "i"):
        assert len(re.findall(rf"<{tag}[ >]", out)) == out.count(f"</{tag}>"), tag


def test_every_figure_is_used_and_exists():
    """置いてある図は、どこかの頁で使われている。頁が使う図は、全部ある。"""
    assert set(_used()) == set(NAMES)


def test_links_in_figures_exist():
    """図の中のリンクの先の頁がある。"""
    for name in NAMES:
        for href in re.findall(r'href="(/[^"]*)"', figure(name)):
            assert (ROOT / "html" / href.strip("/") / "index.html").is_file(), (name, href)


def test_figure_styles_stay_inside_figures():
    """図の様式は、どれも .zu の中だけに効く(札の .n などの短い名前が、ほかの頁の部品と重ならない)。"""
    css = (ROOT / "html" / "css" / "style.css").read_text(encoding="utf-8")
    part = re.sub(r"/\*.*?\*/", "", css[css.index("/* 図(articles/zu/"):css.index("/* ニュース */")], flags=re.S)
    selectors = [s.strip() for s in re.findall(r"([^{};]+)\{", part)]
    assert len(selectors) > 50
    for sel in selectors:
        if not sel.startswith("@"):
            outside = re.sub(r"\([^()]*\)", "", re.sub(r"\([^()]*\([^()]*\)[^()]*\)", "", sel))
            assert all(".zu" in one for one in outside.split(",")), sel


def test_block_is_replaced_and_missing_figure_stops_the_build():
    """[.zu] の段は図に替わる。無い図、知らない絵の名前は、ビルドを止める。"""
    html = process_zu_blocks(f'<p>前</p>\n<div class="zu">\n<p>{NAMES[0]}</p>\n</div>\n<p>後</p>')
    assert '<figure class="zu"' in html and html.startswith("<p>前</p>") and html.endswith("<p>後</p>")
    with pytest.raises(ValueError):
        figure("無い図")
    assert all(re.fullmatch(r"[a-z-]+", k) for k in ICONS)


def test_forecast_figure_matches_the_tables():
    """普及予測の図の割合は、記事の二つの表の数字と同じ。"""
    text = (ROOT / "articles" / "blog.adoc").read_text(encoding="utf-8")
    rows = [tuple(map(int, r)) for r in re.findall(r"^\| (20\d\d) 年(?:\(今\))? \| (\d+) \| (\d+) \| (\d+)$", text, re.M)]
    fig = figure("新築の戸建ての鍵の割合")
    drawn = [(int(y), int(a), int(b), int(w)) for y, w, b, a in
             re.findall(r'aria-label="(\d+)年 ウォレット (\d+)%、独自 (\d+)%、物理 (\d+)%"', fig)]
    assert len(rows) == 10 and rows == drawn

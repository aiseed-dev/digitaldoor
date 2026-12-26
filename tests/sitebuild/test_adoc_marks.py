"""出来た頁に、AsciiDoc の印が文字のまま残っていないこと。"""
from __future__ import annotations

import re
from pathlib import Path

HTML = Path(__file__).resolve().parents[2] / "html"
MARK = re.compile(r"^<p>(?:\[[a-z]+[,=\]]|\.{4}|-{4}|\|===)", re.M)


def test_no_raw_marks_on_built_pages():
    """[source,bash] や [cols=...] が、段落の文字として頁に出ていない。コードは ``` で囲む(---- は字下げが消える)。"""
    pages = [p for d in ("guide", "blog", "news") for p in (HTML / d).rglob("index.html")]
    assert pages
    assert [str(p.relative_to(HTML)) for p in pages if MARK.search(p.read_text(encoding="utf-8"))] == []
    assert MARK.search("<p>[source,bash]</p>") and MARK.search("<p>[cols=&quot;2,4&quot;]</p>")

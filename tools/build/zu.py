"""記事の図。articles/zu/<図の名前>.html を、記事の中に差し込む。

記事(articles/*.adoc)では、図を置く所に次の二行を書く。

    [.zu]
    <図の名前>

図のファイルは HTML の断片で、最後に <figcaption> を一つ持つ。文字を画像にせず HTML のまま置くので、
狭い画面では並べ替わり、暗い表示では色が替わる。使える部品(.flow、.n、.ya、.vs など)は html/css/style.css の
「図」の所にある。{{phone}} のように書くと、下の ICONS の絵が入る。
"""
from __future__ import annotations

import re
from html import escape, unescape
from pathlib import Path

ZU_DIR = Path(__file__).resolve().parents[2] / "articles" / "zu"

# 24 x 24 の線の絵。色は文字の色(currentColor)に合わせる
ICONS = {
    "phone": '<rect x="7" y="2.5" width="10" height="19" rx="2"/><path d="M10.5 18.5h3"/>',
    "door": '<path d="M5 21.5V2.5h14v19M2.5 21.5h19"/><path d="M8 21.5v-16h8v16"/><path d="M10.2 12v3"/>',
    "door-open": '<path d="M5 21.5V2.5h14v19M2.5 21.5h19"/><path d="M8 21.5v-16l6 2.5v16z"/><path d="M11.8 13v3"/>',
    "lock": '<rect x="4.5" y="10.5" width="15" height="11" rx="2"/><path d="M8 10.5V7a4 4 0 0 1 8 0v3.5M12 14.5v3"/>',
    "reader": '<rect x="8" y="2.5" width="8" height="19" rx="2"/><circle cx="12" cy="8.5" r="2.2"/><path d="M10.5 17h3"/>',
    "ctrl": '<rect x="6" y="6" width="12" height="12" rx="1.5"/><path d="M9 6V2.5M15 6V2.5M9 21.5V18M15 21.5V18M6 9H2.5M6 15H2.5M21.5 9H18M21.5 15H18"/><path d="m9.5 12 2 2 3-3.5"/>',
    "cloud": '<path d="M7 19a4.5 4.5 0 0 1-.6-9A6 6 0 0 1 18 9.5a4.8 4.8 0 0 1-.8 9.5z"/>',
    "server": '<rect x="4" y="3" width="16" height="7.5" rx="1.5"/><rect x="4" y="13.5" width="16" height="7.5" rx="1.5"/><path d="M7.5 6.7h.1M7.5 17.2h.1M12 6.7h5M12 17.2h5"/>',
    "person": '<circle cx="12" cy="7.5" r="4"/><path d="M4 21.5c0-4.5 3.5-7.5 8-7.5s8 3 8 7.5"/>',
    "people": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20.5c0-4 2.8-6.5 6.5-6.5s6.5 2.5 6.5 6.5M15.5 4.8a3.5 3.5 0 0 1 0 6.4M18 14.7c2.2.9 3.5 3 3.5 5.8"/>',
    "key": '<circle cx="7.5" cy="12" r="4.5"/><path d="M12 12h9.5M18 12v3.5M21.5 12v2.5"/>',
    "house": '<path d="M3 11.5 12 3.5l9 8M5.5 9.5v11h13v-11"/><path d="M10 20.5v-6h4v6"/>',
    "building": '<path d="M5 21.5v-19h14v19M2.5 21.5h19M10 21.5v-4h4v4"/><path d="M9 6.5h1M14 6.5h1M9 10h1M14 10h1M9 13.5h1M14 13.5h1"/>',
    "card": '<rect x="2.5" y="5.5" width="19" height="13" rx="2"/><path d="M2.5 9.5h19M6 14.5h4"/>',
    "keypad": '<rect x="5" y="2.5" width="14" height="19" rx="2"/><path d="M9 7.5h.1M12 7.5h.1M15 7.5h.1M9 12h.1M12 12h.1M15 12h.1M9 16.5h.1M12 16.5h.1M15 16.5h.1" stroke-width="2.6"/>',
    "qr": '<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2.5v2.5H14zM18.5 18.5H20V20h-1.5zM18.5 14H20M14 20h1.5"/>',
    "doc": '<path d="M6 2.5h8.5l4 4v15H6z"/><path d="M14 2.5v4.5h4.5M9 12h6.5M9 15.5h6.5"/>',
    "list": '<path d="M8.5 6h12M8.5 12h12M8.5 18h12M4 6h.1M4 12h.1M4 18h.1"/>',
    "router": '<rect x="3" y="13" width="18" height="7" rx="1.5"/><path d="M7 16.5h.1M10.5 16.5h.1M17 13V8M13.5 6.5a5 5 0 0 1 7 0M15.3 8.7a2.4 2.4 0 0 1 3.4 0"/>',
    "hub": '<path d="M5 20.5V9a7 7 0 0 1 14 0v11.5z"/><path d="M9.5 16.5h5M10 9.5a2.9 2.9 0 0 1 4 0"/>',
    "factory": '<path d="M3 21V10.5l6 3.5v-3.5l6 3.5V4h5v17z"/><path d="M7 17.5h1M11.5 17.5h1M16 17.5h1"/>',
    "truck": '<path d="M2.5 6h11v10.5h-11zM13.5 9.5h4.5l3.5 3.5v3.5h-8"/><circle cx="7" cy="18" r="2"/><circle cx="17.5" cy="18" r="2"/>',
    "tool": '<path d="M14.5 7.5a4.5 4.5 0 0 1 6-4l-2.8 2.8.6 2 2 .5L23 6a4.5 4.5 0 0 1-6 5.5L7.5 21a2.3 2.3 0 0 1-3.3-3.3L13.7 8.5z" transform="translate(-1.5)"/>',
    "car": '<path d="M3 16.5v-4.5l2.5-5.5h13L21 12v4.5zM3 12h18"/><circle cx="7.5" cy="17.5" r="2"/><circle cx="16.5" cy="17.5" r="2"/>',
    "laptop": '<rect x="4.5" y="4" width="15" height="11" rx="1.5"/><path d="M2 19.5h20"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5.5 5.5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 6.5V12l3.5 2.5"/>',
    "warn": '<path d="M12 3 22 20.5H2z"/><path d="M12 9.5v5M12 17.5h.1"/>',
    "mail": '<rect x="2.5" y="5" width="19" height="14" rx="1.5"/><path d="m3 6.5 9 7 9-7"/>',
}

# 扉と五つの層の絵。番号は、横に置く並びの番号と同じ
DOOR = '''<svg class="tobira" viewBox="0 0 400 420" role="img" aria-label="玄関の扉。1 ドアホンとリーダーは扉の横の袖パネル、2 電子錠は扉の中、3 扉のコントローラは扉の上の室内側、4 鍵の発行と 5 業務システムは扉の外にある">
<path d="M0 384h400v36H0z" fill="var(--rule)"/>
<path d="M97 384V100h178v284z" fill="#7d878f"/><path d="M101 104h24v280h-24z" fill="var(--blue)"/>
<path d="M130 106h140v278H130z" fill="var(--blue)"/>
<rect x="142" y="214" width="8" height="74" rx="4" fill="#e9edf0"/>
<g fill="none" stroke-width="3" stroke-dasharray=".1 7" stroke-linecap="round"><path d="M113 97V85h62M225 85h48v12" stroke="var(--accent)"/><path d="M113 108v114M273 104v209h-75" stroke="#dcecfb"/></g>
<rect x="104" y="172" width="18" height="26" rx="2" fill="#fff" stroke="#13202e" stroke-width="1.5"/><circle cx="113" cy="180" r="3" fill="#13202e"/><path d="M108.5 188h9M108.5 192h9" stroke="#7d878f" stroke-width="1.5"/>
<rect x="105" y="224" width="16" height="30" rx="3" fill="#fff" stroke="#13202e" stroke-width="1.5"/><circle cx="113" cy="239" r="4" fill="none" stroke="#17579c" stroke-width="2"/>
<path d="M132 300h26v26h-26zM119 308h13v10h-13z" fill="#cfd6dc" stroke="#13202e" stroke-width="1.5"/>
<rect x="178" y="72" width="44" height="22" rx="2" fill="#fff" stroke="#13202e" stroke-width="1.5"/><circle cx="213" cy="83" r="3" fill="#2fae74"/>
<g fill="none" stroke="var(--accent)" stroke-width="2" stroke-dasharray="6 5"><path d="M46 78v122M226 78C270 40 300 46 326 58"/></g>
<g transform="translate(-18 0) rotate(14 62 240)"><rect x="44" y="206" width="34" height="62" rx="5" fill="var(--ink)"/><rect x="48" y="212" width="26" height="50" rx="1" fill="#8fc0f3"/></g>
<path d="M72 226q8 12 0 24M81 220q12 18 0 36" fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-linecap="round"/>
<g fill="none" stroke="var(--accent)" stroke-width="3" stroke-linecap="round"><circle cx="34" cy="52" r="11"/><path d="M45 52h27M64 52v9M72 52v7"/><path d="M332 34h34l12 12v40h-46zM342 54h24M342 66h24" stroke-linejoin="round"/></g>
<g class="ban"><circle cx="80" cy="286" r="14"/><circle cx="184" cy="313" r="14"/><circle cx="200" cy="52" r="14"/><circle cx="82" cy="30" r="14"/><circle cx="355" cy="106" r="14"/>
<text x="80" y="291">1</text><text x="184" y="318">2</text><text x="200" y="57">3</text><text x="82" y="35">4</text><text x="355" y="111">5</text></g>
<path d="M90 276l14-20" stroke="var(--ink)" stroke-width="1.5"/><path d="M158 313h12" stroke="#fff" stroke-width="1.5"/>
</svg>'''


def _picture(m: re.Match) -> str:
    name = m.group(1)
    if name == "tobira":
        return DOOR
    if name not in ICONS:
        raise ValueError(f"図の絵 {{{{{name}}}}} がありません。使える名前: {', '.join(sorted(ICONS))}")
    return f'<svg class="e" viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>'


def figure(name: str) -> str:
    """図の名前から <figure> を作る。ファイルが無い時と、説明が無い時は止める。"""
    path = ZU_DIR / f"{name}.html"
    if not path.is_file():
        raise ValueError(f"図がありません: {path}")
    body, sep, caption = path.read_text(encoding="utf-8").partition("<figcaption>")
    if not sep:
        raise ValueError(f"図に <figcaption> がありません: {path}")
    body = re.sub(r"\{\{([a-z-]+)\}\}", _picture, body)
    return (f'<figure class="zu" aria-label="図 {escape(name)}">\n<div class="zu-in">\n{body.strip()}\n</div>\n'
            f'<figcaption>{caption.strip()}\n</figure>')


def process_zu_blocks(html_text: str) -> str:
    """記事の [.zu] の段(<div class="zu"><p>名前</p></div>)を、図に置き換える。"""
    return re.sub(r'<div class="zu">\s*<p>(.*?)</p>\s*</div>',
                  lambda m: figure(unescape(m.group(1)).strip()), html_text)

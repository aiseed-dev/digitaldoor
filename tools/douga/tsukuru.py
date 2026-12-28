#!/usr/bin/env python3
"""サイトの立体図から、声の付いた動画を作る。

    python3 tools/douga/tsukuru.py koe <作業の場所> [id …]     声と、文の時刻を作る(VOICEVOX を先に起動しておく)
    python3 tools/douga/tsukuru.py toru <作業の場所> [id …]    一コマずつ撮る(Google Chrome と Node.js 22 以上)
    python3 tools/douga/tsukuru.py matomeru <作業の場所> [id …] 絵と声を合わせ、html/video/ と articles/zu/ に置く(ffmpeg)

- 台本は daihon.json。字幕と声は同じ文で、声の読みを変える時だけ「読み」を書く。「間」は文の後に待つ秒数、
  「表紙」は再生する前に見せる絵の秒数、「説明」は動画の下に出す文。
  「記事」は差し込む解説の名前、「ホーム」はトップにも出すか。
- 扉の形と動きは html/js/door3d.js の物をそのまま使う。台本に合わせた動きは ugoki.js、字の大きさは satsuei.css。
- 声はこの PC の中の VOICEVOX で作る。文は外へ送らない。声の名前(VOICEVOX:四国めたん)は、終わりの画面と、動画の下に出す。
- 出来る物: html/video/<id>.mp4(1280×720)、html/video/<id>.jpg(表紙)、articles/zu/<図の名前>.html(記事に差し込む形)。
- ffmpeg が PATH に無い時は、環境変数 FFMPEG に場所を書く。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BOOK = json.loads((HERE / "daihon.json").read_text(encoding="utf-8"))
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")


def video_html(m: dict, seconds: int) -> str:
    """記事に差し込む形。押すまで動画は読み込まない。動画の文は、開くと読める。"""
    lines = "".join(escape(x["字幕"]) for x in m["文"])
    return (f'<video controls playsinline preload="none" width="1280" height="720" poster="/video/{m["id"]}.jpg" '
            f'src="/video/{m["id"]}.mp4" aria-label="動画 {escape(m["題"])}"></video>\n'
            f'<details><summary>動画の文を読む</summary><p>{lines}</p></details>\n'
            f'<figcaption><b>動画「{escape(m["題"])}」</b>({seconds} 秒、声が出ます)。{escape(m["説明"])}'
            f'声は {escape(BOOK["声"]["名前"])}。</figcaption>\n')


def toru(work: Path, movies: list[dict]) -> None:
    each = max(1, 14 // len(movies))   # Chrome を並べる数
    ps = [subprocess.Popen(["node", str(HERE / "toru.mjs"), "frames", m["id"], str(work), str(each)]) for m in movies]
    if any([p.wait() for p in ps]):
        sys.exit("撮れなかった動画があります")


def matomeru(work: Path, movies: list[dict]) -> None:
    out = ROOT / "html" / "video"
    out.mkdir(exist_ok=True)
    for m in movies:
        total = json.loads((work / f"{m['id']}.json").read_text(encoding="utf-8"))["total"]
        frames, want = len(list((work / m["id"]).glob("f*.jpg"))), int(total * 30 + 0.5)  # toru.mjs の Math.round と同じ数え方
        if frames != want:
            sys.exit(f"{m['id']}: コマが {frames} 枚です。{want} 枚要ります")
        run = lambda *a: subprocess.run([FFMPEG, "-y", "-loglevel", "error", *a], check=True)  # noqa: E731
        run("-framerate", "30", "-i", str(work / m["id"] / "f%05d.jpg"), "-i", str(work / f"{m['id']}.wav"),
            "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-af", "loudnorm=I=-18:TP=-2:LRA=11,aresample=48000",
            "-c:v", "libx264", "-preset", "slow", "-crf", "22", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:a", "aac", "-b:a", "96k", "-map_metadata", "-1", "-movflags", "+faststart", str(out / f"{m['id']}.mp4"))
        run("-i", str(work / m["id"] / f"f{round(m['表紙'] * 30):05d}.jpg"), "-q:v", "4", str(out / f"{m['id']}.jpg"))
        (ROOT / "articles" / "zu" / f"{m['図の名前']}.html").write_text(video_html(m, round(total)), encoding="utf-8")
        print(m["id"], round(total), "秒", (out / f"{m['id']}.mp4").stat().st_size // 1024, "KB")


def main() -> None:
    if len(sys.argv) < 3 or sys.argv[1] not in ("koe", "toru", "matomeru"):
        sys.exit(__doc__)
    what, work, ids = sys.argv[1], Path(sys.argv[2]).resolve(), sys.argv[3:]
    movies = [m for m in BOOK["動画"] if not ids or m["id"] in ids]
    if what == "koe":
        subprocess.run([sys.executable, str(HERE / "koe.py"), str(work), *ids], check=True)
    else:
        {"toru": toru, "matomeru": matomeru}[what](work, movies)


if __name__ == "__main__":
    main()

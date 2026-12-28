#!/usr/bin/env python3
"""台本(daihon.json)の文を声にし、動画の時刻を決める。

    python3 tools/douga/koe.py <作業の場所> [id …]

この PC の中で動く VOICEVOX のエンジン(既定は http://127.0.0.1:50021)に、文を一つずつ渡す。文は外へ送らない。
声の長さで文の時刻が決まる。「間」は、文の後に足す秒数。
作る物: <作業の場所>/<id>.wav と <id>.json(文ごとの初めと終わり、動画の長さ)。
"""
import io
import json
import os
import sys
import urllib.parse
import urllib.request
import wave
from pathlib import Path

ENGINE = os.environ.get("VOICEVOX", "http://127.0.0.1:50021")
SR, LEAD, GAP, END = 48000, .5, .45, 3.5   # 初めの間、文の間、終わりの画面(秒)


def post(name, query, data=None):
    req = urllib.request.Request(f"{ENGINE}/{name}?" + urllib.parse.urlencode(query),
                                 data=json.dumps(data).encode() if data is not None else b"",
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=120).read()


def main(work: Path, ids: list[str]) -> None:
    book = json.loads((Path(__file__).parent / "daihon.json").read_text(encoding="utf-8"))
    voice = book["声"]
    work.mkdir(parents=True, exist_ok=True)
    for m in [m for m in book["動画"] if not ids or m["id"] in ids]:
        t, cues, pcm = LEAD, [], bytearray()
        for line in m["文"]:
            q = json.loads(post("audio_query", {"text": line.get("読み", line["字幕"]), "speaker": voice["speaker"]}))
            q.update(outputSamplingRate=SR, outputStereo=False, prePhonemeLength=.05, postPhonemeLength=.05)
            with wave.open(io.BytesIO(post("synthesis", {"speaker": voice["speaker"]}, q))) as w:
                x = w.readframes(w.getnframes())
            pcm += b"\0" * (int(t * SR) * 2 - len(pcm)) + x
            end = t + len(x) / 2 / SR + line.get("間", 0)
            cues.append({"start": round(t, 3), "end": round(end + GAP, 3), "text": line["字幕"]})
            print(m["id"], round(t, 1), q["kana"])
            t = end + GAP
        total = round(t + END, 2)
        pcm += b"\0" * (int(total * SR) * 2 - len(pcm))
        with wave.open(str(work / f"{m['id']}.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(bytes(pcm))
        (work / f"{m['id']}.json").write_text(json.dumps(
            {"id": m["id"], "title": m["題"], "voice": voice["名前"], "cues": cues, "end": round(t, 3), "total": total},
            ensure_ascii=False, indent=1), encoding="utf-8")
        print(m["id"], "長さ", total)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])

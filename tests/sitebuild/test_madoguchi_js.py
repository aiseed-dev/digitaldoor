"""html/js/madoguchi.js の、DOM に頼らない関数を node で動かす試験。

番号なし(サイトの決まりの確かめ)。スクリプトは node から require すると、
頁を触らずに純粋な関数だけを module.exports に出す。サインインの後の動き
(送る、一覧、消す、コピーの表)のうち、表示の文字を作る所と、戻りの URL を読む所を
ここで確かめる。窓口のサーバーと DOM を通した動きは、docs/窓口仕様書.md 11.5 で手で確かめる。
node が無い環境では skip する。
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "html" / "js" / "madoguchi.js"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node がありません")


def run(expr: str):
    """M(madoguchi.js の module.exports)を使う式を node で評価し、JSON で受ける。地方時は Asia/Tokyo。"""
    code = (f"const M = require({json.dumps(str(JS))});\n"
            f"process.stdout.write(JSON.stringify((() => {{ return {expr}; }})()));\n")
    env = dict(os.environ, TZ="Asia/Tokyo")
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, env=env, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_script_parses():
    """node --check が通る。"""
    out = subprocess.run([NODE, "--check", str(JS)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr


def test_return_url_from_page_location():
    """戻り先は今の origin と path から作り、末尾の index.html を除く(4.2)。"""
    assert run('M.returnURLFrom("https://door.aiseed.dev", "/contact/")') == "https://door.aiseed.dev/contact/"
    assert run('M.returnURLFrom("https://door.aiseed.dev", "/contact/index.html")') == \
        "https://door.aiseed.dev/contact/"
    assert run('M.returnURLFrom("http://127.0.0.1:8790", "/contact/")') == "http://127.0.0.1:8790/contact/"
    assert run('M.baseFrom("https://auth.example.test/")') == "https://auth.example.test"


def test_login_url_and_hex():
    """/login/ の URL は next と bind を符号にして付ける。toHex は小文字の 16 進。"""
    assert run("M.toHex([0, 15, 16, 255])") == "000f10ff"
    url = run('M.loginURL("https://auth.example.test", "google", "https://door.aiseed.dev/contact/", "ab12")')
    assert url == ("https://auth.example.test/login/google?next=https%3A%2F%2Fdoor.aiseed.dev%2Fcontact%2F"
                   "&bind=ab12")


def test_read_return_none():
    """code と error のどちらも無ければ戻りではない。"""
    r = run('M.readReturn("https://door.aiseed.dev/contact/")')
    assert r["isReturn"] is False
    assert r["cleanURL"] == "https://door.aiseed.dev/contact/"


def test_read_return_strips_code_and_error():
    """戻りの code を読み、URL から code と error を消す。"""
    r = run('M.readReturn("https://door.aiseed.dev/contact/?code=C%2F1")')
    assert r["isReturn"] is True and r["code"] == "C/1" and r["error"] is None
    assert r["cleanURL"] == "https://door.aiseed.dev/contact/"
    r = run('M.readReturn("http://127.0.0.1:8790/contact/?error=cancel#x")')
    assert r["isReturn"] is True and r["error"] == "cancel" and r["code"] is None
    assert r["cleanURL"] == "http://127.0.0.1:8790/contact/#x"


def check(ret: dict, verifier):
    return run(f"M.checkReturn({json.dumps(ret)}, {json.dumps(verifier)})")


def test_check_return_errors_first():
    """error=cancel は「取り消されたか」、ほかの error は「サインインできませんでした」。控えより先に見る(4.7 の 4)。"""
    r = check({"code": None, "error": "cancel"}, None)
    assert r["ok"] is False and r["message"].startswith("サインインが取り消されたか")
    r = check({"code": None, "error": "signin"}, "V1")
    assert r == {"ok": False, "message": "サインインできませんでした。もう一度ボタンを押してください"}


def test_check_return_without_verifier():
    """控えが無い時は「サインインの控えがありません」。"""
    for v in (None, ""):
        r = check({"code": "C", "error": None}, v)
        assert r == {"ok": False, "message": "サインインの控えがありません。もう一度ボタンを押してください"}


def test_check_return_ok_builds_session_body():
    """合えば、/api/session に送る本文 {code, verifier} を作る。"""
    assert check({"code": "C", "error": None}, "V1") == {"ok": True, "body": {"code": "C", "verifier": "V1"}}


def test_provider_buttons():
    """providers の並びのとおり「Google でサインイン」「Apple でサインイン」。知らない名前と空は除く。"""
    assert run('M.providerButtons({"providers": ["google", "apple"]})') == [
        {"name": "google", "label": "Google でサインイン"}, {"name": "apple", "label": "Apple でサインイン"}]
    assert run('M.providerButtons({"providers": ["apple", "other"]})') == [
        {"name": "apple", "label": "Apple でサインイン"}]
    assert run('M.providerButtons({"providers": []})') == []
    assert run("M.providerButtons(null)") == []


def test_limits_and_kinds_from_config():
    """limits は設定の値、無い・読めない時は 200 と 5000。kinds は文字の列の時だけ。"""
    assert run('M.limitsFrom({"limits": {"subject": 100, "body": 3000}})') == {"subject": 100, "body": 3000}
    assert run('M.limitsFrom({"limits": {"subject": "x", "body": -1}})') == {"subject": 200, "body": 5000}
    assert run("M.limitsFrom(null)") == {"subject": 200, "body": 5000}
    assert run('M.kindsFrom({"kinds": ["質問", "相談"]})') == ["質問", "相談"]
    assert run('M.kindsFrom({"kinds": []})') is None
    assert run('M.kindsFrom({"kinds": ["質問", 3]})') is None


def test_error_messages():
    """4.9 の表の文。"""
    assert run("M.errorMessage(0)").startswith("窓口につながりません")
    assert run('M.errorMessage(422, "send")').startswith("送れませんでした")
    assert run("M.errorMessage(401)") == "サインインし直してください"
    assert run("M.errorMessage(413)") == "長すぎて送れませんでした"
    assert run("M.errorMessage(429)").startswith("続けて送りすぎました")
    assert run("M.errorMessage(500)") == "うまくいきませんでした(500)"
    assert run('M.detailLines({"detail": ["件名が空です", 3]})') == ["件名が空です"]
    assert run('M.detailLines({"detail": "x"})') == []


def test_who_text():
    """上の帯の文(5.4)。メールアドレスが空の時は提供者の名前。"""
    assert run('M.whoText({"email": "hana@example.jp", "provider": "google"})') == \
        "hana@example.jp でサインインしています"
    assert run('M.whoText({"email": "", "provider": "apple"})') == \
        "Apple でサインインしています(メールアドレスは受け取っていません)"


def test_format_created_to_local_time():
    """サーバーの UTC の日時を、地方時の YYYY-MM-DD HH:MM にする。"""
    assert run('M.formatCreated("2026-11-11T03:04:05Z")') == "2026-11-11 12:04"
    assert run('M.formatCreated("2026-12-31T15:30:00Z")') == "2027-01-01 00:30"
    assert run('M.formatCreated("")') == ""
    assert run('M.formatCreated("not a date")') == "not a date"


def test_toiawase_rows():
    """一覧の一件ごとの文字。値は文字のまま持ち、HTML として読まない(表示は textContent)。"""
    items = [{"id": "r1", "created": "2026-11-11T03:04:05Z", "kind": "質問",
              "subject": "<b>件名</b>", "body": "本文\n二行目", "reply": True, "status": "新しい"},
             {"id": "r2", "created": "2026-11-10T00:00:00Z", "kind": "相談",
              "subject": "架空の件名", "body": "", "reply": False, "status": "返事済み"}]
    rows = run(f"M.toiawaseRows({json.dumps(items, ensure_ascii=False)})")
    assert rows[0] == {"id": "r1", "created": "2026-11-11 12:04", "kind": "質問", "subject": "<b>件名</b>",
                       "status": "新しい", "reply": "返事が要る", "body": "本文\n二行目"}
    assert rows[1]["reply"] == "返事は要らない" and rows[1]["status"] == "返事済み"
    assert run("M.toiawaseRows(undefined)") == []


def test_delete_controls_two_steps():
    """消す時の確かめは頁の中の二段: 「消す」→ 注意の文と「やめる」「本当に消す」。
    「消す」のあった所(一つ目)は「やめる」で、二度押しでは消えない。"""
    assert run("M.deleteControls(false)") == {"note": "", "buttons": [{"action": "ask", "label": "消す"}]}
    assert run("M.deleteControls(true)") == {
        "note": "この問い合わせを消します。元に戻せません",
        "buttons": [{"action": "cancel", "label": "やめる"}, {"action": "do", "label": "本当に消す"}]}


def test_toiawase_body():
    """送る本文は {kind, subject, body, reply}。status は送らない。件名か本文が空(空白だけを含む)なら null。"""
    assert run('M.toiawaseBody("質問", "件名", "本文", true)') == {
        "kind": "質問", "subject": "件名", "body": "本文", "reply": True}
    assert run('M.toiawaseBody("質問", "  ", "本文", true)') is None
    assert run('M.toiawaseBody("質問", "件名", "\\n", false)') is None


SHEET = {"issuer": "3f2a9c0d1e4b5a67", "made_at": "2026-12-10T12:00",
         "sheet": {"形式": "digitalkey-shoukai/1", "時刻": "2026-12-10T12:00",
                   "権限": [{"番号": "20261111T101500-a1b2c3", "対象の種類": "扉", "対象": "玄関",
                            "開始": "2026-12-01T09:00", "終了": "", "状態": "失効"}],
                   "鍵": [{"権限": "20261111T101500-a1b2c3", "経路": "署名つき資格情報", "扉": ["玄関", "裏口"],
                          "機器": "", "識別": "9d4e…", "状態": "待ち", "効くまで": "2027-01-01T00:00"},
                         {"権限": "20261111T101500-a1b2c3", "経路": "物理キー", "扉": [], "機器": "架空の箱",
                          "識別": "K-7", "状態": "人の作業が要る", "効くまで": ""}]}}


def test_sheet_view_ok():
    """コピーの表: 終了の空は「期限なし」、扉は「、」でつなぎ、扉が無ければ機器。"""
    v = run(f"M.sheetView({json.dumps(SHEET, ensure_ascii=False)})")
    assert v["state"] == "ok"
    assert v["madeAt"] == "2026-12-10T12:00" and v["issuer"] == "3f2a9c0d1e4b5a67"
    assert v["perms"] == [["20261111T101500-a1b2c3", "扉", "玄関", "2026-12-01T09:00", "期限なし", "失効"]]
    assert v["keys"] == [
        ["署名つき資格情報", "玄関、裏口", "9d4e…", "待ち", "2027-01-01T00:00", "20261111T101500-a1b2c3"],
        ["物理キー", "架空の箱", "K-7", "人の作業が要る", "", "20261111T101500-a1b2c3"]]


def test_sheet_view_none_and_unreadable():
    """コピーが無ければ(copy が null)none。形式が違えば unreadable。"""
    assert run("M.sheetView(null)") == {"state": "none"}
    assert run("M.sheetView(undefined)") == {"state": "none"}
    other = dict(SHEET, sheet=dict(SHEET["sheet"], **{"形式": "digitalkey-shoukai/2"}))
    assert run(f"M.sheetView({json.dumps(other, ensure_ascii=False)})") == {"state": "unreadable"}
    assert run('M.sheetView({"sheet": null})') == {"state": "unreadable"}

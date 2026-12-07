# SPDX-License-Identifier: AGPL-3.0-or-later
"""照会用のコピーを窓口へ置きに行く(窓口仕様書 8 章)。

    digitalkey madoguchi push --file /media/usb/shoukai.json
    digitalkey madoguchi push --file /media/usb/shoukai.json --dry-run

コピーのファイルは `digitalkey kanri portal export --out` が出した物です。道具は、ファイルの全部を一つの要求
(PUT /api/kikai/shoukai)で窓口のサーバーに送り、サーバーが一つのトランザクションの中で、無い人のコピーを作り、
中身(sheet の 時刻 を除いた物と issuer)が違う人のコピーを直し、ファイルに無い人のコピーを消します。

  1. コピーのファイルを確かめる(窓口に触れる前)。形が違う、空の列のファイルは、何も変えずに止まる
  2. 役 shoukai の札で送る。--dry-run の時は ?dry_run=1 を付け、サーバーは比べるだけで何も変えない
  3. 標準出力に `作った <n>、直した <n>、消した <n>、同じ <n>` を出す

窓口の番号に口座が無い人は置かれず、`エラー: 置けませんでした <窓口の番号>(<理由>)` を標準エラーに出して、
終了コード 1 で終わります(ほかの人は置かれる)。窓口に、ファイルと違う発行者のコピーがあれば、何も変えずに止まります。
結んだ人を全部外して窓口のコピーを全部消す時は、空の列のファイルでは消えません(途中で切れたファイルや作り損ねた
ファイルでコピーが全部消える事を防ぐため)。運営者が deb2 で `digitalkey madoguchi shoukai clear` を使います。

入る値は env のファイル(一行に 名前=値。権限は 600 か、より狭く)と環境変数から読みます。同じ名前があれば
環境変数が勝ちます。札を受ける引数はありません(シェルの履歴に残るため)。env のファイルは
`digitalkey madoguchi token --out` が作ります。

  MADOGUCHI_URL    窓口のサーバーの基の URL(https:// で始まる物。試しの http://127.0.0.1 なども受ける)
  MADOGUCHI_TOKEN  役 shoukai の札

札は、標準出力、標準エラー、例外の文に出しません。外へ向かう HTTPS の要求だけを出し、待ち受けません。
標準ライブラリだけで書いています(閉じるコンピューターに Web の部品を入れなくて済むように)。

終了コード: 0 できた(変える物が無かった時と、--dry-run を含む)、1 止まった、または一件でも置けなかった
(env のファイルの権限、値の不足、コピーのファイルの誤り、入れない、ほかの発行者のコピー、ネットワークの失敗)、
2 引数の誤り(--file が無い、URL の形)。エラーは `エラー: ` で始まる行で出し、追跡は --debug の時だけ出します。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from . import copies

NAMES = ("MADOGUCHI_URL", "MADOGUCHI_TOKEN")
DEFAULT_ENV = "~/.config/digitaldoor/madoguchi.env"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
TIMEOUT = 30            # 一つの要求を待つ秒
PATH = "/api/kikai/shoukai"


class Stop(Exception):
    """利用者に見せる短いエラーで止まる。code は終了コード。文に秘密の値を入れない。"""

    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


# ---- 入る値 ----
def check_url(url: str) -> str:
    """https:// で始まる URL か、試しの http://127.0.0.1、http://localhost、http://[::1]。ほかは終了コード 2。"""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        parts.port
    except ValueError:
        raise Stop(f"窓口の URL の形が違います({url})", 2) from None
    ok = (parts.scheme == "https" and host) or (parts.scheme == "http" and host in LOCAL_HOSTS)
    if not ok or parts.query or parts.fragment:
        raise Stop(f"窓口の URL は https:// で始めてください({url})", 2)
    return url.rstrip("/")


def read_env_file(path: Path) -> dict[str, str]:
    """env のファイルを読む。持ち主のほかに読み書き実行のどれかがあれば、読まずに止まる。"""
    try:
        st = os.stat(path)
    except OSError:
        raise Stop(f"env のファイルが読めません({path})") from None
    if st.st_mode & 0o077:
        raise Stop(f"env のファイルの権限が広すぎます。chmod 600 にしてください({path})")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise Stop(f"env のファイルが読めません({path})") from None
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name in NAMES:
            out[name] = value
    return out


def load_values(env_arg: str | None, default: str = DEFAULT_ENV) -> dict[str, str]:
    """env のファイル(--env か既定の場所。既定の場所に無ければ読まない)を読み、環境変数を上に重ねる。"""
    if env_arg is not None:
        values = read_env_file(Path(env_arg).expanduser())
    else:
        path = Path(default).expanduser()
        values = read_env_file(path) if os.path.lexists(path) else {}
    for name in NAMES:
        if os.environ.get(name):
            values[name] = os.environ[name]
    return values


def need(values: dict[str, str], url_arg: str | None) -> tuple[str, str]:
    """URL(--url が勝つ)と札。URL の形が違えば終了コード 2、足りなければ 1。"""
    url = url_arg if url_arg is not None else values.get("MADOGUCHI_URL", "")
    if url:
        url = check_url(url)
    missing = [n for n, v in (("MADOGUCHI_URL", url), ("MADOGUCHI_TOKEN", values.get("MADOGUCHI_TOKEN"))) if not v]
    if missing:
        raise Stop(f"窓口に入る値がありません({'、'.join(missing)})")
    return url, values["MADOGUCHI_TOKEN"]


# ---- コピーのファイル(8.3) ----
def read_items(path: Path) -> list[dict]:
    """コピーのファイルを読み、8.3 の形を確かめる。外れたら Stop。空の列も Stop。"""
    try:
        raw = path.read_bytes()
    except OSError:
        raise Stop("コピーのファイルが読めません(ファイルを開けません)") from None
    try:
        data = json.loads(raw.decode("utf-8"))
    except UnicodeDecodeError:
        raise Stop("コピーのファイルが読めません(UTF-8 ではありません)") from None
    except ValueError:
        raise Stop("コピーのファイルが読めません(JSON ではありません)") from None
    try:
        return copies.check(data)
    except copies.Empty:
        raise Stop("コピーが空です。何も変えていません") from None
    except ValueError as e:
        raise Stop(f"コピーのファイルが読めません({e})") from None


# ---- 窓口への要求 ----
def put(base: str, token: str, items: list[dict], dry_run: bool) -> tuple[int, object]:
    """(HTTP の数, 応答の JSON か None)。HTTP の誤りは数で返し、ネットワークの失敗は Stop。本文と札は例外に入れない。"""
    data = json.dumps(items, ensure_ascii=False).encode("utf-8")
    headers = {"Accept": "application/json", "Content-Type": "application/json",
               "Authorization": "Bearer " + token}
    req = Request(base + PATH + ("?dry_run=1" if dry_run else ""), data=data, method="PUT", headers=headers)
    try:
        with urlopen(req, timeout=TIMEOUT) as res:
            status, payload = res.status, res.read()
    except HTTPError as e:
        status = e.code
        e.close()
        return status, None
    except (URLError, OSError) as e:
        why = getattr(e, "reason", None)
        kind = type(why if isinstance(why, BaseException) else e).__name__
        raise Stop(f"窓口につながりません({kind})") from None
    try:
        return status, json.loads(payload.decode("utf-8")) if payload else None
    except (UnicodeDecodeError, ValueError):
        return status, None


def _owners(data: dict, key: str) -> list[str]:
    v = data.get(key)
    return [str(x) for x in v] if isinstance(v, list) else []


def run(args) -> int:
    values = load_values(args.env)
    url, token = need(values, args.url)
    items = read_items(Path(args.file))
    status, data = put(url, token, items, args.dry_run)
    if status == 401:
        raise Stop("窓口に入れませんでした(HTTP 401)")
    if status == 409:
        raise Stop("ほかの発行者のコピーがあります")
    if status != 200 or not isinstance(data, dict):
        raise Stop(f"窓口が受け取りませんでした(HTTP {status})")
    created, updated, deleted = _owners(data, "created"), _owners(data, "updated"), _owners(data, "deleted")
    same = data.get("same") if isinstance(data.get("same"), int) else 0
    failed = [f for f in data.get("failed") or [] if isinstance(f, dict)]
    if args.dry_run:
        for kind, owners in (("作る", created), ("直す", updated), ("消す", deleted)):
            for o in owners:
                print(f"{kind} {o}")
        print(f"作る {len(created)}、直す {len(updated)}、消す {len(deleted)}、同じ {same}"
              "(試しなので、何も変えていません)")
    else:
        print(f"作った {len(created)}、直した {len(updated)}、消した {len(deleted)}、同じ {same}")
    for f in failed:
        sys.stderr.write(f"エラー: 置けませんでした {f.get('owner', '')}({f.get('reason', '')})\n")
    return 1 if failed else 0


def build() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="digitalkey madoguchi", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="<命令>")
    p = sub.add_parser("push", help="照会用のコピーを窓口へ置きに行く", description=__doc__,
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file", required=True, help="digitalkey kanri portal export --out が出したコピーのファイル")
    p.add_argument("--env", help=f"入る値のファイル(権限 600。省けば {DEFAULT_ENV}。無ければ環境変数だけを読む)")
    p.add_argument("--url", help="窓口のサーバーの基の URL(省けば env の MADOGUCHI_URL)")
    p.add_argument("--dry-run", action="store_true", help="作る・直す・消す物を出すだけで、窓口のコピーを変えない")
    p.add_argument("--debug", action="store_true", help="失敗の時、例外の追跡も出す(札と本文は出さない)")
    return ap


def main(argv: list[str] | None = None) -> int:
    """`digitalkey madoguchi push ...` を動かし、終了コードを返す(argv は madoguchi の後ろの語)。"""
    args = build().parse_args(argv)
    try:
        return run(args)
    except Stop as e:
        if args.debug:
            traceback.print_exc()
        sys.stderr.write(f"エラー: {e}\n")
        return e.code
    except Exception as e:   # 思っていなかった誤り。文に秘密の値が入らないよう、種類だけを出す
        if args.debug:
            traceback.print_exc()
        sys.stderr.write(f"エラー: 思っていなかった誤りで止まりました({type(e).__name__})\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())

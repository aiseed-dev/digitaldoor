# SPDX-License-Identifier: AGPL-3.0-or-later
"""置きに行く道具の札を作る(窓口仕様書 3.5)。閉じるコンピューターで使います。

    digitalkey madoguchi token --out ~/.config/digitaldoor/madoguchi.env [--url https://auth.aiseed.dev]

長い乱数の札(役 shoukai)を作り、MADOGUCHI_URL と MADOGUCHI_TOKEN を書いた env のファイルを、権限 600 で
新しく作ります(あれば作らずに止まる)。標準出力には、札の SHA-256 の 16 進だけを `ハッシュ <64 桁>` の一行で出します。
札そのものは画面にも引数にも出ません。運営者は、そのハッシュを deb2 の窓口のサーバーの設定
MADOGUCHI_SHOUKAI_TOKEN_SHA256 に書き、サーバーを起動し直します。サーバーが持つのはハッシュだけです。

ネットワークを使わず、待ち受けもしません。標準ライブラリだけで書いています。
終了コード: 0 作った、1 作れなかった(ファイルが既にある、置き場が無い)、2 引数の誤り(URL の形)。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import secrets
import sys
from pathlib import Path

from .push import Stop, check_url

DEFAULT_URL = "https://auth.aiseed.dev"


def main(argv: list[str] | None = None) -> int:
    """`digitalkey madoguchi token ...` を動かす(argv は token の後ろの語)。"""
    ap = argparse.ArgumentParser(prog="digitalkey madoguchi token", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="作る env のファイル(新しく作る。権限 600)")
    ap.add_argument("--url", default=DEFAULT_URL, help=f"窓口のサーバーの基の URL(既定 {DEFAULT_URL})")
    args = ap.parse_args(argv)
    try:
        url = check_url(args.url)
        out = Path(args.out).expanduser()
        token = secrets.token_urlsafe(32)
        text = ("# 窓口に照会用のコピーを置きに行く道具の入る値(digitalkey madoguchi token が作った物)。\n"
                "# 札は秘密です。このファイルの外に写しません。権限は 600 のままにします。\n"
                f"MADOGUCHI_URL={url}\nMADOGUCHI_TOKEN={token}\n")
        try:
            fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise Stop(f"ファイルが既にあります。札を替える時は別の名前で作ります({out})") from None
        except OSError:
            raise Stop(f"ファイルを作れません({out})") from None
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(out, 0o600)
    except Stop as e:
        sys.stderr.write(f"エラー: {e}\n")
        return e.code
    print(f"ハッシュ {hashlib.sha256(token.encode('utf-8')).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# SPDX-License-Identifier: AGPL-3.0-or-later
"""`digitalkey madoguchi <命令>` の振り分け(窓口仕様書)。

閉じるコンピューターで使う命令(push、token)は、Web の部品を import しません。
"""
from __future__ import annotations

import sys

USAGE = """使い方:
  digitalkey madoguchi push --file FILE [--env FILE] [--dry-run]   照会用のコピーを窓口へ置きに行く(閉じるコンピューター)
  digitalkey madoguchi token --out FILE [--url URL]                置きに行く道具の札を作り、ハッシュだけを出す(閉じるコンピューター)
  digitalkey madoguchi serve [--port N] [--fake]                   窓口のサーバー(deb2。--fake は手元で試す)
  digitalkey madoguchi toiawase list|show|mark|delete ...          お問い合わせを読む、扱いを変える、消す(deb2)
  digitalkey madoguchi kouza delete 窓口の番号 --yes                口座を消す(deb2)
  digitalkey madoguchi shoukai clear --yes                         照会用のコピーを全部消す(deb2)
  (deb2 の命令は --db FILE か MADOGUCHI_DB で DB を渡す。詳しくは各命令の --help)
"""


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    head = argv[0] if argv else ""
    rest = argv[1:]
    if head == "push":
        from .push import main as m
        return m(argv)
    if head == "token":
        from .fuda import main as m
        return m(rest)
    if head == "serve":
        from .server import main as m
        return m(rest)
    if head in ("toiawase", "kouza", "shoukai"):
        from .unei import main as m
        return m(argv)
    if head in ("-h", "--help"):
        sys.stdout.write(USAGE)
        return 0
    sys.stderr.write(USAGE)
    return 2


if __name__ == "__main__":
    sys.exit(main())

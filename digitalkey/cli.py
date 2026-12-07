"""命令行 `digitalkey`。`digitalkey entrance ...` は玄関(台帳と鍵)、`digitalkey door ...` は扉のコントローラ(模擬の接点)、`digitalkey door-serve` は錠のドライバで動く扉、`digitalkey panel` はパネル。"""
from __future__ import annotations

import os
import sys

USAGE = """使い方:
  digitalkey entrance <命令> ...   様式・台帳・鍵・本人確認・報告・控え(--help で一覧)
  digitalkey door <命令> ...       扉のコントローラ(別パッケージ digitaldoor-controller。serve | verify | pubkey | export | check-box)
  digitalkey door-serve (--lock sesame:<UUID> | --fake) ...   錠のドライバで動く扉。door serve と同じ引数に、錠の指定を足す(実機の Sesame や疑似の錠で、扉の HTTP のインターフェースを開く)
  digitalkey panel                 パネル(Flet)。$DIGITALKEY_DOOR_URL の door に結び、$DIGITALKEY_PANEL_PORT(既定 8798)で開く
  digitalkey <ドライバ名> ...       pip で入れた錠ドライバのコマンド(例: digitalkey-sesame を入れると `digitalkey sesame scan`)
  digitalkey site init <dir> | serve --config site.toml   事業所サーバー(扉のコントローラ+鍵の台帳+HTTP API)
  digitalkey mobile [--web]        管理者と利用者のスマートフォンアプリ(Flet)
  digitalkey aliro <命令> ...      Aliro のリーダーを Matter で設定する値を作る(実装の例。reader-config | issuer-key | matter-fields)
  digitalkey update <命令> ...     更新の配布(署名つきの包み、段階配布の表、当てる、自動で戻す、サポート期限)
  digitalkey kanri <命令> ...      鍵の管理(名簿、役、扉と群、権限の申請・承認・発行、経路の実体、一人の全経路の失効。--help で一覧)
  digitalkey madoguchi <命令> ...   窓口(お問い合わせと照会): push と token(閉じるコンピューター)、serve、toiawase、kouza、shoukai(deb2)
"""


def _panel() -> int:
    """パネルを開く。起動の前に avahi-publish-service を確かめ、無ければ直し方を標準エラーに出して止まる。
    終わるとき(Ctrl-C、SIGTERM、SIGHUP)は、Matter の広告の子プロセスも終わらせる。"""
    import atexit
    import signal

    from .panel.matter_node import avahi_daemon_warning, avahi_problem

    if (problem := avahi_problem()) is not None:
        sys.stderr.write(problem + "\n")
        return 1
    if (warning := avahi_daemon_warning()) is not None:
        sys.stderr.write("注意: " + warning + "\n")
    import flet as ft

    from .panel.main import main as panel_main, stop_shared_node

    atexit.register(stop_shared_node)
    for sig in (signal.SIGTERM, signal.SIGHUP):   # 既定の終わり方は atexit を通らない。通る終わり方にする
        signal.signal(sig, lambda signum, frame: sys.exit(128 + signum))
    ft.run(panel_main, view=ft.AppView.WEB_BROWSER, port=int(os.environ.get("DIGITALKEY_PANEL_PORT", "8798")))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "entrance":
        from .entrance.cli import main as m
        return m(argv[1:])
    if argv and argv[0] == "door":
        from digitaldoor_controller.cli import main as m
        return m(argv[1:])
    if argv and argv[0] == "door-serve":
        from .door_serve import main as m
        return m(argv[1:])
    if argv and argv[0] == "site":
        from .site.cli import main as m
        return m(argv[1:])
    if argv and argv[0] == "aliro":
        from .aliro import main as m
        return m(argv[1:])
    if argv and argv[0] == "update":
        from .update import main as m
        return m(argv[1:])
    if argv and argv[0] == "kanri":
        from .kanri.cli import main as m
        return m(argv[1:])
    if argv and argv[0] == "madoguchi":
        from .madoguchi.cli import main as m
        return m(argv[1:])
    if argv and argv[0] == "mobile":
        from .mobile.main import run
        return run(argv[1:])
    if argv:
        from importlib.metadata import entry_points
        for ep in entry_points(group="digitalkey.commands"):
            if ep.name == argv[0]:
                return int(ep.load()(argv[1:]) or 0)
    if argv and argv[0] == "panel":
        return _panel()
    sys.stderr.write(USAGE)
    return 2


if __name__ == "__main__":
    sys.exit(main())

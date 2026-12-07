# SPDX-License-Identifier: AGPL-3.0-or-later
"""窓口(お問い合わせと照会)。仕様は docs/窓口仕様書.md が正です。

- 窓口のサーバー(server.py、`digitalkey madoguchi serve`)。deb2 で、Caddy の後ろの auth.aiseed.dev として動きます。
  Google と Apple のサインインを直に受け、口座、札のハッシュ、お問い合わせ、照会用のコピーを SQLite 一つに置きます。
- 運営者の命令(unei.py、`digitalkey madoguchi toiawase|kouza|shoukai`)。deb2 で DB を直に読み書きします。
- 置きに行く道具(push.py、`digitalkey madoguchi push`)と札を作る命令(fuda.py、`digitalkey madoguchi token`)。
  閉じるコンピューターで使い、外へ向かう HTTPS の要求だけを出します(R-AC-13)。`digitalkey kanri` の命令は
  ネットワークを使いません(R-AC-19)。この二つは標準ライブラリだけで動き、Web の部品を import しません。
- 偽の Google と Apple(fake_id.py)。テストと、手元で試す時(`serve --fake`)だけに使います。
"""

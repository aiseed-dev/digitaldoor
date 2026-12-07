# SPDX-License-Identifier: AGPL-3.0-or-later
"""運営者の命令(窓口仕様書 3.7)。deb2 に SSH で入った運営者が、窓口のサーバーと同じ python で使います。

    digitalkey madoguchi toiawase list [--all]          扱いが「新しい」の物(--all で全部)を一件一行で出す
    digitalkey madoguchi toiawase show ID               一件の全部と、返事の宛先のメールアドレスを出す
    digitalkey madoguchi toiawase mark ID 扱い          扱いを 新しい、返事済み、閉じた のどれかに変える
    digitalkey madoguchi toiawase delete ID --yes       一件を消す
    digitalkey madoguchi kouza delete 窓口の番号 --yes   口座を消す(札、問い合わせ、照会のコピーも消える)
    digitalkey madoguchi shoukai clear --yes            照会用のコピーを全部消す(結びを全部外した時)

SQLite を直に読み書きし、ネットワークを使いません。DB の道は --db か環境変数 MADOGUCHI_DB で渡します。
本文とメールアドレスを出すのは `toiawase show` だけです。件名と本文の制御文字は空白に直して出します(本文の改行は残す)。
消す命令は、--yes が無ければ何を消すかを一行出し、何も消さずに終了コード 1 で終わります。

終了コード: 0 できた、1 見つからない・--yes が無い・DB が読めない、2 引数の誤り。
"""
from __future__ import annotations

import argparse
import os
import sys
import unicodedata
from datetime import datetime, timezone

from .db import STATUSES, DBError, Store, stamp

SUBJECT_MAX = 80
SHOWN = "%Y-%m-%d %H:%M"


class Stop(Exception):
    pass


def clean(text, limit: int | None = None, keep_newline: bool = False) -> str:
    """Unicode の種類が C で始まる文字(改行、タブ、制御文字、書式の文字)を空白に直す。"""
    out = []
    for ch in str(text or ""):
        if keep_newline and ch == "\n":
            out.append(ch)
        elif unicodedata.category(ch).startswith("C"):
            out.append(" ")
        else:
            out.append(ch)
    s = "".join(out)
    if limit is not None and len(s) > limit:
        s = s[:limit] + "…"
    return s


def local(created: str) -> str:
    try:
        d = datetime.strptime(created, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return "?"
    return d.astimezone().strftime(SHOWN)


def open_db(arg: str | None) -> Store:
    path = arg or os.environ.get("MADOGUCHI_DB", "")
    if not path:
        raise Stop("DB の道がありません(--db か MADOGUCHI_DB)")
    try:
        return Store(os.path.expanduser(path), create=False)
    except DBError as e:
        raise Stop(str(e)) from None


def toiawase(db: Store, args) -> int:
    if args.op == "list":
        sql = "SELECT * FROM toiawase " + ("" if args.all else "WHERE status = ? ") + "ORDER BY created, rowid"
        rows = db.all(sql, () if args.all else (STATUSES[0],))
        if not rows:
            print("ありません")
        for r in rows:
            print(f"{local(r['created'])}\t{r['id']}\t{clean(r['kind'])}\t{clean(r['status'])}\t"
                  f"{clean(r['subject'], SUBJECT_MAX)}")
        return 0
    r = db.one("SELECT toiawase.*, kouza.email AS email FROM toiawase JOIN kouza USING (number) WHERE id = ?",
               (args.id,))
    if not r:
        raise Stop(f"見つかりません({clean(args.id)})")
    if args.op == "show":
        print(f"id: {r['id']}")
        print(f"受けた日時: {local(r['created'])}")
        print(f"種類: {clean(r['kind'])}")
        print(f"扱い: {clean(r['status'])}")
        print(f"返事: {'要る' if r['reply'] else '要らない'}")
        print(f"宛先: {clean(r['email']) or '(メールアドレスを受け取っていません)'}")
        print(f"窓口の番号: {r['number']}")
        print(f"件名: {clean(r['subject'])}")
        print("本文:")
        print(clean(r["body"], keep_newline=True))
        return 0
    if args.op == "mark":
        db.run("UPDATE toiawase SET status = ?, updated = ? WHERE id = ?",
               (args.status, stamp(datetime.now(timezone.utc).timestamp()), args.id))
        print(f"{r['id']} の扱いを {args.status} にしました")
        return 0
    if not args.yes:
        raise Stop(f"消すのは {r['id']}({local(r['created'])}、{clean(r['subject'], SUBJECT_MAX)})です。"
                   "消すには --yes を付けてください")
    db.run("DELETE FROM toiawase WHERE id = ?", (args.id,))
    print(f"{r['id']} を消しました")
    return 0


def kouza(db: Store, args) -> int:
    r = db.one("SELECT * FROM kouza WHERE number = ?", (args.number,))
    if not r:
        raise Stop(f"見つかりません({clean(args.number)})")
    n = db.one("SELECT COUNT(*) FROM toiawase WHERE number = ?", (args.number,))[0]
    c = db.one("SELECT COUNT(*) FROM shoukai WHERE number = ?", (args.number,))[0]
    if not args.yes:
        raise Stop(f"消すのは口座 {r['number']}({r['provider']}、問い合わせ {n} 件、照会のコピー {c} 枚)です。"
                   "消すには --yes を付けてください")
    db.run("DELETE FROM kouza WHERE number = ?", (args.number,))
    print(f"口座 {r['number']} を消しました(問い合わせ {n} 件、照会のコピー {c} 枚)")
    return 0


def shoukai(db: Store, args) -> int:
    n = db.one("SELECT COUNT(*) FROM shoukai")[0]
    if not args.yes:
        raise Stop(f"消すのは照会用のコピー {n} 枚の全部です。消すには --yes を付けてください")
    db.run("DELETE FROM shoukai")
    print(f"消した {n}")
    return 0


def build() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="digitalkey madoguchi", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    db = argparse.ArgumentParser(add_help=False)
    db.add_argument("--db", help="SQLite のファイル(省けば MADOGUCHI_DB)")
    sub = ap.add_subparsers(dest="what", required=True, metavar="<対象>")
    t = sub.add_parser("toiawase", help="お問い合わせ").add_subparsers(dest="op", required=True, metavar="<命令>")
    p = t.add_parser("list", parents=[db], help="一覧")
    p.add_argument("--all", action="store_true", help="扱いを問わず全部")
    t.add_parser("show", parents=[db], help="一件の全部").add_argument("id")
    p = t.add_parser("mark", parents=[db], help="扱いを変える")
    p.add_argument("id")
    p.add_argument("status", choices=STATUSES)
    p = t.add_parser("delete", parents=[db], help="一件を消す")
    p.add_argument("id")
    p.add_argument("--yes", action="store_true")
    k = sub.add_parser("kouza", help="口座").add_subparsers(dest="op", required=True, metavar="<命令>")
    p = k.add_parser("delete", parents=[db], help="口座を消す")
    p.add_argument("number")
    p.add_argument("--yes", action="store_true")
    s = sub.add_parser("shoukai", help="照会用のコピー").add_subparsers(dest="op", required=True, metavar="<命令>")
    s.add_parser("clear", parents=[db], help="全部消す").add_argument("--yes", action="store_true")
    return ap


def main(argv: list[str] | None = None) -> int:
    """`digitalkey madoguchi toiawase|kouza|shoukai ...`(argv は madoguchi の後ろの語)。"""
    args = build().parse_args(argv)
    try:
        db = open_db(args.db)
        try:
            return {"toiawase": toiawase, "kouza": kouza, "shoukai": shoukai}[args.what](db, args)
        finally:
            db.close()
    except Stop as e:
        sys.stderr.write(f"エラー: {e}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())

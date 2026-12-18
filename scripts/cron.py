#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""定期処理。cron で 10〜30分おきに実行してください（CGI のレンタルサーバでも可）。

  */15 * * * * cd /path/to/hoicco && /usr/bin/python3 scripts/cron.py

やること:
  - 予約公開されたお知らせのメール通知
  - 前日の持ち物通知（17時台の実行で1日1回）
  - 送信待ちメールの送信
  - 期限切れセッション・ログイン試行記録の掃除、古いメール履歴・操作ログの削除（保存期間は config.py）
  - デモモードなら、期限を過ぎたデモデータの作り直し
"""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bottle import request  # noqa: E402

from hoicco.app import create_app  # noqa: E402
from hoicco.core import CFG  # noqa: E402
from hoicco.models import Setting, db, now  # noqa: E402


def main():
    create_app()
    # テンプレート・設定の読み込みにリクエスト環境が要るので、ダミーを用意する
    request.bind({"REQUEST_METHOD": "GET", "PATH_INFO": "/", "SCRIPT_NAME": "", "wsgi.url_scheme": "https",
                  "HTTP_HOST": "localhost", "hoicco.runtime": "cron"})
    db.connect(reuse_if_open=True)
    from hoicco import mailer, queries
    from hoicco.core import has_module, settings, my_children
    if CFG.DEMO_MODE:
        from hoicco import demo
        if demo.maybe_reset():
            print("demo data reset")
    from hoicco.routes.announcements import dispatch_scheduled
    n = dispatch_scheduled()
    print("announcements notified:", n)
    # 前日の持ち物
    t = now()
    key = "items_notified_on"
    last = Setting.get_or_none(Setting.key == key)
    if has_module("items") and 17 <= t.hour < 20 and (not last or last.value != t.date().isoformat()):
        from hoicco.models import User
        tomorrow = t.date() + datetime.timedelta(days=1)
        sent = 0
        for u in User.select().where(User.role == "guardian", User.is_active == True, User.notify_items == True):  # noqa: E712
            lines = []
            for c in my_children(u):
                its = queries.items_for(tomorrow, c)
                if its:
                    lines.append("%s：%s" % (c.name, "、".join(i["title"] for i in its)))
            if lines and u.email:
                mailer.queue(u.email, "【%s】明日の持ち物" % settings()["facility_name"],
                             "明日（%s）の持ち物です。\n\n%s" % (tomorrow.strftime("%m/%d"), "\n".join(lines)), "/items")
                sent += 1
        Setting.insert(key=key, value=t.date().isoformat()).on_conflict_replace().execute()
        print("items notified:", sent)
    print("mail sent:", mailer.flush(200))
    from hoicco import maintenance
    maintenance.cleanup()
    db.close()


if __name__ == "__main__":
    main()

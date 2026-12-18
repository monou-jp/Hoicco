# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""アプリの組み立て。wsgi.py / index.cgi / run_local.py から create_app() を呼ぶ。"""
import os

import bottle
from bottle import request, response

from . import core
from .core import CFG, UPLOAD_DIR, app, check_csrf, render
from .models import User, db, init_db

_ready = False

PROTECT_HTACCESS = """# データ置き場：Webから直接見えないようにする
<IfModule mod_authz_core.c>
  Require all denied
</IfModule>
<IfModule !mod_authz_core.c>
  Order allow,deny
  Deny from all
</IfModule>
"""


def db_path():
    return os.path.join(CFG.DATA_DIR, "hoicco.sqlite3")


def setup():
    global _ready
    if _ready:
        return app
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    ht = os.path.join(CFG.DATA_DIR, ".htaccess")
    if not os.path.exists(ht):
        with open(ht, "w") as f:
            f.write(PROTECT_HTACCESS)
    init_db(db_path(), CFG.DB_JOURNAL_MODE)
    # ルート登録（import 時にデコレータで app に追加される）
    from .routes import (admin, announcements, attendance, auth, children, events, health,  # noqa: F401
                         home, items, kiosk, messages, notebook, photos)
    _ready = True
    return app


def create_app():
    return setup()


# ---------------------------------------------------------------- フック
@app.hook("before_request")
def _before():
    db.connect(reuse_if_open=True)
    path = request.path
    if path.startswith("/static/"):
        return
    if CFG.DEMO_MODE:
        from . import demo
        demo.maybe_reset()
    elif not path.startswith("/setup") and not User.select().where(User.role == "admin").exists():
        core.go("/setup")
    if request.method == "POST" and not path.startswith("/kiosk/api"):
        check_csrf()


def content_security_policy():
    fonts_css = " https://fonts.googleapis.com" if CFG.USE_WEBFONTS else ""
    fonts = " https://fonts.gstatic.com" if CFG.USE_WEBFONTS else ""
    return ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'%s; font-src 'self' data:%s; "
            "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; object-src 'none'; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'self'" % (fonts_css, fonts))


@app.hook("after_request")
def _after():
    response.set_header("X-Content-Type-Options", "nosniff")
    response.set_header("X-Frame-Options", "SAMEORIGIN")
    response.set_header("Referrer-Policy", "same-origin")
    # カメラはQR打刻の画面でだけ使う。それ以外の端末機能は使わない
    response.set_header("Permissions-Policy",
                        "camera=(self), microphone=(), geolocation=(), payment=(), usb=()")
    if not request.path.startswith(("/static/", "/files/")):
        # 添付PDFはブラウザ内蔵ビューアで開くため CSP を付けない（nosniff と Content-Disposition で保護）
        response.set_header("Content-Security-Policy", content_security_policy())
    if not request.path.startswith("/static/"):
        response.set_header("Cache-Control", response.get_header("Cache-Control") or "no-store")
        if request.method == "POST":
            n = CFG.MAIL_FLUSH_PER_REQUEST
            try:
                if n:
                    from . import mailer
                    mailer.flush(n)
                from . import maintenance
                maintenance.maybe_daily()  # cron がなくても古い記録を掃除する
            except Exception:
                pass
    if not db.is_closed():
        db.close()


# ---------------------------------------------------------------- エラー画面
def _error_page(code, heading, default_msg):
    def handler(err):
        if not db.is_closed():
            db.close()
        msg = err.body if isinstance(err.body, str) and err.body and code != 500 else default_msg
        try:
            db.connect(reuse_if_open=True)
            html = render("common/error.html", code=code, heading=heading, message=msg)
            db.close()
            return html
        except Exception:
            return "<h1>%s</h1><p>%s</p>" % (heading, msg)
    return handler


app.error(403)(_error_page(403, "この操作はできません", "権限がありません。"))
app.error(404)(_error_page(404, "ページが見つかりません", "URLが変わったか、削除された可能性があります。"))
app.error(405)(_error_page(405, "この操作はできません", "画面を開き直してください。"))


@app.error(500)
def _err500(err):
    if not db.is_closed():
        db.close()
    try:
        log = os.path.join(CFG.DATA_DIR, "error.log")
        with open(log, "a", encoding="utf-8") as f:
            f.write("---- %s %s\n%s\n" % (request.method, request.path, err.traceback or err.exception))
    except Exception:
        pass
    return _error_page(500, "エラーが発生しました",
                       "処理中に問題が起きました。管理者にお知らせください（data/error.log に記録しました）。")(err)


# ---------------------------------------------------------------- 静的ファイル（WSGI用。CGIでは Apache が直接返す）
@app.get("/static/<filepath:path>")
def _static(filepath):
    res = bottle.static_file(filepath, root=core.STATIC_DIR)
    res.set_header("Cache-Control", "public, max-age=604800")
    return res

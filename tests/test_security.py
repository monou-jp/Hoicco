# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""権限・情報漏えい・入力の安全性に関するテスト"""
import os

from webtest import TestApp

from conftest import login
from hoicco.app import create_app
from hoicco.core import UPLOAD_DIR, csv_safe, safe_next
from hoicco.models import (Album, Attachment, Child, GuardianChild, Message, Photo, Session, Thread, User)


def csrf(app):
    return app.cookies.get("hoicco_csrf")


# ---------------------------------------------------------------- 他の家庭の情報が見えないこと
def other_family_thread(user_login):
    u = User.get(User.login_id == user_login)
    return Thread.select().where(Thread.guardian != u, Thread.guardian.is_null(False)).first()


def test_guardian_cannot_open_other_family_thread(app):
    login(app, "parent")
    t = other_family_thread("parent")
    assert t is not None
    r = app.get("/messages/%d" % t.id, expect_errors=True)
    assert r.status_int == 404
    r = app.post("/messages/%d" % t.id, {"_csrf": csrf(app), "body": "x"}, expect_errors=True)
    assert r.status_int == 404


def test_guardian_cannot_touch_other_child(app):
    login(app, "parent")
    parent = User.get(User.login_id == "parent")
    mine = {g.child_id for g in GuardianChild.select().where(GuardianChild.user == parent)}
    other = Child.select().where(Child.id.not_in(list(mine))).first()
    assert app.get("/children/%d" % other.id, expect_errors=True).status_int == 403
    r = app.post("/health/child/%d/record" % other.id, {"_csrf": csrf(app), "name": "x"}, expect_errors=True)
    assert r.status_int == 404
    r = app.post("/children/%d/contacts" % other.id, {"_csrf": csrf(app), "name": "x"}, expect_errors=True)
    assert r.status_int == 404
    r = app.post("/notebook/write", {"_csrf": csrf(app), "child_id": other.id}, expect_errors=True)
    assert r.status_int == 404
    # 他の子を ?child= で指定しても、自分の子の画面になる
    r = app.get("/children/me?child=%d" % other.id)
    assert other.name not in r.text


def test_guardian_message_attachment_is_private(app):
    t = other_family_thread("parent")
    m = Message.select().where(Message.thread == t).first()
    att = Attachment.create(owner_type="message", owner_id=m.id, filename="secret.pdf", stored="files/demo-news.pdf",
                            mime="application/pdf", size=1)
    login(app, "parent")
    assert app.get("/files/%d" % att.id, expect_errors=True).status_int == 404
    att.delete_instance()


def test_staff_cannot_read_director_consultation(app):
    t = Thread.select().where(Thread.to_director == True).first()  # noqa: E712
    assert t is not None
    m = Message.select().where(Message.thread == t).first()
    att = Attachment.create(owner_type="message", owner_id=m.id, filename="consult.pdf", stored="files/demo-news.pdf",
                            mime="application/pdf", size=1)
    login(app, "teacher")
    assert app.get("/messages/%d" % t.id, expect_errors=True).status_int == 404
    assert app.get("/files/%d" % att.id, expect_errors=True).status_int == 404
    login(app, "admin")
    assert app.get("/files/%d" % att.id).status_int == 200
    att.delete_instance()


def test_anonymous_consultation_hides_name(app):
    t = Thread.select().where(Thread.anonymous == True).first()  # noqa: E712
    login(app, "admin")
    r = app.get("/messages/%d" % t.id)
    assert t.guardian.name not in r.text


# ---------------------------------------------------------------- 販売用写真
def test_sale_album_protects_originals(app):
    a = Album.select().where(Album.for_sale == True, Album.is_published == True).first()  # noqa: E712
    assert a is not None
    a.allow_download = True  # 保護者向けダウンロード可にしていても、販売用なら元画像は渡さない
    a.save()
    p = Photo.select().where(Photo.album == a).first()
    login(app, "parent")
    assert app.get("/photo/%d/download" % p.id, expect_errors=True).status_int == 403
    assert app.get("/photos/%d/zip" % a.id, expect_errors=True).status_int == 403
    r = app.get("/photo/%d/thumb" % p.id)
    assert r.content_type == "image/jpeg"
    assert os.path.exists(os.path.join(UPLOAD_DIR, os.path.splitext(p.stored)[0] + "_pt.jpg"))
    r = app.get("/photo/%d/view" % p.id)
    with open(os.path.join(UPLOAD_DIR, p.stored), "rb") as f:
        assert r.body != f.read()
    a.allow_download = False
    a.save()


def test_file_content_type(app):
    login(app, "teacher")
    p = Photo.select().first()
    r = app.get("/photo/%d/thumb" % p.id)
    assert r.content_type.startswith("image/")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"


# ---------------------------------------------------------------- 入力・応答
def test_security_headers(app):
    login(app, "teacher")
    r = app.get("/")
    csp = r.headers.get("Content-Security-Policy", "")
    assert "script-src 'self'" in csp and "frame-ancestors 'self'" in csp
    assert r.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert "<script>" not in r.text  # インラインスクリプトを使わない（CSP）


def test_open_redirect_blocked():
    assert safe_next("/board") == "/board"
    for bad in ("//evil.example", "/\\evil.example", "https://evil.example", "/\r\nx", "javascript:alert(1)"):
        assert safe_next(bad) == ""


def test_login_next_is_safe(app):
    app.reset()
    r = app.get("/login")
    r = app.post("/login", {"_csrf": csrf(app), "login_id": "teacher", "password": "demo1234", "next": "/\\evil.example"})
    assert r.status_int == 303
    assert "evil" not in r.headers["Location"]


def test_login_by_email_checks_every_candidate(app):
    # 別の保護者が、職員と同じメールアドレスを登録していてもログインを妨げない
    p = User.get(User.login_id == "parent_f")
    p.email = "ogawa@example.com"
    p.save()
    app.reset()
    app.get("/login")
    r = app.post("/login", {"_csrf": csrf(app), "login_id": "ogawa@example.com", "password": "demo1234"})
    assert r.status_int == 303
    assert r.follow().status_int in (200, 303)
    p.email = ""
    p.save()


def test_csv_injection_neutralized(app):
    assert csv_safe("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert csv_safe("@SUM(1)") == "'@SUM(1)"
    assert csv_safe("ふつうの名前") == "ふつうの名前"
    assert csv_safe(3) == 3
    login(app, "parent")
    app.post("/account", {"_csrf": csrf(app), "name": "=1+1", "email": "", "phone": ""})
    login(app, "admin")
    r = app.get("/children?format=csv")
    assert "'=1+1" in r.text
    u = User.get(User.login_id == "parent")
    u.name = "青木 みほ"
    u.save()


def test_invalid_email_rejected(app):
    login(app, "parent")
    app.post("/account", {"_csrf": csrf(app), "name": "青木 みほ", "email": "a@b.jp\r\nBcc: x@y.jp", "phone": ""})
    assert "\n" not in User.get(User.login_id == "parent").email


def test_link_existing_guardian_requires_name(app):
    login(app, "teacher")
    c = Child.select().order_by(Child.id.desc()).first()
    r = app.post("/children/%d/guardian" % c.id, {"_csrf": csrf(app), "login_id": "parent", "name": ""})
    assert r.status_int == 303
    assert not GuardianChild.select().where(GuardianChild.child == c,
                                            GuardianChild.user == User.get(User.login_id == "parent")).exists()


def test_logout_other_devices(app):
    login(app, "teacher")
    other = TestApp(create_app())
    other.get("/login")
    other.post("/login", {"_csrf": other.cookies.get("hoicco_csrf"), "login_id": "teacher", "password": "demo1234"})
    assert other.get("/").status_int == 200
    app.post("/account/logout-all", {"_csrf": csrf(app)})
    assert other.get("/").status_int == 303  # ログイン画面へ
    assert app.get("/").status_int == 200    # 操作した端末はそのまま
    assert Session.select().where(Session.user == User.get(User.login_id == "teacher")).count() == 1


def test_password_reset_requires_mail_settings(app):
    app.reset()
    r = app.get("/password/forgot")
    assert "メールでの再設定を使っていません" in r.text
    r = app.get("/password/reset/invalid-token")
    assert r.status_int == 303


def test_demo_hides_server_details(app):
    login(app, "admin")
    r = app.get("/admin/system/backup")
    assert r.status_int == 303
    r = app.get("/admin/system/logs")
    assert "127.0.0.1" not in r.text


def test_delete_guardian_removes_their_messages(app):
    from hoicco.models import GuardianChild as GC
    login(app, "admin")
    g = User.get(User.login_id == "p03")
    tids = [t.id for t in Thread.select().where(Thread.guardian == g)]
    app.post("/admin/users/%d/delete" % g.id, {"_csrf": csrf(app)})
    assert not User.select().where(User.login_id == "p03").exists()
    assert not GC.select().where(GC.user == g.id).exists()
    assert not Thread.select().where(Thread.id.in_(tids or [0])).exists()

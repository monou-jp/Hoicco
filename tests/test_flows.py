# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""主要な操作の流れ"""
import datetime
import io
import json

from conftest import login
from hoicco.models import (AbsenceNotice, Announcement, AnnouncementRead, Attendance, Child, EventSignup, Event,
                           MailQueue, Message, NapSession, NotebookEntry, Photo, PhotoOrder, Thread, User, db)


def F(r, suffix):
    for f in r.forms.values():
        if (f.action or "").split("?")[0].endswith(suffix):
            return f
    raise AssertionError("form %s not found: %s" % (suffix, [f.action for f in r.forms.values()]))


def csrf(app):
    return app.cookies.get("hoicco_csrf")


def test_absence_and_confirm(app):
    login(app, "parent")
    r = app.get("/contact/absence")
    f = F(r, "/contact/absence")
    f["kind"] = "absent"
    f["reason"] = "体調不良"
    f["temperature"] = "38.0"
    f["detail"] = "熱があります"
    tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
    f["date"] = tomorrow
    r = f.submit().follow()
    assert "欠席の連絡を送りました" in r.text
    n = AbsenceNotice.select().where(AbsenceNotice.detail == "熱があります").first()
    assert n and n.temperature == "38.0"
    login(app, "teacher")
    r = app.post("/contacts/absence/%d/confirm" % n.id, {"_csrf": csrf(app), "next": "/"})
    assert r.status_int == 303
    assert AbsenceNotice.get_by_id(n.id).confirmed_at


def test_csrf_required(app):
    login(app, "teacher")
    r = app.post("/board/mark", {"child_id": 1, "action": "in"}, expect_errors=True)
    assert r.status_int == 403


def test_board_mark_fetch(app):
    login(app, "teacher")
    k = Child.select().first()
    r = app.post("/board/mark", {"_csrf": csrf(app), "child_id": k.id, "action": "reset"}, headers={"X-Requested-With": "fetch"})
    r = app.post("/board/mark", {"_csrf": csrf(app), "child_id": k.id, "action": "in", "person": "母"},
                 headers={"X-Requested-With": "fetch"})
    assert 'data-state="in"' in r.text
    a = Attendance.get(Attendance.child == k, Attendance.date == datetime.date.today())
    assert a.checkin_at and a.checkin_person == "母"
    r = app.post("/board/mark", {"_csrf": csrf(app), "child_id": k.id, "action": "out"}, headers={"X-Requested-With": "fetch"})
    assert 'data-state="out"' in r.text


def test_notebook_bulk_and_guardian_read(app):
    login(app, "teacher")
    r = app.get("/notebook")
    f = F(r, "/notebook/bulk")
    kid = [l.child for l in User.get(User.login_id == "parent").child_links if l.child.classroom_id == User.get(User.login_id == "teacher").staff_classes[0].classroom_id][0]
    f["comment_%d" % kid.id] = "テストのようすです"
    f["lunch_%d" % kid.id] = "完食"
    r = f.submit().follow()
    assert "保存しました" in r.text
    e = NotebookEntry.get(NotebookEntry.child == kid, NotebookEntry.side == "facility", NotebookEntry.date == datetime.date.today())
    assert e.data["lunch"] == "完食" and e.read_at is None
    login(app, "parent")
    r = app.get("/notebook?child=%d" % kid.id)
    assert "テストのようすです" in r.text
    assert NotebookEntry.get_by_id(e.id).read_at is not None


def test_announcement_flow(app):
    login(app, "admin")
    r = app.post("/announcements/new", {"_csrf": csrf(app), "title": "テストのお知らせ", "body": "本文 https://example.com",
                                         "category": "お知らせ", "all_classes": "1", "require_read": "1", "notify": "1"},
                 upload_files=[("files", "テスト.pdf", b"%PDF-1.4 test")]).follow()
    assert "テストのお知らせ" in r.text and "既読 0" in r.text
    a = Announcement.get(Announcement.title == "テストのお知らせ")
    assert MailQueue.select().where(MailQueue.subject.contains("テストのお知らせ")).count() >= 1
    login(app, "parent")
    r = app.get("/announcements/%d" % a.id)
    assert 'href="https://example.com"' in r.text
    assert AnnouncementRead.select().where(AnnouncementRead.announcement == a).count() == 1
    att = r.html.select(".attach-list a")[0]["href"]
    assert app.get(att).status_int == 200


def test_event_signup_capacity(app):
    login(app, "parent")
    ev = Event.get(Event.title == "運動会")
    r = app.get("/events/%d" % ev.id)
    f = [x for x in r.forms.values() if x.action.endswith("/signup")][0]
    f["attending"] = "1"
    f["attendees"] = "3"
    r = f.submit().follow()
    assert "参加で回答しました" in r.text


def test_photo_upload_and_order(app):
    login(app, "admin")
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), (200, 100, 50)).save(buf, "JPEG")
    album = [x for x in __import__("hoicco.models", fromlist=["Album"]).Album.select() if x.for_sale][0]
    before = Photo.select().where(Photo.album == album).count()
    r = app.post("/photos/%d/upload" % album.id, {"_csrf": csrf(app)}, upload_files=[("photos", "テスト写真.jpg", buf.getvalue())],
                 headers={"X-Requested-With": "fetch"})
    assert r.json["added"] == 1
    p = Photo.select().where(Photo.album == album).order_by(Photo.id.desc()).first()
    assert p.thumb and p.preview and Photo.select().where(Photo.album == album).count() == before + 1
    login(app, "parent")
    assert app.get("/photo/%d/view" % p.id).status_int == 200
    assert app.get("/photo/%d/download" % p.id, expect_errors=True).status_int == 403
    r = app.get("/photos/%d" % album.id)
    f = [x for x in r.forms.values() if x.action.endswith("/order")][0]
    f["q_%d_l" % p.id] = "2"
    r = f.submit().follow()
    o = PhotoOrder.select().where(PhotoOrder.user == User.get(User.login_id == "parent")).order_by(PhotoOrder.id.desc()).first()
    assert o.total == 80


def test_messages(app):
    login(app, "parent")
    r = app.get("/messages/new")
    f = F(r, "/messages/new")
    f["to"] = "director"
    f["anonymous"] = True
    f["subject"] = "匿名の相談テスト"
    f["body"] = "相談です"
    r = f.submit().follow()
    t = Thread.get(Thread.subject == "匿名の相談テスト")
    assert t.anonymous and t.to_director and t.child is None
    login(app, "teacher")
    assert app.get("/messages/%d" % t.id, expect_errors=True).status_int == 404  # 担任には見えない
    login(app, "admin")
    r = app.get("/messages/%d" % t.id)
    assert "匿名の" in r.text and "青木 みほ" not in r.text


def test_nap(app):
    login(app, "teacher")
    k = Child.select().where(Child.classroom == User.get(User.login_id == "teacher").staff_classes[0].classroom).first()
    app.post("/board/mark", {"_csrf": csrf(app), "child_id": k.id, "action": "in"})
    NapSession.delete().where(NapSession.child == k).execute()
    r = app.post("/nap/action", {"_csrf": csrf(app), "child_id": k.id, "action": "start"}, headers={"X-Requested-With": "fetch"})
    assert "睡眠中" in r.text
    r = app.post("/nap/action", {"_csrf": csrf(app), "child_id": k.id, "action": "check", "position": "side"}, headers={"X-Requested-With": "fetch"})
    r = app.post("/nap/action", {"_csrf": csrf(app), "child_id": k.id, "action": "end"}, headers={"X-Requested-With": "fetch"})
    assert "起床" in r.text


def test_kiosk(app):
    app.reset()
    assert app.get("/kiosk/demo-kiosk").status_int == 200
    assert app.get("/kiosk/wrong", expect_errors=True).status_int == 404
    k = Child.select().order_by(Child.id.desc()).first()
    Attendance.delete().where(Attendance.child == k, Attendance.date == datetime.date.today()).execute()
    r = app.post("/kiosk/api/scan", json.dumps({"token": "demo-kiosk", "code": "HOICCO:" + k.qr_token}),
                 content_type="application/json")
    assert r.json["ok"] and r.json["action"] == "in"
    r = app.post("/kiosk/api/scan", json.dumps({"token": "demo-kiosk", "code": "HOICCO:" + k.qr_token}),
                 content_type="application/json")
    assert r.json["action"] == "out"
    r = app.post("/kiosk/api/scan", json.dumps({"token": "x", "code": "HOICCO:" + k.qr_token}),
                 content_type="application/json", expect_errors=True)
    assert r.status_int == 403


def test_facility_type_switch(app):
    login(app, "admin")
    r = app.get("/admin/settings")
    f = F(r, "/admin/settings")
    f["facility_type"] = "dayservice"
    f["reset_modules"] = True
    f.submit()
    r = app.get("/board")
    assert "来所" in r.text and "利用者" in app.get("/children").text
    for p in ["/", "/notebook", "/health", "/contacts", "/events", "/items"]:
        assert app.get(p).status_int == 200, p
    assert app.get("/nap", expect_errors=True).status_int == 404
    login(app, "parent")
    for p in ["/", "/contact", "/notebook", "/health", "/menu"]:
        assert app.get(p).status_int == 200, p
    for t in ["school", "gakudo", "yochien", "hoikuen"]:
        login(app, "admin")
        f = F(app.get("/admin/settings"), "/admin/settings")
        f["facility_type"] = t
        f.submit()
        for p in ["/", "/board", "/notebook", "/children"]:
            assert app.get(p, expect_errors=True).status_int in (200, 404), (t, p)
        login(app, "parent")
        for p in ["/", "/contact", "/menu"]:
            assert app.get(p).status_int == 200, (t, p)


def test_ics(app):
    from hoicco.routes.events import ics_token
    u = User.get(User.login_id == "parent")
    r = app.get("/events.ics?u=%d&t=%s" % (u.id, ics_token(u)))
    assert "BEGIN:VEVENT" in r.text and "運動会" in r.text
    assert app.get("/events.ics?u=%d&t=bad" % u.id, expect_errors=True).status_int == 404


def test_invite_register(app):
    login(app, "teacher")
    k = Child.select().where(Child.is_active == True).order_by(Child.id.desc()).first()
    app.post("/children/%d/invite" % k.id, {"_csrf": csrf(app), "relation": "父"})
    from hoicco.models import InviteCode
    inv = InviteCode.select().order_by(InviteCode.id.desc()).first()
    app.reset()
    r = app.get("/register?code=" + inv.code)
    f = F(r, "/register")
    f["name"] = "新しい 保護者"
    f["login_id"] = "newparent"
    f["password"] = "password123"
    r = f.submit().follow()
    assert r.status_int == 200
    u = User.get(User.login_id == "newparent")
    assert u.child_links[0].child.id == k.id


def test_monthly_and_promote(app):
    login(app, "admin")
    r = app.get("/board/monthly?class=all")
    assert r.status_int == 200
    assert "﻿名前" in app.get("/board/monthly?format=csv&class=all").text

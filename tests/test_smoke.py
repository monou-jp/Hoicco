# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""全画面を役割ごとに開いて、エラーにならないことを確認する"""
import re

from conftest import login

STAFF_PAGES = ["/", "/board", "/board?class=all", "/board/monthly", "/board/monthly?format=csv", "/contacts",
               "/notebook", "/nap", "/nap/log", "/health", "/health/medication", "/announcements", "/announcements/new",
               "/events", "/events/new", "/items", "/photos", "/photos/new", "/messages", "/messages/new",
               "/children", "/children/new", "/children?format=csv", "/children/qr", "/account", "/account/password"]
ADMIN_PAGES = ["/admin/classes", "/admin/users", "/admin/users?role=guardian", "/admin/users/new", "/admin/settings",
               "/admin/system/mail", "/admin/system/logs", "/admin/kiosk", "/children/import", "/children/promote"]
GUARDIAN_PAGES = ["/", "/contact", "/contact/absence", "/contact/pickup", "/contact/medication", "/notebook",
                  "/notebook/write", "/announcements", "/events", "/photos", "/messages", "/messages/new",
                  "/items", "/health", "/children/me", "/menu", "/account"]


def crawl_links(app, html, seen, prefix_ok):
    for href in re.findall(r'href="(/[^"#]*)"', html):
        href = href.replace("&amp;", "&")
        if href in seen or href.startswith("/static") or "logout" in href or href.endswith(".zip") or "/zip" in href:
            continue
        if not any(href.startswith(p) for p in prefix_ok):
            continue
        seen.add(href)
        r = app.get(href, expect_errors=True)
        assert r.status_int in (200, 303), "%s -> %s" % (href, r.status_int)


def test_admin_pages(app):
    login(app, "admin")
    seen = set()
    for p in STAFF_PAGES + ADMIN_PAGES:
        r = app.get(p)
        assert r.status_int == 200, p
        crawl_links(app, r.text, seen, ["/children/", "/events/", "/announcements/", "/messages/", "/photos/", "/notebook/", "/health/", "/admin/users/"])


def test_teacher_pages(app):
    login(app, "teacher")
    for p in STAFF_PAGES:
        assert app.get(p).status_int == 200, p
    assert app.get("/admin/settings", expect_errors=True).status_int == 403


def test_guardian_pages(app):
    login(app, "parent")
    seen = set()
    for p in GUARDIAN_PAGES:
        r = app.get(p)
        assert r.status_int == 200, p
        crawl_links(app, r.text, seen, ["/events/", "/announcements/", "/messages/", "/photos/", "/notebook"])
    assert app.get("/board", expect_errors=True).status_int == 403
    assert app.get("/children", expect_errors=True).status_int == 403

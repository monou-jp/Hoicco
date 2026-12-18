# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""玄関端末のQR打刻（ログイン不要・端末ごとの合言葉URLで動く）"""
import json
import secrets

from bottle import abort, request

from ..core import (T, admin_required, app, audit, classrooms, flash, form, go, has_module, json_response, render,
                    token_hash)
from ..models import Attendance, Child, KioskDevice, now, today
from .attendance import record


def device_from(token):
    if not token or not has_module("kiosk"):
        return None
    d = KioskDevice.get_or_none(KioskDevice.token_hash == token_hash(token), KioskDevice.is_active == True)  # noqa: E712
    if d:
        KioskDevice.update(last_seen_at=now()).where(KioskDevice.id == d.id).execute()
    return d


@app.get("/kiosk/<token>")
def kiosk_page(token):
    d = device_from(token)
    if not d:
        abort(404, "この端末URLは無効です。管理者に新しいURLを発行してもらってください。")
    return render("kiosk/kiosk.html", title="QR打刻", device=d, token=token, classes=classrooms())


def _payload():
    try:
        return json.loads(request.body.read().decode("utf-8") or "{}")
    except ValueError:
        return {}


@app.post("/kiosk/api/scan")
def kiosk_scan():
    data = _payload()
    if not device_from(data.get("token") or request.get_header("X-Kiosk-Token")):
        return json_response({"ok": False, "error": "端末が登録されていません"}, 403)
    code = (data.get("code") or "").strip()
    child = None
    if code.startswith("HOICCO:"):
        child = Child.get_or_none(Child.qr_token == code[7:], Child.is_active == True)  # noqa: E712
    elif str(data.get("child_id") or "").isdigit():
        child = Child.get_or_none(Child.id == int(data["child_id"]), Child.is_active == True)  # noqa: E712
    if not child:
        return json_response({"ok": False, "error": "登録されていないQRコードです"}, 404)
    mode = data.get("mode") or "auto"
    a = Attendance.get_or_none(Attendance.child == child, Attendance.date == today())
    if mode == "auto":
        mode = "out" if (a and a.checkin_at and not a.checkout_at) else "in"
    if mode == "out" and not (a and a.checkin_at):
        mode = "in"
    if a and mode == "in" and a.checkin_at and not a.checkout_at:
        return json_response({"ok": True, "name": child.name, "action": "already",
                              "label": "%s済み（%s）" % (T()["checkin"], a.checkin_at.strftime("%H:%M"))})
    a = record(child, today(), mode, person=(data.get("person") or "")[:50], method="kiosk")
    t = a.checkin_at if mode == "in" else a.checkout_at
    return json_response({"ok": True, "name": child.name, "action": mode,
                          "label": "%s %s" % (T()["checkin"] if mode == "in" else T()["checkout"], t.strftime("%H:%M")),
                          "allergy": child.allergy})


@app.post("/kiosk/api/children")
def kiosk_children():
    data = _payload()
    if not device_from(data.get("token")):
        return json_response({"ok": False}, 403)
    att = {a.child_id: a for a in Attendance.select().where(Attendance.date == today())}
    out = []
    for c in Child.select().where(Child.is_active == True).order_by(Child.kana):  # noqa: E712
        a = att.get(c.id)
        state = "out" if a and a.checkout_at else ("in" if a and a.checkin_at else "none")
        out.append({"id": c.id, "name": c.name, "class_id": c.classroom_id, "state": state})
    return json_response({"ok": True, "children": out})


# ---------------------------------------------------------------- 管理
@app.get("/admin/kiosk")
@admin_required
def kiosk_admin():
    devices = list(KioskDevice.select().order_by(KioskDevice.id.desc()))
    return render("admin/kiosk.html", title="QR打刻の端末", devices=devices, new_url=request.query.getunicode("new") or "")


@app.post("/admin/kiosk")
@admin_required
def kiosk_create():
    token = secrets.token_urlsafe(24)
    d = KioskDevice.create(name=form("name") or "玄関の端末", token_hash=token_hash(token))
    audit("kiosk_create", d.id, d.name)
    flash("端末URLを発行しました。このURLは一度しか表示されません。端末のブラウザで開き、ホーム画面に追加してください。")
    go("/admin/kiosk", new="/kiosk/" + token)


@app.post("/admin/kiosk/<did:int>/revoke")
@admin_required
def kiosk_revoke(did):
    KioskDevice.update(is_active=False).where(KioskDevice.id == did).execute()
    audit("kiosk_revoke", did)
    flash("この端末URLを無効にしました。")
    go("/admin/kiosk")

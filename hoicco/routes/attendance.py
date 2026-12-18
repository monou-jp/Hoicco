# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""出欠ボード・登降園・欠席連絡・お迎え予定・月の出席簿"""
import calendar
import csv
import datetime
import io

from bottle import abort, request, response

from .. import mailer, terms
from ..core import (csv_row, T, active_child, app, can_access_child, classrooms, current_user, flash, form, form_list,
                    get_child_or_404, go, guardians_of, has_module, login_required, module_required, my_children,
                    my_class_ids, parse_date, query, query_date, render, settings, staff_required)
from ..models import (AbsenceNotice, Attendance, Child, Contact, MedicationRequest, PickupPlan, StaffClass, User,
                      db, now, today)


# ---------------------------------------------------------------- 状態計算
def tile_state(att, notice):
    if att and att.status == "absent":
        return "absent"
    if att and att.checkout_at:
        return "out"
    if att and att.checkin_at:
        return "in"
    if notice and notice.kind == "absent":
        return "absent"
    return "none"


def board_data(day, class_id=None):
    q = Child.select().where(Child.is_active == True)  # noqa: E712
    if class_id:
        q = q.where(Child.classroom == class_id)
    kids = list(q.order_by(Child.kana))
    ids = [k.id for k in kids] or [0]
    att = {a.child_id: a for a in Attendance.select().where(Attendance.date == day, Attendance.child.in_(ids))}
    notices = {}
    for n in (AbsenceNotice.select().where(AbsenceNotice.date == day, AbsenceNotice.cancelled == False,  # noqa: E712
                                           AbsenceNotice.child.in_(ids)).order_by(AbsenceNotice.id)):
        notices[n.child_id] = n
    pickups = {}
    for p in PickupPlan.select().where(PickupPlan.date == day, PickupPlan.cancelled == False, PickupPlan.child.in_(ids)):  # noqa: E712
        pickups[p.child_id] = p
    meds = set()
    if has_module("medication"):
        meds = {m.child_id for m in MedicationRequest.select().where(
            MedicationRequest.date == day, MedicationRequest.cancelled == False, MedicationRequest.child.in_(ids))}  # noqa: E712
    persons = {}
    for c in Contact.select().where(Contact.child.in_(ids), Contact.kind == "pickup"):
        if c.valid_until and c.valid_until < day:
            continue
        persons.setdefault(c.child_id, []).append(c)
    rows = []
    for k in kids:
        a, n = att.get(k.id), notices.get(k.id)
        rows.append({"child": k, "att": a, "notice": n, "pickup": pickups.get(k.id), "med": k.id in meds,
                     "state": tile_state(a, n), "persons": persons.get(k.id, [])})
    groups = []
    for c in classrooms():
        r = [x for x in rows if x["child"].classroom_id == c.id]
        if r:
            groups.append((c, r))
    none = [x for x in rows if not x["child"].classroom_id]
    if none:
        groups.append((None, none))
    return groups


@app.get("/board")
@staff_required
def board():
    day = query_date()
    class_id = query("class")
    if class_id == "":
        mine = my_class_ids()
        class_id = str(mine[0]) if len(mine) == 1 else "all"
    cid = int(class_id) if class_id.isdigit() else None
    groups = board_data(day, cid)
    counts = {"none": 0, "in": 0, "out": 0, "absent": 0}
    for _, rows in groups:
        for r in rows:
            counts[r["state"]] += 1
    return render("staff/board.html", title="出欠ボード", day=day, groups=groups, class_id=class_id,
                  classes=classrooms(), counts=counts)


@app.get("/board/tile/<child_id:int>")
@staff_required
def board_tile(child_id):
    day = query_date()
    for _, rows in board_data(day):
        for r in rows:
            if r["child"].id == child_id:
                return render("staff/_tile.html", r=r, day=day)
    abort(404)


def record(child, day, action, person="", note="", method="manual"):
    """出欠の記録。action: in / out / absent / reset / note"""
    u = current_user()
    a, _ = Attendance.get_or_create(child=child, date=day)
    t = now()
    if day != today():
        # 過去日・未来日を記録する場合は日付＋入力時刻の時分
        t = datetime.datetime.combine(day, t.time())
    if action == "in":
        a.status = "present"
        a.checkin_at = a.checkin_at or t
        if person:
            a.checkin_person = person
        a.checkout_at = None
    elif action == "out":
        a.status = "present"
        a.checkin_at = a.checkin_at or t
        a.checkout_at = t
        if person:
            a.checkout_person = person
    elif action == "absent":
        a.status = "absent"
        a.checkin_at = a.checkout_at = None
    elif action == "reset":
        a.status = "present"
        a.checkin_at = a.checkout_at = None
        a.checkin_person = a.checkout_person = ""
    if note or action == "note":
        a.note = note
    a.method = method
    a.updated_by = u if u and not getattr(u, "is_kiosk", False) else None
    a.updated_at = now()
    a.save()
    if action in ("in", "out") and day == today():
        label = T()["checkin"] if action == "in" else T()["checkout"]
        tm = (a.checkin_at if action == "in" else a.checkout_at).strftime("%H:%M")
        mailer.notify(guardians_of([child]), "【%s】%sさん %s %s" % (settings()["facility_name"], child.name, label, tm),
                      "%sさんの%sを%sに記録しました。%s" % (child.name, label, tm, ("\n送迎: " + person) if person else ""),
                      link_path="/", pref="notify_checkin")
    return a


@app.post("/board/mark")
@staff_required
def board_mark():
    child = Child.get_or_none(Child.id == (request.forms.get("child_id") or 0))
    if not child:
        abort(404)
    day = parse_date(form("date"), today())
    action = form("action")
    if action not in ("in", "out", "absent", "reset", "note"):
        abort(400)
    record(child, day, action, person=form("person"), note=form("note"))
    if request.get_header("X-Requested-With") == "fetch":
        return board_tile_html(child, day)
    go("/board", date=day.isoformat() if day != today() else None, **{"class": form("class")})


def board_tile_html(child, day):
    for _, rows in board_data(day, child.classroom_id):
        for r in rows:
            if r["child"].id == child.id:
                return render("staff/_tile.html", r=r, day=day)
    return ""


# ---------------------------------------------------------------- 月の出席簿
@app.get("/board/monthly")
@staff_required
def monthly():
    month = query("month") or today().strftime("%Y-%m")
    try:
        y, m = [int(x) for x in month.split("-")]
        first = datetime.date(y, m, 1)
    except ValueError:
        first = today().replace(day=1)
    days = [first + datetime.timedelta(days=i) for i in range(calendar.monthrange(first.year, first.month)[1])]
    cid = query("class")
    if not cid:
        mine = my_class_ids()
        cid = str(mine[0]) if mine else ""
    q = Child.select().where(Child.is_active == True)  # noqa: E712
    if cid.isdigit():
        q = q.where(Child.classroom == int(cid))
    kids = list(q.order_by(Child.kana))
    ids = [k.id for k in kids] or [0]
    last = days[-1]
    att = {}
    for a in Attendance.select().where(Attendance.child.in_(ids), Attendance.date.between(first, last)):
        att[(a.child_id, a.date)] = a
    notes = {}
    for n in AbsenceNotice.select().where(AbsenceNotice.child.in_(ids), AbsenceNotice.date.between(first, last),
                                          AbsenceNotice.cancelled == False):  # noqa: E712
        notes[(n.child_id, n.date)] = n
    table = []
    for k in kids:
        cells, present, absent = [], 0, 0
        for d in days:
            a, n = att.get((k.id, d)), notes.get((k.id, d))
            mark = ""
            if a and a.status == "absent" or (not (a and a.checkin_at) and n and n.kind == "absent"):
                mark, absent = "欠", absent + 1
            elif a and a.checkin_at:
                present += 1
                mark = "遅" if n and n.kind == "late" else ("早" if n and n.kind == "early" else "○")
            cells.append(mark)
        table.append((k, cells, present, absent))
    prev_m = (first - datetime.timedelta(days=1)).strftime("%Y-%m")
    next_m = (first + datetime.timedelta(days=32)).replace(day=1).strftime("%Y-%m")
    if query("format") == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        csv_row(w, ["名前"] + ["%d" % d.day for d in days] + ["出席", "欠席"])
        for k, cells, p, a in table:
            csv_row(w, [k.name] + cells + [p, a])
        response.content_type = "text/csv; charset=utf-8"
        response.set_header("Content-Disposition", "attachment; filename=attendance-%s.csv" % first.strftime("%Y-%m"))
        return "﻿" + buf.getvalue()
    return render("staff/monthly.html", title="月の出席簿", days=days, table=table, first=first, cid=cid,
                  classes=classrooms(), prev_m=prev_m, next_m=next_m)


# ---------------------------------------------------------------- 連絡（職員側）
@app.get("/contacts")
@staff_required
def contacts():
    day = parse_date(query("date"))
    cids = my_class_ids()
    q = (AbsenceNotice.select(AbsenceNotice, Child).join(Child))
    p = (PickupPlan.select(PickupPlan, Child).join(Child))
    if day:
        q = q.where(AbsenceNotice.date == day)
        p = p.where(PickupPlan.date == day)
    else:
        start = today() - datetime.timedelta(days=3)
        q = q.where(AbsenceNotice.date >= start)
        p = p.where(PickupPlan.date >= start)
    if cids and query("scope") != "all":
        q = q.where(Child.classroom.in_(cids))
        p = p.where(Child.classroom.in_(cids))
    notices = list(q.order_by(AbsenceNotice.date.desc(), AbsenceNotice.created_at.desc()).limit(200))
    pickups = list(p.order_by(PickupPlan.date.desc(), PickupPlan.time).limit(200)) if has_module("pickup") else []
    kids = list(Child.select().where(Child.is_active == True).order_by(Child.kana))  # noqa: E712
    return render("staff/contacts.html", title="連絡", notices=notices, pickups=pickups, day=day, kids=kids,
                  has_classes=bool(cids))


@app.post("/contacts/absence/<nid:int>/confirm")
@staff_required
def confirm_absence(nid):
    n = AbsenceNotice.get_or_none(AbsenceNotice.id == nid) or abort(404)
    if not n.confirmed_at:
        n.confirmed_by, n.confirmed_at = current_user(), now()
        n.save()
        if n.kind == "absent":
            a, _ = Attendance.get_or_create(child=n.child, date=n.date)
            if not a.checkin_at:
                a.status = "absent"
                a.note = a.note or n.reason
                a.save()
    from ..core import back
    back("/contacts")


@app.post("/contacts/pickup/<pid:int>/confirm")
@staff_required
def confirm_pickup(pid):
    p = PickupPlan.get_or_none(PickupPlan.id == pid) or abort(404)
    if not p.confirmed_at:
        p.confirmed_by, p.confirmed_at = current_user(), now()
        p.save()
    from ..core import back
    back("/contacts")


@app.post("/contacts/record")
@staff_required
def staff_record_absence():
    """電話などで受けた連絡を職員が代わりに記録する"""
    child = Child.get_or_none(Child.id == (request.forms.get("child_id") or 0)) or abort(404)
    kind = form("kind")
    if kind not in terms.ABSENCE_KINDS:
        abort(400)
    u = current_user()
    n = AbsenceNotice.create(child=child, date=parse_date(form("date"), today()), kind=kind, reason=form("reason"),
                             detail=form("detail"), time=form("time"), created_by=u, confirmed_by=u, confirmed_at=now())
    if kind == "absent":
        a, _ = Attendance.get_or_create(child=child, date=n.date)
        if not a.checkin_at:
            a.status = "absent"
            a.save()
    flash("%sさんの%sを記録しました。" % (child.name, terms.ABSENCE_KINDS[kind]))
    go("/contacts")


# ---------------------------------------------------------------- 保護者：連絡する
@app.get("/contact")
@login_required("guardian")
def contact_menu():
    child = active_child()
    kids = my_children()
    ids = [k.id for k in kids] or [0]
    recent = list(AbsenceNotice.select().where(AbsenceNotice.child.in_(ids), AbsenceNotice.date >= today() - datetime.timedelta(days=7))
                  .order_by(AbsenceNotice.date.desc(), AbsenceNotice.id.desc()).limit(10))
    pick = list(PickupPlan.select().where(PickupPlan.child.in_(ids), PickupPlan.date >= today())
                .order_by(PickupPlan.date, PickupPlan.time).limit(10)) if has_module("pickup") else []
    return render("guardian/contact.html", title="連絡する", child=child, recent=recent, pick=pick)


@app.get("/contact/absence")
@login_required("guardian")
def absence_form():
    child = active_child()
    if not child:
        go("/")
    return render("guardian/absence_form.html", title=T()["absence"], child=child, kinds=terms.ABSENCE_KINDS,
                  reasons=terms.ABSENCE_REASONS, d=parse_date(query("date"), today()))


@app.post("/contact/absence")
@login_required("guardian")
def absence_post():
    u = current_user()
    ids = form_list("child_ids") or [request.forms.get("child_id")]
    kids = [k for k in my_children(u) if str(k.id) in ids]
    kind = form("kind")
    if not kids or kind not in terms.ABSENCE_KINDS:
        flash("お子さまと連絡の種類を選んでください。", "error")
        go("/contact/absence")
    d1 = parse_date(form("date"), today())
    d2 = parse_date(form("date_to"), d1) if kind == "absent" else d1
    if d2 < d1:
        d2 = d1
    if (d2 - d1).days > 31:
        flash("まとめて連絡できるのは1か月分までです。", "error")
        go("/contact/absence")
    if d1 < today():
        flash("過去の日付には連絡できません。", "error")
        go("/contact/absence")
    if kind in ("late", "early") and not form("time"):
        flash("%sの時刻を入力してください。" % ("登園予定" if kind == "late" else "お迎え"), "error")
        go("/contact/absence")
    created = []
    with db.atomic():
        d = d1
        while d <= d2:
            for k in kids:
                created.append(AbsenceNotice.create(
                    child=k, date=d, kind=kind, reason=form("reason"), detail=form("detail"),
                    temperature=form("temperature"), time=form("time"), created_by=u))
            d += datetime.timedelta(days=1)
    # 担任へメール
    names = "、".join(k.name for k in kids)
    label = terms.ABSENCE_KINDS[kind]
    staff = list(User.select().join(StaffClass).where(StaffClass.classroom.in_([k.classroom_id for k in kids if k.classroom_id] or [0]),
                                                      User.is_active == True).distinct())  # noqa: E712
    span = d1.strftime("%m/%d") + ("〜" + d2.strftime("%m/%d") if d2 != d1 else "")
    mailer.notify(staff, "【%s連絡】%s %s" % (label, names, span),
                  "%s から%sの連絡がありました。\n日付: %s\n理由: %s\n%s" % (u.name, label, span, form("reason"), form("detail")),
                  link_path="/contacts")
    flash("%sの連絡を送りました。%sが確認すると「確認済み」になります。" % (label, T()["facility"]))
    go("/contact")


@app.post("/contact/absence/<nid:int>/cancel")
@login_required("guardian")
def absence_cancel(nid):
    n = AbsenceNotice.get_or_none(AbsenceNotice.id == nid) or abort(404)
    if not can_access_child(n.child) or n.date < today():
        abort(403)
    n.cancelled = True
    n.save()
    a = Attendance.get_or_none(Attendance.child == n.child, Attendance.date == n.date)
    if a and a.status == "absent" and not a.checkin_at:
        a.status = "present"
        a.save()
    flash("連絡を取り消しました。")
    go("/contact")


@app.get("/contact/pickup")
@login_required("guardian")
@module_required("pickup")
def pickup_form():
    child = active_child()
    if not child:
        go("/")
    persons = [c for c in Contact.select().where(Contact.child == child, Contact.kind == "pickup")]
    return render("guardian/pickup_form.html", title=T()["pickup"] + "の変更", child=child, persons=persons,
                  d=parse_date(query("date"), today()))


@app.post("/contact/pickup")
@login_required("guardian")
@module_required("pickup")
def pickup_post():
    child = get_child_or_404(request.forms.get("child_id") or 0)
    d = parse_date(form("date"), today())
    if d < today():
        flash("過去の日付には連絡できません。", "error")
        go("/contact/pickup")
    person = form("person") if form("person") != "__other" else form("person_other")
    if not person or not form("time"):
        flash("時刻と%sに来る方を入力してください。" % T()["pickup"], "error")
        go("/contact/pickup")
    PickupPlan.update(cancelled=True).where(PickupPlan.child == child, PickupPlan.date == d,
                                           PickupPlan.cancelled == False).execute()  # noqa: E712
    PickupPlan.create(child=child, date=d, time=form("time"), person=person, relation=form("relation"),
                      note=form("note"), created_by=current_user())
    flash("%sの予定を送りました。" % T()["pickup"])
    go("/contact")


@app.post("/contact/pickup/<pid:int>/cancel")
@login_required("guardian")
def pickup_cancel(pid):
    p = PickupPlan.get_or_none(PickupPlan.id == pid) or abort(404)
    if not can_access_child(p.child):
        abort(403)
    p.cancelled = True
    p.save()
    flash("取り消しました。")
    go("/contact")

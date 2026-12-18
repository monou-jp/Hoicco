# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""行事カレンダー・参加申込・iCal配信"""
import calendar
import csv
import datetime
import hashlib
import hmac
import io

from bottle import abort, request, response

from .. import holidays, mailer, queries
from ..core import (csv_row, CFG, T, app, audit, classrooms, current_user, flash, form, form_bool, form_int, form_list, go,
                    login_required, my_children, parse_date, query, render, settings, staff_required)
from ..models import Child, Event, EventSignup, EventTarget, User, db, now, today

KINDS = ["行事", "保護者参加", "面談", "休園", "その他"]


def month_param():
    m = query("month")
    try:
        y, mo = [int(x) for x in m.split("-")]
        return datetime.date(y, mo, 1)
    except ValueError:
        return today().replace(day=1)


def ics_token(user):
    return hmac.new(CFG.SECRET_KEY.encode(), ("ics:%d" % user.id).encode(), hashlib.sha256).hexdigest()[:32]


@app.get("/events")
@login_required()
def events():
    u = current_user()
    first = month_param()
    cal = calendar.Calendar(firstweekday=6)  # 日曜はじまり
    weeks = cal.monthdatescalendar(first.year, first.month)
    start, end = weeks[0][0], weeks[-1][-1]
    if u.is_staff:
        class_ids = None
        cid = query("class")
        if cid.isdigit():
            class_ids = [int(cid)]
    else:
        class_ids = queries.child_class_ids(my_children(u))
    evs = queries.events_between(start, end, class_ids)
    by_day = {}
    for e in evs:
        d = max(e.date, start)
        last = min(e.end_date or e.date, end)
        while d <= last:
            by_day.setdefault(d, []).append(e)
            d += datetime.timedelta(days=1)
    hol = {}
    for y in {start.year, end.year}:
        hol.update(holidays.holidays(y))
    month_events = [e for e in evs if (e.end_date or e.date) >= first and e.date <= weeks[-1][-1] and
                    (e.date.month == first.month or (e.end_date and e.end_date.month == first.month))]
    prev_m = (first - datetime.timedelta(days=1)).replace(day=1)
    next_m = (first + datetime.timedelta(days=32)).replace(day=1)
    ics = None
    if u.is_guardian:
        ics = "/events.ics?u=%d&t=%s" % (u.id, ics_token(u))
    return render("common/events.html", title=T()["event"] + "予定", weeks=weeks, first=first, by_day=by_day, hol=hol,
                  month_events=month_events, prev_m=prev_m, next_m=next_m, classes=classrooms(), ics=ics)


@app.get("/events/new")
@staff_required
def event_new():
    d = parse_date(query("date"), today())
    return render("staff/event_form.html", title=T()["event"] + "を追加", e=None, d=d, kinds=KINDS,
                  classes=classrooms(), target_ids=[])


def _apply(e):
    e.title = form("title")
    e.description = form("description")
    e.kind = form("kind") if form("kind") in KINDS else "行事"
    e.date = parse_date(form("date"), today())
    e.end_date = parse_date(form("end_date"))
    if e.end_date and e.end_date <= e.date:
        e.end_date = None
    e.start_time = form("start_time")
    e.end_time = form("end_time")
    e.location = form("location")
    e.items = form("items")
    e.signup = form_bool("signup")
    e.capacity = form_int("capacity", 0) or 0
    e.deadline = parse_date(form("deadline"))
    e.max_attendees = form_int("max_attendees", 2) or 1
    ids = [int(x) for x in form_list("classes") if x.isdigit()]
    e.all_classes = form_bool("all_classes") or not ids
    return ids


@app.post("/events/new")
@staff_required
def event_create():
    if not form("title"):
        flash("タイトルを入力してください。", "error")
        go("/events/new")
    with db.atomic():
        e = Event(author=current_user())
        ids = _apply(e)
        e.save()
        if not e.all_classes:
            for cid in ids:
                EventTarget.create(event=e, classroom=cid)
    audit("event_create", e.id, e.title)
    flash("追加しました。")
    go("/events/%d" % e.id)


@app.get("/events/<eid:int>")
@login_required()
def event_detail(eid):
    u = current_user()
    e = Event.get_or_none(Event.id == eid) or abort(404)
    kids = my_children(u) if u.is_guardian else []
    if u.is_guardian and not queries.event_visible_to(e, kids):
        abort(404)
    signups = list(EventSignup.select(EventSignup, Child).join(Child).where(EventSignup.event == e).order_by(Child.kana))
    total = sum(s.attendees for s in signups if s.attending)
    mine = {s.child_id: s for s in signups if s.child_id in [k.id for k in kids]}
    targets_kids = []
    if u.is_guardian and e.signup:
        cids = {t.classroom_id for t in e.targets}
        targets_kids = [k for k in kids if e.all_classes or k.classroom_id in cids]
    open_ = e.signup and (not e.deadline or e.deadline >= today()) and e.date >= today()
    full = e.capacity and total >= e.capacity
    not_answered = []
    if u.is_staff and e.signup:
        q = Child.select().where(Child.is_active == True)  # noqa: E712
        if not e.all_classes:
            q = q.where(Child.classroom.in_([t.classroom_id for t in e.targets] or [0]))
        answered = {s.child_id for s in signups}
        not_answered = [c for c in q.order_by(Child.kana) if c.id not in answered]
    return render("common/event_detail.html", title=e.title, e=e, signups=signups, total=total, mine=mine,
                  targets_kids=targets_kids, open_=open_, full=full, not_answered=not_answered,
                  targets=[t.classroom for t in e.targets])


@app.get("/events/<eid:int>/signups.csv")
@staff_required
def event_csv(eid):
    e = Event.get_or_none(Event.id == eid) or abort(404)
    buf = io.StringIO()
    w = csv.writer(buf)
    csv_row(w, [T()["group"], "名前", "参加", "人数", "備考", "回答者", "回答日時"])
    for s in EventSignup.select(EventSignup, Child).join(Child).where(EventSignup.event == e).order_by(Child.kana):
        csv_row(w, [s.child.classroom.name if s.child.classroom else "", s.child.name, "参加" if s.attending else "不参加",
                    s.attendees if s.attending else 0, s.note, s.user.name if s.user else "", s.updated_at])
    response.content_type = "text/csv; charset=utf-8"
    response.set_header("Content-Disposition", "attachment; filename=event-%d.csv" % e.id)
    return "\ufeff" + buf.getvalue()


@app.post("/events/<eid:int>/signup")
@login_required("guardian")
def event_signup(eid):
    u = current_user()
    e = Event.get_or_none(Event.id == eid) or abort(404)
    kids = {k.id: k for k in my_children(u)}
    child = kids.get(form_int("child_id", 0)) or abort(404)
    if not queries.event_visible_to(e, [child]):
        abort(404)
    if not e.signup or (e.deadline and e.deadline < today()) or e.date < today():
        flash("申込の受付は終了しています。", "error")
        go("/events/%d" % e.id)
    attending = form("attending") == "1"
    n = max(1, min(form_int("attendees", 1) or 1, e.max_attendees or 1))
    with db.atomic():
        others = sum(s.attendees for s in EventSignup.select().where(EventSignup.event == e, EventSignup.attending == True,  # noqa: E712
                                                                      EventSignup.child != child))
        if attending and e.capacity and others + n > e.capacity:
            flash("定員に達しているため申し込めません（残り%d人）。" % max(0, e.capacity - others), "error")
            go("/events/%d" % e.id)
        s, _ = EventSignup.get_or_create(event=e, child=child)
        s.user, s.attending, s.attendees, s.note, s.updated_at = u, attending, n if attending else 0, form("note"), now()
        s.save()
    flash("「%s」に%sで回答しました。" % (e.title, "参加" if attending else "不参加"))
    go("/events/%d" % e.id)


@app.get("/events/<eid:int>/edit")
@staff_required
def event_edit(eid):
    e = Event.get_or_none(Event.id == eid) or abort(404)
    return render("staff/event_form.html", title=T()["event"] + "を編集", e=e, d=e.date, kinds=KINDS,
                  classes=classrooms(), target_ids=[t.classroom_id for t in e.targets])


@app.post("/events/<eid:int>/edit")
@staff_required
def event_update(eid):
    e = Event.get_or_none(Event.id == eid) or abort(404)
    with db.atomic():
        ids = _apply(e)
        e.save()
        EventTarget.delete().where(EventTarget.event == e).execute()
        if not e.all_classes:
            for cid in ids:
                EventTarget.create(event=e, classroom=cid)
    flash("保存しました。")
    go("/events/%d" % e.id)


@app.post("/events/<eid:int>/delete")
@staff_required
def event_delete(eid):
    e = Event.get_or_none(Event.id == eid) or abort(404)
    audit("event_delete", e.id, e.title)
    e.delete_instance(recursive=True)
    flash("削除しました。")
    go("/events")


@app.post("/events/<eid:int>/remind")
@staff_required
def event_remind(eid):
    e = Event.get_or_none(Event.id == eid) or abort(404)
    answered = {s.child_id for s in EventSignup.select().where(EventSignup.event == e)}
    q = Child.select().where(Child.is_active == True)  # noqa: E712
    if not e.all_classes:
        q = q.where(Child.classroom.in_([t.classroom_id for t in e.targets] or [0]))
    kids = [c for c in q if c.id not in answered]
    from ..core import guardians_of
    n = mailer.notify(guardians_of(kids), "【ご回答ください】%s の参加申込" % e.title,
                      "%s（%s）の参加申込にまだご回答がありません。%s" % (
                          e.title, e.date.strftime("%m/%d"), ("締切は%sです。" % e.deadline.strftime("%m/%d")) if e.deadline else ""),
                      link_path="/events/%d" % e.id, pref="is_active")
    flash("未回答の%d件にメールを送りました%s。" % (n, "" if mailer.smtp_ready() else "（送信設定がないため履歴にのみ記録）"))
    go("/events/%d" % e.id)


# ---------------------------------------------------------------- iCal（スマホのカレンダーに購読）
def _ics_escape(s):
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


@app.get("/events.ics")
def events_ics():
    try:
        uid = int(query("u"))
    except ValueError:
        abort(404)
    u = User.get_or_none(User.id == uid, User.is_active == True)  # noqa: E712
    if not u or not hmac.compare_digest(query("t"), ics_token(u)):
        abort(404)
    class_ids = None if u.is_staff else queries.child_class_ids(my_children(u))
    evs = queries.events_between(today() - datetime.timedelta(days=60), today() + datetime.timedelta(days=400), class_ids)
    name = settings()["facility_name"]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hoicco//JP", "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:%s" % _ics_escape(name), "X-WR-TIMEZONE:Asia/Tokyo"]
    stamp = now().strftime("%Y%m%dT%H%M%S")
    for e in evs:
        lines += ["BEGIN:VEVENT", "UID:hoicco-event-%d@%s" % (e.id, request.urlparts.netloc or "hoicco"), "DTSTAMP:%s" % stamp]
        if e.start_time and len(e.start_time) >= 4 and not e.end_date:
            st = e.start_time.replace(":", "").zfill(4)
            et = (e.end_time or e.start_time).replace(":", "").zfill(4)
            lines += ["DTSTART;TZID=Asia/Tokyo:%sT%s00" % (e.date.strftime("%Y%m%d"), st),
                      "DTEND;TZID=Asia/Tokyo:%sT%s00" % (e.date.strftime("%Y%m%d"), et)]
        else:
            last = (e.end_date or e.date) + datetime.timedelta(days=1)
            lines += ["DTSTART;VALUE=DATE:%s" % e.date.strftime("%Y%m%d"), "DTEND;VALUE=DATE:%s" % last.strftime("%Y%m%d")]
        desc = e.description + (("\n持ち物: " + e.items.replace("\n", "、")) if e.items else "")
        lines += ["SUMMARY:%s" % _ics_escape(e.title), "DESCRIPTION:%s" % _ics_escape(desc),
                  "LOCATION:%s" % _ics_escape(e.location), "END:VEVENT"]
    lines.append("END:VCALENDAR")
    response.content_type = "text/calendar; charset=utf-8"
    return "\r\n".join(lines) + "\r\n"

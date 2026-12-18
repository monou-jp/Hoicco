# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""連絡帳・午睡チェック"""
import datetime

from bottle import request

from .. import mailer, terms
from ..core import (T, active_child, app, classrooms, current_user, flash, form, get_child_or_404, go,
                    guardians_of, login_required, module_required, my_class_ids, parse_date, query, query_date, render,
                    settings, staff_required)
from ..models import Attendance, Child, Classroom, NapCheck, NapSession, NotebookEntry, db, now, today


def schema(side):
    return T()["notebook_home" if side == "home" else "notebook_facility"]


def read_fields(side):
    data = {}
    for f in schema(side):
        v = form(f["key"])
        if v:
            data[f["key"]] = v
    return data


def entry(child, d, side):
    return NotebookEntry.get_or_none(NotebookEntry.child == child, NotebookEntry.date == d, NotebookEntry.side == side)


def save_entry(child, d, side, data, comment):
    e = entry(child, d, side)
    if not e:
        e = NotebookEntry(child=child, date=d, side=side)
    changed = (e.data != data) or (e.comment != comment)
    e.data, e.comment = data, comment
    e.author = current_user()
    e.updated_at = now()
    if changed:
        e.read_at = None
    e.save()
    return e, changed


def nap_text(child, d):
    naps = list(NapSession.select().where(NapSession.child == child, NapSession.date == d).order_by(NapSession.started_at))
    parts = []
    for n in naps:
        parts.append("%s〜%s" % (n.started_at.strftime("%H:%M"), n.ended_at.strftime("%H:%M") if n.ended_at else ""))
    return "、".join(parts)


# ---------------------------------------------------------------- 一覧・閲覧
@app.get("/notebook")
@login_required()
@module_required("notebook")
def notebook():
    u = current_user()
    if u.is_staff:
        return staff_notebook()
    child = active_child()
    if not child:
        go("/")
    d = parse_date(query("date"))
    dates = [r.date for r in NotebookEntry.select(NotebookEntry.date).where(NotebookEntry.child == child)
             .distinct().order_by(NotebookEntry.date.desc()).limit(30)]
    if not d:
        d = dates[0] if dates else today()
    home, fac = entry(child, d, "home"), entry(child, d, "facility")
    if fac and not fac.read_at:
        fac.read_at = now()
        fac.save()
    return render("guardian/notebook.html", title=T()["notebook"], child=child, d=d, home=home, fac=fac, dates=dates,
                  home_schema=schema("home"), fac_schema=schema("facility"))


def staff_notebook():
    d = query_date()
    cid = query("class")
    if not cid:
        mine = my_class_ids()
        cid = str(mine[0]) if mine else (str(classrooms()[0].id) if classrooms() else "")
    kids = list(Child.select().where(Child.is_active == True, Child.classroom == (int(cid) if cid.isdigit() else 0))  # noqa: E712
                .order_by(Child.kana))
    ids = [k.id for k in kids] or [0]
    entries = {}
    for e in NotebookEntry.select().where(NotebookEntry.date == d, NotebookEntry.child.in_(ids)):
        entries[(e.child_id, e.side)] = e
    att = {a.child_id: a for a in Attendance.select().where(Attendance.date == d, Attendance.child.in_(ids))}
    naps = {k.id: nap_text(k, d) for k in kids} if "nap" in settings()["module_list"] else {}
    return render("staff/notebook.html", title=T()["notebook"], d=d, cid=cid, kids=kids, entries=entries, att=att,
                  classes=classrooms(), home_schema=schema("home"), fac_schema=schema("facility"), naps=naps)


@app.post("/notebook/bulk")
@staff_required
@module_required("notebook")
def notebook_bulk():
    d = parse_date(form("date"), today())
    saved = 0
    fac_schema = schema("facility")
    notify = []
    with db.atomic():
        for cid in request.forms.decode().getall("child"):
            child = Child.get_or_none(Child.id == cid) if cid.isdigit() else None
            if not child:
                continue
            data = {}
            for f in fac_schema:
                v = form("%s_%s" % (f["key"], cid))
                if v:
                    data[f["key"]] = v
            comment = form("comment_%s" % cid)
            if not data and not comment:
                continue
            e, changed = save_entry(child, d, "facility", data, comment)
            if changed:
                saved += 1
                notify.append(child)
    for child in notify:
        mailer.notify(guardians_of([child]), "【%s】%sの%sが届きました" % (settings()["facility_name"], child.name, T()["notebook"]),
                      "%sさんの%s（%s）が書かれました。" % (child.name, T()["notebook"], d.strftime("%m/%d")),
                      link_path="/notebook?child=%d&date=%s" % (child.id, d.isoformat()))
    flash("%d人分を保存しました。" % saved if saved else "変更はありませんでした。")
    go("/notebook", date=d.isoformat(), **{"class": form("class")})


@app.get("/notebook/<child_id:int>")
@staff_required
@module_required("notebook")
def notebook_child(child_id):
    child = get_child_or_404(child_id)
    d = query_date()
    home, fac = entry(child, d, "home"), entry(child, d, "facility")
    if home and not home.read_at:
        home.read_at = now()
        home.save()
    history = list(NotebookEntry.select().where(NotebookEntry.child == child, NotebookEntry.date < d)
                   .order_by(NotebookEntry.date.desc()).limit(14))
    return render("staff/notebook_child.html", title=child.name + "の" + T()["notebook"], child=child, d=d, home=home,
                  fac=fac, home_schema=schema("home"), fac_schema=schema("facility"), history=history,
                  nap=nap_text(child, d))


@app.post("/notebook/<child_id:int>")
@staff_required
@module_required("notebook")
def notebook_child_post(child_id):
    child = get_child_or_404(child_id)
    d = parse_date(form("date"), today())
    e, changed = save_entry(child, d, "facility", read_fields("facility"), form("comment"))
    if changed:
        mailer.notify(guardians_of([child]), "【%s】%sの%sが届きました" % (settings()["facility_name"], child.name, T()["notebook"]),
                      "%sさんの%s（%s）が書かれました。" % (child.name, T()["notebook"], d.strftime("%m/%d")),
                      link_path="/notebook?child=%d&date=%s" % (child.id, d.isoformat()))
    flash("保存しました。")
    go("/notebook/%d" % child.id, date=d.isoformat())


# ---------------------------------------------------------------- 保護者が書く
@app.get("/notebook/write")
@login_required("guardian")
@module_required("notebook")
def notebook_write():
    child = active_child()
    if not child:
        go("/")
    d = parse_date(query("date"), today())
    return render("guardian/notebook_write.html", title=T()["notebook"] + "を書く", child=child, d=d,
                  e=entry(child, d, "home"), home_schema=schema("home"))


@app.post("/notebook/write")
@login_required("guardian")
@module_required("notebook")
def notebook_write_post():
    child = get_child_or_404(request.forms.get("child_id") or 0)
    d = parse_date(form("date"), today())
    if d < today() - datetime.timedelta(days=1):
        flash("過去の%sは書き換えられません。" % T()["notebook"], "error")
        go("/notebook")
    save_entry(child, d, "home", read_fields("home"), form("comment"))
    flash("%sを送りました。" % T()["notebook"])
    go("/notebook", child=child.id, date=d.isoformat())


# ---------------------------------------------------------------- 午睡チェック
def nap_cards(cid, d):
    kids = list(Child.select().where(Child.is_active == True, Child.classroom == cid).order_by(Child.kana))  # noqa: E712
    ids = [k.id for k in kids] or [0]
    att = {a.child_id: a for a in Attendance.select().where(Attendance.date == d, Attendance.child.in_(ids))}
    sessions = {}
    for s in NapSession.select().where(NapSession.date == d, NapSession.child.in_(ids)).order_by(NapSession.started_at):
        sessions.setdefault(s.child_id, []).append(s)
    cards = []
    for k in kids:
        a = att.get(k.id)
        here = bool(a and a.checkin_at and not a.checkout_at and a.status != "absent")
        ss = sessions.get(k.id, [])
        cur = ss[-1] if ss and not ss[-1].ended_at else None
        last_check = None
        if cur:
            last_check = NapCheck.select().where(NapCheck.nap == cur).order_by(NapCheck.checked_at.desc()).first()
        cards.append({"child": k, "here": here, "sessions": ss, "cur": cur, "last": last_check})
    return cards


@app.get("/nap")
@staff_required
@module_required("nap")
def nap():
    d = today()
    cid = query("class")
    if not cid:
        mine = my_class_ids()
        cid = str(mine[0]) if mine else (str(classrooms()[0].id) if classrooms() else "")
    room = Classroom.get_or_none(Classroom.id == (int(cid) if cid.isdigit() else 0))
    cards = nap_cards(room.id, d) if room else []
    return render("staff/nap.html", title="午睡チェック", cards=cards, room=room, classes=classrooms(),
                  positions=terms.NAP_POSITIONS, d=d)


@app.post("/nap/action")
@staff_required
@module_required("nap")
def nap_action():
    child = get_child_or_404(request.forms.get("child_id") or 0)
    act = form("action")
    d = today()
    u = current_user()
    cur = NapSession.select().where(NapSession.child == child, NapSession.date == d, NapSession.ended_at.is_null()).first()
    if act == "start" and not cur:
        cur = NapSession.create(child=child, date=d, started_at=now(), staff=u)
        NapCheck.create(nap=cur, position=form("position") or "up", staff=u)
    elif act == "check" and cur:
        NapCheck.create(nap=cur, position=form("position") or "up", breathing_ok=form("breathing") != "ng",
                        note=form("note"), staff=u)
    elif act == "end" and cur:
        cur.ended_at = now()
        cur.save()
    elif act == "undo" and cur:
        last = NapCheck.select().where(NapCheck.nap == cur).order_by(NapCheck.checked_at.desc()).first()
        if last and NapCheck.select().where(NapCheck.nap == cur).count() > 1:
            last.delete_instance()
        else:
            cur.delete_instance(recursive=True)
    if request.get_header("X-Requested-With") == "fetch":
        for c in nap_cards(child.classroom_id, d):
            if c["child"].id == child.id:
                return render("staff/_nap_card.html", c=c, positions=terms.NAP_POSITIONS,
                              interval=child.classroom.nap_interval if child.classroom else 10)
    go("/nap", **{"class": child.classroom_id})


@app.get("/nap/log")
@staff_required
@module_required("nap")
def nap_log():
    d = query_date()
    cid = query("class")
    q = NapSession.select(NapSession, Child).join(Child).where(NapSession.date == d)
    if cid.isdigit():
        q = q.where(Child.classroom == int(cid))
    sessions = list(q.order_by(Child.kana, NapSession.started_at))
    rows = []
    for s in sessions:
        rows.append((s, list(NapCheck.select().where(NapCheck.nap == s).order_by(NapCheck.checked_at))))
    room = Classroom.get_or_none(Classroom.id == int(cid)) if cid.isdigit() else None
    return render("staff/nap_log.html", title="午睡チェック表", rows=rows, d=d, cid=cid, room=room,
                  classes=classrooms(), positions=terms.NAP_POSITIONS)

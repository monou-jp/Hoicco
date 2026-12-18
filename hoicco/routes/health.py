# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""身体測定・健康記録（予防接種など）・与薬依頼"""
import datetime

from bottle import abort, request

from .. import charts, mailer, terms
from ..core import (T, active_child, app, classrooms, current_user, flash, form, form_float, go, has_module,
                    login_required, my_children, my_class_ids, parse_date, query, query_date, render, staff_required,
                    get_child_or_404)
from ..models import Child, HealthRecord, Measurement, MedicationRequest, StaffClass, User, db, now, today
from .announcements import attachments_of, save_attachments

RECORD_KINDS = ["予防接種", "既往歴", "健康診断", "歯科検診", "その他"]


def measure_fields():
    return [(k, terms.MEASURE_LABELS[k]) for k in T()["measure_fields"]]


def growth_chart(child):
    rows = list(Measurement.select().where(Measurement.child == child).order_by(Measurement.date))
    fields = T()["measure_fields"]
    series = []
    for i, key in enumerate([f for f in fields if f in ("height", "weight", "bp_high")][:2]):
        label, unit = terms.MEASURE_LABELS[key]
        series.append((label, [getattr(r, key) for r in rows], "series-" + "ab"[i], unit))
    return charts.line_chart([r.date for r in rows], series), rows


@app.get("/health")
@login_required()
def health_home():
    u = current_user()
    if not (has_module("health") or has_module("medication")):
        abort(404)
    if u.is_guardian:
        child = active_child()
        if not child:
            go("/")
        chart, rows = growth_chart(child)
        records = list(HealthRecord.select().where(HealthRecord.child == child).order_by(HealthRecord.date.desc()))
        return render("guardian/health.html", title="健康記録", child=child, chart=chart, rows=list(reversed(rows)),
                      records=records, fields=measure_fields(), kinds=RECORD_KINDS)
    if not has_module("health"):
        go("/health/medication")
    return measure_sheet()


def measure_sheet():
    d = query_date()
    cid = query("class")
    if not cid:
        mine = my_class_ids()
        cid = str(mine[0]) if mine else (str(classrooms()[0].id) if classrooms() else "")
    kids = list(Child.select().where(Child.is_active == True, Child.classroom == (int(cid) if cid.isdigit() else 0))  # noqa: E712
                .order_by(Child.kana))
    ids = [k.id for k in kids] or [0]
    cur = {m.child_id: m for m in Measurement.select().where(Measurement.date == d, Measurement.child.in_(ids))}
    prev = {}
    for m in Measurement.select().where(Measurement.date < d, Measurement.child.in_(ids)).order_by(Measurement.date):
        prev[m.child_id] = m
    return render("staff/measure.html", title="身体測定", d=d, cid=cid, kids=kids, cur=cur, prev=prev,
                  fields=measure_fields(), classes=classrooms())


@app.post("/health/measure")
@staff_required
def measure_save():
    d = parse_date(form("date"), today())
    keys = T()["measure_fields"]
    n = 0
    posted = [x for x in request.forms.decode().getall("child") if x.isdigit()]
    valid = {str(c.id) for c in Child.select(Child.id).where(Child.id.in_([int(x) for x in posted] or [0]))}
    with db.atomic():
        for cid in posted:
            if cid not in valid:
                continue
            vals = {}
            for k in keys:
                v = form_float("%s_%s" % (k, cid))
                if v is not None:
                    vals[k] = int(v) if k in ("bp_high", "bp_low", "pulse") else v
            if not vals:
                continue
            m, _ = Measurement.get_or_create(child=cid, date=d)
            for k, v in vals.items():
                setattr(m, k, v)
            m.staff = current_user()
            m.save()
            n += 1
    flash("%d人分を保存しました。" % n)
    go("/health", date=d.isoformat(), **{"class": form("class")})


@app.get("/health/child/<child_id:int>")
@staff_required
def health_child(child_id):
    child = get_child_or_404(child_id)
    chart, rows = growth_chart(child)
    records = list(HealthRecord.select().where(HealthRecord.child == child).order_by(HealthRecord.date.desc()))
    return render("staff/health_child.html", title=child.name + "の健康記録", child=child, chart=chart,
                  rows=list(reversed(rows)), records=records, fields=measure_fields(), kinds=RECORD_KINDS)


@app.post("/health/child/<child_id:int>/record")
@login_required()
def health_record_add(child_id):
    child = get_child_or_404(child_id)
    if not form("name"):
        flash("名前を入力してください。", "error")
    else:
        HealthRecord.create(child=child, kind=form("kind") if form("kind") in RECORD_KINDS else "その他", name=form("name"),
                            date=parse_date(form("date")), note=form("note"), created_by=current_user())
        flash("記録しました。")
    go("/health/child/%d" % child.id if current_user().is_staff else "/health")


@app.post("/health/record/<rid:int>/delete")
@login_required()
def health_record_delete(rid):
    r = HealthRecord.get_or_none(HealthRecord.id == rid) or abort(404)
    get_child_or_404(r.child_id)
    u = current_user()
    if u.is_guardian and r.created_by_id != u.id:
        abort(403)
    cid = r.child_id
    r.delete_instance()
    flash("削除しました。")
    go("/health/child/%d" % cid if u.is_staff else "/health")


# ---------------------------------------------------------------- 与薬
@app.get("/health/medication")
@staff_required
def medication_list():
    d = query_date()
    cids = my_class_ids()
    q = MedicationRequest.select(MedicationRequest, Child).join(Child).where(MedicationRequest.date == d)
    if cids and query("scope") != "all":
        q = q.where(Child.classroom.in_(cids))
    items = list(q.order_by(Child.kana))
    return render("staff/medication.html", title="与薬", d=d, items=items,
                  files={m.id: attachments_of("medication", m.id) for m in items}, has_classes=bool(cids))


@app.post("/health/medication/<mid:int>/<act>")
@staff_required
def medication_act(mid, act):
    m = MedicationRequest.get_or_none(MedicationRequest.id == mid) or abort(404)
    u = current_user()
    if act == "receive":
        m.received_by, m.received_at = u, now()
    elif act == "give":
        m.received_by = m.received_by or u
        m.received_at = m.received_at or now()
        m.given_by, m.given_at = u, now()
        m.result_note = form("result_note")
    elif act == "undo":
        m.given_by = m.given_at = None
    else:
        abort(404)
    m.save()
    go("/health/medication", date=m.date.isoformat())


@app.get("/contact/medication")
@login_required("guardian")
def medication_form():
    if not has_module("medication"):
        abort(404)
    child = active_child()
    if not child:
        go("/")
    recent = list(MedicationRequest.select().where(MedicationRequest.child.in_([k.id for k in my_children()] or [0]))
                  .order_by(MedicationRequest.date.desc()).limit(10))
    last = recent[0] if recent else None
    return render("guardian/medication_form.html", title="与薬の依頼", child=child, recent=recent, last=last)


@app.post("/contact/medication")
@login_required("guardian")
def medication_post():
    if not has_module("medication"):
        abort(404)
    child = get_child_or_404(request.forms.get("child_id") or 0)
    d1 = parse_date(form("date"), today())
    d2 = parse_date(form("date_to"), d1)
    if d2 < d1:
        d2 = d1
    if d1 < today() or not form("medicine"):
        flash("日付（今日以降）とお薬の名前を入力してください。", "error")
        go("/contact/medication")
    if not form("agree"):
        flash("医師から処方されたお薬であることの確認にチェックしてください。", "error")
        go("/contact/medication")
    d = d1
    first = None
    while d <= min(d2, d1 + datetime.timedelta(days=13)):
        m = MedicationRequest.create(child=child, date=d, medicine=form("medicine"), dosage=form("dosage"),
                                     timing=form("timing"), hospital=form("hospital"), note=form("note"),
                                     requested_by=current_user())
        if first is None:
            first = m
            save_attachments("medication", m.id)
        d += datetime.timedelta(days=1)
    staff = list(User.select().join(StaffClass).where(StaffClass.classroom == child.classroom_id, User.is_active == True))  # noqa: E712
    mailer.notify(staff, "【与薬依頼】%s %s" % (child.name, d1.strftime("%m/%d")),
                  "%s\nお薬: %s\n量: %s\n時間: %s" % (child.name, form("medicine"), form("dosage"), form("timing")),
                  link_path="/health/medication")
    flash("与薬の依頼を送りました。お薬は当日、{}に直接お渡しください。".format(T()["staff"]))
    go("/contact/medication")


@app.post("/contact/medication/<mid:int>/cancel")
@login_required("guardian")
def medication_cancel(mid):
    m = MedicationRequest.get_or_none(MedicationRequest.id == mid) or abort(404)
    get_child_or_404(m.child_id)
    if not m.given_at:
        m.cancelled = True
        m.save()
        flash("取り消しました。")
    go("/contact/medication")

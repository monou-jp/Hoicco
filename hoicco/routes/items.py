# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""持ち物（曜日ごとの持ち物・行事の持ち物・個別のお願い）"""
import datetime

from bottle import abort

from .. import mailer, queries
from ..core import (active_child, app, can_access_child, classrooms, current_user, flash, form, form_list, go,
                    guardians_of, login_required, module_required, parse_date, render, settings, staff_required)
from ..models import Child, ItemRequest, ItemRule, now, today


@app.get("/items")
@login_required()
@module_required("items")
def items():
    u = current_user()
    if u.is_guardian:
        child = active_child()
        if not child:
            go("/")
        days = [today() + datetime.timedelta(days=i) for i in range(7)]
        week = [(d, queries.items_for(d, child)) for d in days if d.weekday() < 6]
        requests = list(ItemRequest.select().where(ItemRequest.child == child).order_by(ItemRequest.created_at.desc()).limit(20))
        return render("guardian/items.html", title="持ち物", child=child, week=week, requests=requests)
    rules = list(ItemRule.select().order_by(ItemRule.weekday, ItemRule.id))
    open_reqs = list(ItemRequest.select(ItemRequest, Child).join(Child).where(ItemRequest.done_at.is_null())
                     .order_by(ItemRequest.created_at.desc()))
    done_reqs = list(ItemRequest.select(ItemRequest, Child).join(Child).where(ItemRequest.done_at.is_null(False))
                     .order_by(ItemRequest.done_at.desc()).limit(20))
    kids = list(Child.select().where(Child.is_active == True).order_by(Child.kana))  # noqa: E712
    return render("staff/items.html", title="持ち物", rules=rules, open_reqs=open_reqs, done_reqs=done_reqs,
                  classes=classrooms(), kids=kids)


@app.post("/items/rules")
@staff_required
@module_required("items")
def rule_add():
    if not form("title"):
        flash("持ち物の名前を入力してください。", "error")
        go("/items")
    for wd in form_list("weekday"):
        if wd.isdigit():
            ItemRule.create(title=form("title"), detail=form("detail"), weekday=int(wd),
                            classroom=int(form("classroom")) if form("classroom").isdigit() else None)
    flash("追加しました。")
    go("/items")


@app.post("/items/rules/<rid:int>/delete")
@staff_required
def rule_delete(rid):
    ItemRule.delete().where(ItemRule.id == rid).execute()
    flash("削除しました。")
    go("/items")


@app.post("/items/requests")
@staff_required
@module_required("items")
def request_add():
    ids = [int(x) for x in form_list("child_ids") if x.isdigit()]
    kids = list(Child.select().where(Child.id.in_(ids or [0])))
    if not kids or not form("title"):
        flash("%sとお願いの内容を入力してください。" % "対象", "error")
        go("/items")
    due = parse_date(form("due_date"))
    for k in kids:
        ItemRequest.create(child=k, title=form("title"), note=form("note"), due_date=due, created_by=current_user())
        mailer.notify(guardians_of([k]), "【%s】%sさんの持ち物のお願い" % (settings()["facility_name"], k.name),
                      "%s\n%s%s" % (form("title"), form("note"), ("\n期限: " + due.strftime("%m/%d")) if due else ""),
                      link_path="/items?child=%d" % k.id)
    flash("%d人にお願いを送りました。" % len(kids))
    go("/items")


@app.post("/items/requests/<rid:int>/done")
@login_required()
def request_done(rid):
    r = ItemRequest.get_or_none(ItemRequest.id == rid) or abort(404)
    if not can_access_child(r.child):
        abort(404)
    r.done_at = None if r.done_at else now()
    r.save()
    from ..core import back
    back("/items")

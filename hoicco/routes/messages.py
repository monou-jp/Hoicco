# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""メッセージ（保護者⇔園）と相談（園長あて・匿名可）"""
from bottle import abort, request

from .. import mailer, queries
from ..core import (T, active_child, app, current_user, flash, form, form_bool, form_int, go, guardians_of, login_required,
                    module_required, my_children, query, render, settings)
from ..models import Child, Message, StaffClass, Thread, ThreadRead, User, db, now
from .announcements import attachments_of, save_attachments


def get_thread(tid):
    u = current_user()
    t = Thread.get_or_none(Thread.id == tid) or abort(404)
    if not queries.threads_for(u).where(Thread.id == t.id).exists():
        abort(404)
    return t


def mark_read(t, u):
    ThreadRead.insert(thread=t, user=u, read_at=now()).on_conflict_replace().execute()


def staff_for_thread(t):
    if t.to_director:
        return list(User.select().where(User.role == "admin", User.is_active == True))  # noqa: E712
    q = User.select().where(User.is_active == True, User.role.in_(["staff", "admin"]))  # noqa: E712
    if t.classroom_id:
        q = q.join(StaffClass).where(StaffClass.classroom == t.classroom_id)
    users = list(q.distinct())
    return users or list(User.select().where(User.role == "admin", User.is_active == True))  # noqa: E712


@app.get("/messages")
@login_required()
@module_required("messages")
def threads():
    u = current_user()
    tab = query("tab")
    q = queries.threads_for(u)
    unread = set(queries.unread_thread_ids(u))
    if tab == "consult":
        q = q.where(Thread.category == "consult")
    elif tab == "unread":
        q = q.where(Thread.id.in_(list(unread) or [0]))
    items = list(q.order_by(Thread.last_at.desc()).limit(200))
    return render("common/threads.html", title="メッセージ", items=items, unread=unread, tab=tab)


@app.get("/messages/new")
@login_required()
@module_required("messages")
def thread_new():
    u = current_user()
    child = active_child() if u.is_guardian else None
    kids = list(Child.select().where(Child.is_active == True).order_by(Child.kana)) if u.is_staff else []  # noqa: E712
    pre = None
    if u.is_staff and query("child").isdigit():
        pre = Child.get_or_none(Child.id == int(query("child")))
    return render("common/thread_new.html", title="新しいメッセージ", child=child, kids=kids, pre=pre,
                  consult=query("type") == "consult")


@app.post("/messages/new")
@login_required()
@module_required("messages")
def thread_create():
    u = current_user()
    subject, body = form("subject"), form("body")
    if not subject or not body:
        flash("件名と本文を入力してください。", "error")
        go("/messages/new")
    with db.atomic():
        if u.is_guardian:
            kids = {k.id: k for k in my_children(u)}
            child = kids.get(form_int("child_id", 0))
            to = form("to")
            consult = to == "director"
            anonymous = consult and form_bool("anonymous")
            t = Thread.create(subject=subject, category="consult" if consult else "message", anonymous=anonymous,
                              child=None if anonymous else child, guardian=u, to_director=consult,
                              classroom=None if consult or not child else child.classroom_id)
            m = Message.create(thread=t, sender=u, from_staff=False, body=body)
            targets = staff_for_thread(t)
        else:
            child = Child.get_or_none(Child.id == (request.forms.get("child_id") or 0)) or abort(404)
            guardians = guardians_of([child])
            if not guardians:
                flash("この%sには%sのアカウントが登録されていません。" % (T()["member"], T()["guardian"]), "error")
                go("/messages/new")
            targets = []
            m = None
            for g in guardians:  # 保護者ごとにスレッドを作る（家庭内で別々に返信できる）
                t = Thread.create(subject=subject, child=child, guardian=g, classroom=child.classroom_id)
                m = Message.create(thread=t, sender=u, from_staff=True, body=body)
                mark_read(t, u)
                targets.append(g)
                save_attachments("message", m.id)
        if u.is_guardian:
            mark_read(t, u)
            save_attachments("message", m.id)
    label = "相談" if t.category == "consult" else "メッセージ"
    mailer.notify(targets, "【%s】新しい%s：%s" % (settings()["facility_name"], label, subject),
                  "新しい%sが届きました。\n件名: %s" % (label, subject), link_path="/messages/%d" % t.id)
    flash("送信しました。")
    go("/messages/%d" % t.id if u.is_guardian else "/messages")


@app.get("/messages/<tid:int>")
@login_required()
@module_required("messages")
def thread_view(tid):
    u = current_user()
    t = get_thread(tid)
    msgs = list(Message.select().where(Message.thread == t).order_by(Message.created_at, Message.id))
    files = {m.id: attachments_of("message", m.id) for m in msgs}
    mark_read(t, u)
    others = []
    if u.is_staff and t.child_id and not t.anonymous:
        others = list(queries.threads_for(u).where(Thread.child == t.child, Thread.id != t.id,
                                                   Thread.anonymous == False)  # noqa: E712
                      .order_by(Thread.last_at.desc()).limit(5))
    return render("common/thread.html", title=t.subject, t=t, msgs=msgs, files=files, others=others)


@app.post("/messages/<tid:int>")
@login_required()
@module_required("messages")
def thread_reply(tid):
    u = current_user()
    t = get_thread(tid)
    body = form("body")
    if not body:
        go("/messages/%d" % t.id)
    m = Message.create(thread=t, sender=u, from_staff=u.is_staff, body=body)
    save_attachments("message", m.id)
    t.last_at = now()
    t.closed = False
    t.save()
    mark_read(t, u)
    targets = [t.guardian] if u.is_staff and t.guardian else staff_for_thread(t)
    mailer.notify(targets, "【%s】返信がありました：%s" % (settings()["facility_name"], t.subject),
                  "「%s」に返信がありました。" % t.subject, link_path="/messages/%d" % t.id)
    go("/messages/%d" % t.id)


@app.post("/messages/<tid:int>/close")
@login_required("admin", "staff")
def thread_close(tid):
    t = get_thread(tid)
    t.closed = not t.closed
    t.save()
    flash("対応済みにしました。" if t.closed else "対応中に戻しました。")
    go("/messages/%d" % t.id)

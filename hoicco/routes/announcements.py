# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""お知らせ（既読管理・対象クラス・予約公開・添付）と添付ファイル配信"""

from bottle import abort, request

from .. import mailer, queries
from ..core import (app, audit, can_access_child, classrooms, current_user, flash, form, form_bool, form_list, go,
                    login_required, my_children, parse_datetime, query, remove_upload, render, save_upload, send_file,
                    settings, staff_required)
from ..models import (Announcement, AnnouncementRead, AnnouncementTarget, Attachment, GuardianChild, MedicationRequest,
                      db, now)

CATEGORIES = ["お知らせ", "園だより", "献立", "保健", "緊急"]


def attachments_of(kind, oid):
    return list(Attachment.select().where(Attachment.owner_type == kind, Attachment.owner_id == oid))


def delete_attachments(kind, ids):
    """削除する記録に付いていた添付ファイルを、ファイルごと消す"""
    ids = list(ids)
    if not ids:
        return
    for f in Attachment.select().where(Attachment.owner_type == kind, Attachment.owner_id.in_(ids)):
        remove_upload(f.stored)
        f.delete_instance()


def save_attachments(kind, oid, field="files"):
    errors = []
    for up in request.files.getall(field):
        if not up or not up.raw_filename:
            continue
        try:
            stored, name, size, mime = save_upload(up, "files")
            Attachment.create(owner_type=kind, owner_id=oid, filename=name, stored=stored, size=size, mime=mime)
        except ValueError as e:
            errors.append(str(e))
    for e in errors:
        flash(e, "error")


def send_notice(a):
    """公開済みで未通知のお知らせをメール通知"""
    if a.notified or a.publish_at > now():
        return 0
    audience = queries.announcement_audience(a)
    subject = "%s【%s】%s" % ("【緊急】" if a.urgent else "", settings()["facility_name"], a.title)
    n = mailer.notify(audience, subject, a.body[:600], link_path="/announcements/%d" % a.id,
                      pref="is_active" if a.urgent else "notify_email")
    a.notified = True
    a.save()
    return n


def dispatch_scheduled():
    n = 0
    for a in Announcement.select().where(Announcement.notified == False, Announcement.publish_at <= now()):  # noqa: E712
        n += send_notice(a)
    return n


def can_view(a, u):
    if u.is_staff:
        return True
    return queries.visible_announcements(u, my_children(u)).where(Announcement.id == a.id).exists()


@app.get("/announcements")
@login_required()
def ann_list():
    u = current_user()
    cat = query("category")
    if u.is_staff:
        dispatch_scheduled()
        q = Announcement.select()
    else:
        q = queries.visible_announcements(u, my_children(u))
    if cat:
        q = q.where(Announcement.category == cat)
    items = list(q.order_by(Announcement.publish_at.desc()).limit(100))
    read = {r.announcement_id for r in AnnouncementRead.select().where(AnnouncementRead.user == u)}
    return render("common/announcements.html", title="お知らせ", items=items, read=read, cat=cat, categories=CATEGORIES)


@app.get("/announcements/new")
@staff_required
def ann_new():
    return render("staff/announcement_form.html", title="お知らせを書く", a=None, classes=classrooms(),
                  target_ids=[], categories=CATEGORIES)


def _apply_form(a):
    a.title = form("title")
    a.body = form("body")
    a.category = form("category") if form("category") in CATEGORIES else "お知らせ"
    a.urgent = form_bool("urgent") or a.category == "緊急"
    a.require_read = form_bool("require_read")
    a.publish_at = parse_datetime(form("publish_at")) or now()
    a.expire_at = parse_datetime(form("expire_at"))
    ids = [int(x) for x in form_list("classes") if x.isdigit()]
    a.all_classes = form_bool("all_classes") or not ids
    return ids


@app.post("/announcements/new")
@staff_required
def ann_create():
    if not form("title"):
        flash("タイトルを入力してください。", "error")
        go("/announcements/new")
    with db.atomic():
        a = Announcement(author=current_user())
        ids = _apply_form(a)
        a.save()
        if not a.all_classes:
            for cid in ids:
                AnnouncementTarget.create(announcement=a, classroom=cid)
    save_attachments("announcement", a.id)
    if form_bool("notify"):
        n = send_notice(a)
        msg = "公開しました。" if a.publish_at <= now() else "%sに公開されます。" % a.publish_at.strftime("%m/%d %H:%M")
        flash(msg + ("（メール通知 %d件）" % n if n else ""))
    else:
        a.notified = True
        a.save()
        flash("公開しました。" if a.publish_at <= now() else "予約しました。")
    audit("announcement_create", a.id, a.title)
    go("/announcements/%d" % a.id)


@app.get("/announcements/<aid:int>")
@login_required()
def ann_detail(aid):
    u = current_user()
    a = Announcement.get_or_none(Announcement.id == aid) or abort(404)
    if not can_view(a, u):
        abort(404)
    status = None
    if u.is_guardian:
        AnnouncementRead.insert(announcement=a, user=u, read_at=now()).on_conflict_ignore().execute()
    else:
        audience = queries.announcement_audience(a)
        reads = {r.user_id: r.read_at for r in AnnouncementRead.select().where(AnnouncementRead.announcement == a)}
        rows = []
        for g in audience:
            kids = [l.child for l in GuardianChild.select().where(GuardianChild.user == g)]
            rows.append((g, kids, reads.get(g.id)))
        rows.sort(key=lambda r: (r[2] is not None, r[1][0].kana if r[1] else ""))
        status = {"rows": rows, "read": sum(1 for r in rows if r[2]), "total": len(rows)}
    return render("common/announcement_detail.html", title=a.title, a=a, files=attachments_of("announcement", a.id),
                  status=status, targets=[t.classroom for t in a.targets])


@app.get("/announcements/<aid:int>/edit")
@staff_required
def ann_edit(aid):
    a = Announcement.get_or_none(Announcement.id == aid) or abort(404)
    return render("staff/announcement_form.html", title="お知らせを編集", a=a, classes=classrooms(),
                  target_ids=[t.classroom_id for t in a.targets], categories=CATEGORIES,
                  files=attachments_of("announcement", a.id))


@app.post("/announcements/<aid:int>/edit")
@staff_required
def ann_update(aid):
    a = Announcement.get_or_none(Announcement.id == aid) or abort(404)
    with db.atomic():
        ids = _apply_form(a)
        a.save()
        AnnouncementTarget.delete().where(AnnouncementTarget.announcement == a).execute()
        if not a.all_classes:
            for cid in ids:
                AnnouncementTarget.create(announcement=a, classroom=cid)
        for fid in form_list("delete_file"):
            f = Attachment.get_or_none(Attachment.id == fid, Attachment.owner_type == "announcement", Attachment.owner_id == a.id)
            if f:
                remove_upload(f.stored)
                f.delete_instance()
    save_attachments("announcement", a.id)
    if form_bool("reset_reads"):
        AnnouncementRead.delete().where(AnnouncementRead.announcement == a).execute()
    flash("保存しました。")
    go("/announcements/%d" % a.id)


@app.post("/announcements/<aid:int>/delete")
@staff_required
def ann_delete(aid):
    a = Announcement.get_or_none(Announcement.id == aid) or abort(404)
    for f in attachments_of("announcement", a.id):
        remove_upload(f.stored)
        f.delete_instance()
    audit("announcement_delete", a.id, a.title)
    a.delete_instance(recursive=True)
    flash("削除しました。")
    go("/announcements")


@app.post("/announcements/<aid:int>/remind")
@staff_required
def ann_remind(aid):
    a = Announcement.get_or_none(Announcement.id == aid) or abort(404)
    read_ids = {r.user_id for r in AnnouncementRead.select().where(AnnouncementRead.announcement == a)}
    targets = [g for g in queries.announcement_audience(a) if g.id not in read_ids]
    n = mailer.notify(targets, "【再送・ご確認ください】%s" % a.title, a.body[:600], link_path="/announcements/%d" % a.id,
                      pref="is_active")
    flash("未読の%d家庭にメールを送りました%s。" % (n, "" if mailer.smtp_ready() else "（送信設定がないため送信履歴にのみ記録）"))
    go("/announcements/%d" % a.id)


# ---------------------------------------------------------------- 添付ファイル
@app.get("/files/<fid:int>")
@login_required()
def file_get(fid):
    u = current_user()
    f = Attachment.get_or_none(Attachment.id == fid) or abort(404)
    ok = False
    if f.owner_type == "announcement":
        a = Announcement.get_or_none(Announcement.id == f.owner_id)
        ok = bool(a and can_view(a, u))
    elif f.owner_type == "message":
        # メッセージの添付は、そのスレッドを見られる人だけ（園長あての相談は職員でも管理者のみ）
        from ..models import Message, Thread
        m = Message.get_or_none(Message.id == f.owner_id)
        ok = bool(m and queries.threads_for(u).where(Thread.id == m.thread_id).exists())
    elif f.owner_type == "medication":
        m = MedicationRequest.get_or_none(MedicationRequest.id == f.owner_id)
        ok = bool(m and can_access_child(m.child))
    if not ok:
        abort(404)
    inline = f.mime.startswith("image/") or f.mime == "application/pdf"
    return send_file(f.stored, f.filename, download=not inline, mime=f.mime)

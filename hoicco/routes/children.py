# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""名簿（園児・生徒・利用者）・保護者の紐付け・招待コード・緊急連絡先・進級・CSV・QRカード"""
import csv
import datetime
import io
import secrets

from bottle import abort, request, response

from ..core import (csv_row, T, admin_required, app, audit, classrooms, current_user, flash, form, form_bool, go, hash_password,
                    login_required, parse_date, query, random_code, render, staff_required, get_child_or_404,
                    valid_email)
from ..models import (Attendance, Child, Classroom, Contact, GuardianChild, InviteCode, User, db, now, today)


def new_qr_token():
    return secrets.token_urlsafe(12)


@app.get("/children")
@staff_required
def children():
    cid = query("class")
    q = Child.select()
    if query("left") == "1":
        q = q.where(Child.is_active == False)  # noqa: E712
    else:
        q = q.where(Child.is_active == True)  # noqa: E712
    if cid.isdigit():
        q = q.where(Child.classroom == int(cid))
    kw = query("q")
    if kw:
        q = q.where(Child.name.contains(kw) | Child.kana.contains(kw))
    kids = list(q.order_by(Child.kana))
    links = {}
    for g in GuardianChild.select(GuardianChild, User).join(User).where(GuardianChild.child.in_([k.id for k in kids] or [0])):
        links.setdefault(g.child_id, []).append(g)
    if query("format") == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        csv_row(w, ["名前", "ふりがな", "生年月日", T()["group"], "アレルギー", "対応", "写真掲載", T()["guardian"]])
        for k in kids:
            csv_row(w, [k.name, k.kana, k.birthday or "", k.classroom.name if k.classroom else "", k.allergy, k.allergy_action,
                        "可" if k.photo_ok else "不可", " / ".join("%s(%s)" % (g.user.name, g.relation) for g in links.get(k.id, []))])
        response.content_type = "text/csv; charset=utf-8"
        response.set_header("Content-Disposition", "attachment; filename=roster.csv")
        return "﻿" + buf.getvalue()
    return render("staff/children.html", title=T()["member"] + "名簿", kids=kids, links=links, classes=classrooms(),
                  cid=cid, kw=kw)


def _apply(c):
    c.name = form("name")
    c.kana = form("kana")
    c.birthday = parse_date(form("birthday"))
    c.gender = form("gender")
    c.classroom = int(form("classroom")) if form("classroom").isdigit() else None
    c.enrolled_on = parse_date(form("enrolled_on"))
    c.allergy = form("allergy")
    c.allergy_action = form("allergy_action")
    c.medical_notes = form("medical_notes")
    c.staff_notes = form("staff_notes")
    c.photo_ok = form_bool("photo_ok")


@app.get("/children/new")
@staff_required
def child_new():
    return render("staff/child_form.html", title=T()["member"] + "を登録", c=None, classes=classrooms())


@app.post("/children/new")
@staff_required
def child_create():
    if not form("name"):
        flash("名前を入力してください。", "error")
        go("/children/new")
    c = Child(qr_token=new_qr_token())
    _apply(c)
    c.save()
    audit("child_create", c.id, c.name)
    flash("%sさんを登録しました。%sに招待コードを渡すと、アカウントを作ってもらえます。" % (c.name, T()["guardian"]))
    go("/children/%d" % c.id)


@app.get("/children/<cid:int>")
@staff_required
def child_detail(cid):
    c = get_child_or_404(cid)
    links = list(GuardianChild.select(GuardianChild, User).join(User).where(GuardianChild.child == c))
    invites = list(InviteCode.select().where(InviteCode.child == c, InviteCode.used_at.is_null(), InviteCode.expires_at > now()))
    contacts = list(Contact.select().where(Contact.child == c).order_by(Contact.kind, Contact.priority, Contact.id))
    since = today() - datetime.timedelta(days=30)
    att = list(Attendance.select().where(Attendance.child == c, Attendance.date >= since))
    stats = {"present": sum(1 for a in att if a.checkin_at), "absent": sum(1 for a in att if a.status == "absent")}
    return render("staff/child_detail.html", title=c.name, c=c, links=links, invites=invites, contacts=contacts,
                  stats=stats)


@app.get("/children/<cid:int>/edit")
@staff_required
def child_edit(cid):
    c = get_child_or_404(cid)
    return render("staff/child_form.html", title=c.name + "の情報を編集", c=c, classes=classrooms())


@app.post("/children/<cid:int>/edit")
@staff_required
def child_update(cid):
    c = get_child_or_404(cid)
    _apply(c)
    c.save()
    audit("child_update", c.id, c.name)
    flash("保存しました。")
    go("/children/%d" % c.id)


@app.post("/children/<cid:int>/withdraw")
@admin_required
def child_withdraw(cid):
    c = get_child_or_404(cid)
    c.is_active = not c.is_active
    c.left_on = today() if not c.is_active else None
    c.save()
    audit("child_withdraw" if not c.is_active else "child_restore", c.id, c.name)
    flash("退園（退所）扱いにしました。名簿から外れますが、記録は残ります。" if not c.is_active else "在籍に戻しました。")
    go("/children/%d" % c.id)


@app.post("/children/<cid:int>/delete")
@admin_required
def child_delete(cid):
    c = get_child_or_404(cid)
    name = c.name
    from ..models import MedicationRequest
    from .announcements import delete_attachments
    with db.atomic():
        delete_attachments("medication", [m.id for m in MedicationRequest.select().where(MedicationRequest.child == c)])
        c.delete_instance(recursive=True)
    audit("child_delete", cid, name)
    flash("%sさんのデータを削除しました。" % name)
    go("/children")


@app.post("/children/<cid:int>/invite")
@staff_required
def child_invite(cid):
    c = get_child_or_404(cid)
    code = random_code(8)
    InviteCode.create(code=code, child=c, relation=form("relation"), expires_at=now() + datetime.timedelta(days=30))
    flash("招待コードを発行しました：%s（30日間有効）" % code)
    go("/children/%d" % c.id)


@app.get("/children/<cid:int>/invite/<code>/print")
@staff_required
def invite_print(cid, code):
    c = get_child_or_404(cid)
    inv = InviteCode.get_or_none(InviteCode.code == code, InviteCode.child == c) or abort(404)
    return render("staff/invite_print.html", title="招待コード", c=c, inv=inv)


def _norm_name(s):
    return "".join((s or "").split())


@app.post("/children/<cid:int>/guardian")
@staff_required
def child_add_guardian(cid):
    """職員が保護者アカウントを直接作る／既存アカウントに紐付ける"""
    c = get_child_or_404(cid)
    login_id = form("login_id")
    u = User.get_or_none(User.login_id == login_id) if login_id else None
    if u and not u.is_guardian:
        flash("そのIDは%sのアカウントではないため、紐付けできません。" % T()["guardian"], "error")
        go("/children/%d" % c.id)
    if u and _norm_name(form("name")) != _norm_name(u.name):
        # IDの打ち間違いで別の家庭に子どもの情報が見えてしまうのを防ぐため、名前でも確認する
        flash("既存のアカウントに紐付けるときは、確認のためそのアカウントの名前を正しく入力してください。", "error")
        go("/children/%d" % c.id)
    if form("email") and not valid_email(form("email")):
        flash("メールアドレスの形式が正しくありません。", "error")
        go("/children/%d" % c.id)
    temp = None
    if not u:
        if not form("name") or len(login_id) < 4:
            flash("名前と4文字以上のログインIDを入力してください。", "error")
            go("/children/%d" % c.id)
        temp = random_code(10)
        u = User.create(login_id=login_id, name=form("name"), role="guardian", email=form("email"),
                        password_hash=hash_password(temp), must_change_password=True)
    GuardianChild.get_or_create(user=u, child=c, defaults={"relation": form("relation")})
    audit("guardian_link", c.id, u.login_id)
    if temp:
        flash("アカウントを作りました。ID: %s ／ 仮パスワード: %s（初回ログイン時に変更してもらいます）" % (u.login_id, temp))
    else:
        flash("%sさんを紐付けました。" % u.name)
    go("/children/%d" % c.id)


@app.post("/children/<cid:int>/guardian/<uid:int>/unlink")
@staff_required
def child_unlink(cid, uid):
    c = get_child_or_404(cid)
    GuardianChild.delete().where(GuardianChild.child == c, GuardianChild.user == uid).execute()
    audit("guardian_unlink", c.id, uid)
    flash("紐付けを外しました。")
    go("/children/%d" % c.id)


# ---------------------------------------------------------------- 緊急連絡先・お迎え可能者
def contact_redirect(c):
    go("/children/%d" % c.id if current_user().is_staff else "/children/me")


@app.post("/children/<cid:int>/contacts")
@login_required()
def contact_add(cid):
    c = get_child_or_404(cid)
    if not form("name"):
        flash("名前を入力してください。", "error")
        contact_redirect(c)
    Contact.create(child=c, kind="pickup" if form("kind") == "pickup" else "emergency", name=form("name"),
                   relation=form("relation"), phone=form("phone"), note=form("note"),
                   priority=int(form("priority")) if form("priority").isdigit() else 1,
                   valid_from=parse_date(form("valid_from")), valid_until=parse_date(form("valid_until")))
    flash("追加しました。")
    contact_redirect(c)


@app.post("/children/contacts/<xid:int>/delete")
@login_required()
def contact_delete(xid):
    x = Contact.get_or_none(Contact.id == xid) or abort(404)
    c = get_child_or_404(x.child_id)
    x.delete_instance()
    flash("削除しました。")
    contact_redirect(c)


@app.get("/children/me")
@login_required("guardian")
def child_me():
    from ..core import active_child
    c = active_child()
    if not c:
        go("/")
    contacts = list(Contact.select().where(Contact.child == c).order_by(Contact.kind, Contact.priority, Contact.id))
    return render("guardian/child.html", title=c.name + "の情報", child=c, contacts=contacts)


@app.post("/children/me")
@login_required("guardian")
def child_me_post():
    c = get_child_or_404(request.forms.get("child_id") or 0)
    c.allergy = form("allergy")
    c.medical_notes = form("medical_notes")
    c.save()
    audit("child_update_by_guardian", c.id, c.name)
    flash("保存しました。%sにも伝わります。" % T()["facility"])
    go("/children/me")


# ---------------------------------------------------------------- CSV取り込み
@app.get("/children/import")
@admin_required
def import_form():
    return render("staff/import.html", title="CSVで取り込み")


@app.post("/children/import")
@admin_required
def import_post():
    up = request.files.get("file")
    if not up:
        flash("CSVファイルを選んでください。", "error")
        go("/children/import")
    raw = up.file.read()
    for enc in ("utf-8-sig", "cp932"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            text = None
    if text is None:
        flash("文字コードを判別できません（UTF-8 か Shift_JIS で保存してください）。", "error")
        go("/children/import")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        go("/children/import")
    header = [h.strip() for h in rows[0]]
    idx = {name: header.index(name) for name in header}

    def col(r, *names):
        for n in names:
            if n in idx and idx[n] < len(r):
                return r[idx[n]].strip()
        return ""
    rooms = {c.name: c for c in Classroom.select()}
    added = 0
    with db.atomic():
        for r in rows[1:]:
            name = col(r, "名前", "氏名")
            if not name:
                continue
            room_name = col(r, "クラス", "グループ", "コース", T()["group"])
            room = rooms.get(room_name)
            if room_name and not room:
                room = Classroom.create(name=room_name, sort=len(rooms))
                rooms[room_name] = room
            bd = col(r, "生年月日", "誕生日").replace("/", "-")
            Child.create(name=name, kana=col(r, "ふりがな", "よみがな", "かな"), birthday=parse_date(bd), classroom=room,
                         allergy=col(r, "アレルギー"), qr_token=new_qr_token())
            added += 1
    audit("child_import", added)
    flash("%d人を取り込みました。" % added)
    go("/children")


# ---------------------------------------------------------------- 進級
@app.get("/children/promote")
@admin_required
def promote_form():
    rooms = classrooms()
    counts = {r.id: Child.select().where(Child.classroom == r, Child.is_active == True).count() for r in rooms}  # noqa: E712
    return render("staff/promote.html", title="進級・クラス替え", rooms=rooms, counts=counts)


@app.post("/children/promote")
@admin_required
def promote_post():
    rooms = classrooms()
    moves = {}
    for r in rooms:
        v = form("to_%d" % r.id)
        if v:
            moves[r.id] = v
    if not moves:
        flash("移動先が選ばれていません。", "error")
        go("/children/promote")
    # 先に対象を確定させてから移動（玉突きを防ぐ）
    plan = {rid: [c.id for c in Child.select().where(Child.classroom == rid, Child.is_active == True)] for rid in moves}  # noqa: E712
    graduated = moved = 0
    with db.atomic():
        for rid, dest in moves.items():
            ids = plan[rid]
            if not ids:
                continue
            if dest == "graduate":
                Child.update(is_active=False, left_on=today()).where(Child.id.in_(ids)).execute()
                graduated += len(ids)
            elif dest.isdigit():
                Child.update(classroom=int(dest)).where(Child.id.in_(ids)).execute()
                moved += len(ids)
    audit("promote", "", "moved=%d graduated=%d" % (moved, graduated))
    flash("%d人を進級、%d人を卒園（退所）にしました。" % (moved, graduated))
    go("/children")


# ---------------------------------------------------------------- QRカード
@app.get("/children/qr")
@staff_required
def qr_cards():
    cid = query("class")
    q = Child.select().where(Child.is_active == True)  # noqa: E712
    if cid.isdigit():
        q = q.where(Child.classroom == int(cid))
    return render("staff/qr_cards.html", title="QRカード", kids=list(q.order_by(Child.classroom, Child.kana)),
                  classes=classrooms(), cid=cid)


@app.post("/children/<cid:int>/qr/reset")
@staff_required
def qr_reset(cid):
    c = get_child_or_404(cid)
    c.qr_token = new_qr_token()
    c.save()
    flash("QRコードを作り直しました。古いカードは使えなくなります。")
    go("/children/%d" % c.id)

# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""管理：クラス・アカウント・設定・システム情報・メール送信履歴・操作ログ・バックアップ"""
import json
import os
import platform
import sqlite3
import sys
import tempfile

from bottle import abort, request, response

from .. import __version__, images, mailer, terms
from ..core import (CFG, CLASS_COLORS, admin_required, app, audit, classrooms, current_user, flash, form, form_bool,
                    form_int, form_list, go, hash_password, query, random_code, render, runtime_mode, save_setting,
                    is_https, settings, valid_email)
from ..models import AuditLog, Child, Classroom, MailQueue, StaffClass, User, db, now


# ---------------------------------------------------------------- クラス
@app.get("/admin/classes")
@admin_required
def classes():
    rooms = list(Classroom.select().order_by(Classroom.is_active.desc(), Classroom.sort, Classroom.id))
    counts = {r.id: Child.select().where(Child.classroom == r, Child.is_active == True).count() for r in rooms}  # noqa: E712
    staff = {}
    for sc in StaffClass.select(StaffClass, User).join(User):
        staff.setdefault(sc.classroom_id, []).append(sc.user)
    return render("admin/classes.html", title="クラス", rooms=rooms, counts=counts, staff=staff, colors=CLASS_COLORS)


@app.post("/admin/classes")
@admin_required
def class_add():
    if form("name"):
        n = Classroom.select().count()
        Classroom.create(name=form("name"), color=form("color") if form("color") in CLASS_COLORS else CLASS_COLORS[n % 8],
                         sort=n, nap_interval=form_int("nap_interval", 10) or 10)
        flash("追加しました。")
    go("/admin/classes")


@app.post("/admin/classes/<cid:int>")
@admin_required
def class_update(cid):
    r = Classroom.get_or_none(Classroom.id == cid) or abort(404)
    if form("action") == "delete":
        if Child.select().where(Child.classroom == r).exists():
            r.is_active = False
            r.save()
            flash("%sには記録があるため、削除せず非表示にしました。" % r.name)
        else:
            r.delete_instance(recursive=True)
            flash("削除しました。")
        go("/admin/classes")
    r.name = form("name") or r.name
    r.color = form("color") if form("color") in CLASS_COLORS else r.color
    r.sort = form_int("sort", r.sort)
    r.nap_interval = form_int("nap_interval", r.nap_interval) or r.nap_interval
    r.is_active = form_bool("is_active")
    r.save()
    flash("保存しました。")
    go("/admin/classes")


# ---------------------------------------------------------------- アカウント
@app.get("/admin/users")
@admin_required
def users():
    role = query("role") or "staff"
    q = User.select()
    if role == "staff":
        q = q.where(User.role.in_(["admin", "staff"]))
    else:
        q = q.where(User.role == "guardian")
    kw = query("q")
    if kw:
        q = q.where(User.name.contains(kw) | User.login_id.contains(kw) | User.email.contains(kw))
    items = list(q.order_by(User.is_active.desc(), User.role, User.name).limit(500))
    sc = {}
    for x in StaffClass.select(StaffClass, Classroom).join(Classroom):
        sc.setdefault(x.user_id, []).append(x.classroom)
    return render("admin/users.html", title="アカウント", items=items, role=role, sc=sc, kw=kw)


@app.get("/admin/users/new")
@admin_required
def user_new():
    return render("admin/user_form.html", title="職員を追加", u=None, classes=classrooms(), mine=[])


@app.get("/admin/users/<uid:int>")
@admin_required
def user_edit(uid):
    u = User.get_or_none(User.id == uid) or abort(404)
    mine = [x.classroom_id for x in StaffClass.select().where(StaffClass.user == u)]
    from ..models import GuardianChild
    kids = [g.child for g in GuardianChild.select().where(GuardianChild.user == u)] if u.is_guardian else []
    return render("admin/user_form.html", title=u.name, u=u, classes=classrooms(), mine=mine, kids=kids)


@app.post("/admin/users/new")
@app.post("/admin/users/<uid:int>")
@admin_required
def user_save(uid=None):
    u = User.get_or_none(User.id == uid) if uid else None
    if uid and not u:
        abort(404)
    me = current_user()
    login_id = form("login_id")
    if not form("name") or len(login_id) < 3:
        flash("名前と3文字以上のログインIDを入力してください。", "error")
        go("/admin/users/%d" % uid if uid else "/admin/users/new")
    dup = User.select().where(User.login_id == login_id)
    if u:
        dup = dup.where(User.id != u.id)
    if dup.exists():
        flash("そのログインIDはすでに使われています。", "error")
        go("/admin/users/%d" % uid if uid else "/admin/users/new")
    if form("email") and not valid_email(form("email")):
        flash("メールアドレスの形式が正しくありません。", "error")
        go("/admin/users/%d" % uid if uid else "/admin/users/new")
    temp = None
    with db.atomic():
        if not u:
            temp = random_code(10)
            u = User(password_hash=hash_password(temp), must_change_password=True)
        u.name, u.login_id, u.email, u.phone = form("name"), login_id, form("email"), form("phone")
        if not u.is_guardian or not uid:
            role = form("role") if form("role") in ("admin", "staff") else "staff"
            if u.id == me.id and role != "admin":
                role = "admin"  # 自分の管理者権限は外せない
            u.role = role
        if u.id != me.id:
            u.is_active = form_bool("is_active") if uid else True
        u.save()
        if u.is_staff:
            StaffClass.delete().where(StaffClass.user == u).execute()
            for cid in form_list("classes"):
                if cid.isdigit():
                    StaffClass.create(user=u, classroom=int(cid))
    audit("user_save", u.login_id)
    if temp:
        flash("作成しました。ID: %s ／ 仮パスワード: %s（初回ログインで変更してもらいます）" % (u.login_id, temp))
    else:
        flash("保存しました。")
    go("/admin/users/%d" % u.id)


@app.post("/admin/users/<uid:int>/reset")
@admin_required
def user_reset(uid):
    u = User.get_or_none(User.id == uid) or abort(404)
    if CFG.DEMO_MODE:
        flash("デモではパスワードをリセットできません。", "info")
        go("/admin/users/%d" % uid)
    temp = random_code(10)
    u.password_hash = hash_password(temp)
    u.must_change_password = True
    u.save()
    from ..models import Session
    Session.delete().where(Session.user == u).execute()
    audit("password_reset", u.login_id)
    flash("仮パスワードを発行しました：%s（本人に伝えてください。次回ログイン時に変更を求めます）" % temp)
    go("/admin/users/%d" % uid)


@app.post("/admin/users/<uid:int>/delete")
@admin_required
def user_delete(uid):
    u = User.get_or_none(User.id == uid) or abort(404)
    if u.id == current_user().id:
        flash("自分のアカウントは削除できません。", "error")
        go("/admin/users/%d" % uid)
    audit("user_delete", u.login_id)
    role = "guardian" if u.is_guardian else "staff"
    from ..models import Message, Thread
    from .announcements import delete_attachments
    with db.atomic():
        if u.is_guardian:  # 保護者とのメッセージ（添付ファイルを含む）も消す
            msgs = Message.select(Message.id).join(Thread).where(Thread.guardian == u)
            delete_attachments("message", [m.id for m in msgs])
            Thread.delete().where(Thread.guardian == u).execute()
        u.delete_instance(recursive=True)
    flash("削除しました。")
    go("/admin/users", role=role)


# ---------------------------------------------------------------- 設定
@app.get("/admin/settings")
@admin_required
def settings_page():
    import peewee
    import bottle
    import jinja2
    info = {
        "runtime": runtime_mode(),
        "python": sys.version.split()[0],
        "platform": "（デモでは非表示）" if CFG.DEMO_MODE else platform.platform(),
        "bottle": bottle.__version__, "peewee": peewee.__version__, "jinja2": jinja2.__version__,
        "pillow": images.HAS_PIL,
        "smtp": mailer.smtp_ready(),
        # 公開デモではサーバ内部の情報を見せない
        "data_dir": "（デモでは非表示）" if CFG.DEMO_MODE else CFG.DATA_DIR,
        "db_size": _size(os.path.join(CFG.DATA_DIR, "hoicco.sqlite3")),
        "uploads_size": _dir_size(os.path.join(CFG.DATA_DIR, "uploads")),
        "secret_generated": CFG.get("SECRET_KEY_GENERATED"),
        "config_found": CFG.get("CONFIG_FOUND"),
        "base_url": CFG.BASE_URL,
        "version": __version__,
        "https": is_https(),
    }
    return render("admin/settings.html", title="設定", types=terms.FACILITY_TYPES, modules=terms.MODULES, info=info)


@app.post("/admin/settings")
@admin_required
def settings_save():
    for key in ("facility_name", "phone", "address", "open_hours", "absence_deadline", "photo_note", "director_label"):
        save_setting(key, form(key))
    if form("facility_type") in terms.FACILITY_TYPES:
        old = settings()["facility_type"]
        save_setting("facility_type", form("facility_type"))
        if form("facility_type") != old and form_bool("reset_modules"):
            save_setting("modules", "")
            audit("settings", "facility_type", form("facility_type"))
            flash("施設タイプを変更し、使う機能をそのタイプの標準にしました。")
            go("/admin/settings")
    if form("accent") in ("teal", "indigo", "forest", "rose", "sun"):
        save_setting("accent", form("accent"))
    mods = [m for m in form_list("modules") if m in terms.MODULES]
    save_setting("modules", json.dumps(mods))
    audit("settings")
    flash("保存しました。")
    go("/admin/settings")


def _size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def _dir_size(p):
    total = 0
    for root, _, files in os.walk(p):
        for f in files:
            total += _size(os.path.join(root, f))
    return total


# ---------------------------------------------------------------- システム
@app.get("/admin/system/mail")
@admin_required
def mail_log():
    items = list(MailQueue.select().order_by(MailQueue.id.desc()).limit(200))
    pending = MailQueue.select().where(MailQueue.sent_at.is_null(), MailQueue.skipped == False, MailQueue.tries < 3).count()  # noqa: E712
    return render("admin/mail.html", title="メール送信履歴", items=items, pending=pending, ready=mailer.smtp_ready())


@app.post("/admin/system/mail/flush")
@admin_required
def mail_flush():
    n = mailer.flush(50)
    flash("%d通送信しました。" % n)
    go("/admin/system/mail")


@app.post("/admin/system/mail/test")
@admin_required
def mail_test():
    u = current_user()
    if not u.email:
        flash("アカウントにメールアドレスを登録してください。", "error")
        go("/admin/system/mail")
    mailer.queue(u.email, "【Hoicco】テストメール", "これはテストメールです。届いていれば送信設定は正しく動いています。")
    n = mailer.flush(5)
    flash("テストメールを%s。" % ("送信しました" if n else "送信できませんでした（下の履歴のエラーを確認してください）"))
    go("/admin/system/mail")


@app.get("/admin/system/logs")
@admin_required
def audit_log():
    items = list(AuditLog.select().order_by(AuditLog.id.desc()).limit(300))
    # 公開デモでは、ほかの見学者のIPアドレスを見せない
    return render("admin/logs.html", title="操作ログ", items=items, hide_ip=CFG.DEMO_MODE)


@app.get("/admin/system/backup")
@admin_required
def backup():
    """SQLite のオンラインバックアップ（書き込み中でも整合性のあるコピー）"""
    if CFG.DEMO_MODE:
        flash("デモではデータベースをダウンロードできません。", "info")
        go("/admin/settings")
    src = os.path.join(CFG.DATA_DIR, "hoicco.sqlite3")
    fd, tmp = tempfile.mkstemp(suffix=".sqlite3")
    os.close(fd)
    s = sqlite3.connect(src)
    d = sqlite3.connect(tmp)
    with d:
        s.backup(d)
    s.close()
    d.close()
    audit("backup")
    response.content_type = "application/octet-stream"
    response.set_header("Content-Disposition", "attachment; filename=hoicco-%s.sqlite3" % now().strftime("%Y%m%d-%H%M"))
    with open(tmp, "rb") as f:
        data = f.read()
    os.remove(tmp)
    return data

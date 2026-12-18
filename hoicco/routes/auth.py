# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""ログイン・初期設定・招待コード登録・アカウント・パスワード再設定"""
import datetime
import hmac
import secrets

from bottle import abort, request

from .. import mailer, terms
from ..core import (CFG, T, app, audit, check_password, clear_attempts, client_ip, current_user, end_sessions,
                    flash, form, form_bool, go, hash_password, login_required, login_user, logout_user, query,
                    record_attempt, render, safe_next, save_setting, settings, token_hash,
                    too_many_attempts, valid_email)
from ..models import GuardianChild, InviteCode, PasswordReset, Session, User, db, now

# 存在しないIDでも同じだけ時間をかけ、IDの有無を応答時間から推測されにくくする
_DUMMY_HASH = hash_password(secrets.token_hex(8))


def find_login_user(login_id, pw):
    """ログインID（またはメールアドレス）とパスワードが一致する有効なユーザー"""
    if not login_id:
        check_password(pw, _DUMMY_HASH)
        return None
    by_id = User.get_or_none(User.login_id == login_id, User.is_active == True)  # noqa: E712
    if by_id:
        return by_id if check_password(pw, by_id.password_hash) else None
    # メールアドレスは重複しうるので、候補すべてでパスワードを確かめる
    cands = list(User.select().where(User.email == login_id, User.is_active == True).limit(5))  # noqa: E712
    if not cands:
        check_password(pw, _DUMMY_HASH)
    for u in cands:
        if check_password(pw, u.password_hash):
            return u
    return None


@app.get("/login")
def login_form():
    if current_user():
        go("/")
    demo_users = []
    if CFG.DEMO_MODE:
        from .. import demo
        demo_users = demo.quick_logins()
    return render("auth/login.html", title="ログイン", next=safe_next(query("next")), demo_users=demo_users,
                  can_reset=reset_available())


@app.post("/login")
def login_post():
    login_id = form("login_id")[:254]
    pw = request.forms.getunicode("password") or ""
    key = "login:" + client_ip()
    acct_key = "login-id:" + login_id.lower()
    nxt = safe_next(form("next"))
    # IPごと（8回/15分）とアカウントごと（20回/15分。複数IPからの総当たり対策）に制限
    if too_many_attempts(key) or (login_id and too_many_attempts(acct_key, limit=20)):
        flash("ログインの失敗が続いたため、しばらく受け付けを止めています。15分ほど待ってからお試しください。", "error")
        go("/login")
    user = find_login_user(login_id, pw)
    if not user:
        record_attempt(key)
        if login_id:
            record_attempt(acct_key)
        flash("IDまたはパスワードが違います。", "error")
        go("/login", next=nxt or None)
    clear_attempts(key)
    login_user(user)
    audit("login", user.login_id)
    go(nxt or "/")


@app.post("/logout")
def logout():
    logout_user()
    go("/login")


# ---------------------------------------------------------------- 初期設定（管理者がいないとき）
@app.get("/setup")
def setup_form():
    if User.select().where(User.role == "admin").exists():
        go("/login")
    return render("auth/setup.html", title="はじめての設定", types=terms.FACILITY_TYPES, need_key=bool(CFG.SETUP_KEY))


@app.post("/setup")
def setup_post():
    if User.select().where(User.role == "admin").exists():
        go("/login")
    if CFG.SETUP_KEY:
        key = "setup:" + client_ip()
        if too_many_attempts(key, limit=10):
            flash("試行回数が多すぎます。しばらくしてからお試しください。", "error")
            go("/setup")
        if not hmac.compare_digest(form("setup_key").encode("utf-8"), str(CFG.SETUP_KEY).encode("utf-8")):
            record_attempt(key)
            flash("設定用の合言葉（config.py の SETUP_KEY）が違います。", "error")
            go("/setup")
    name = form("facility_name")
    ftype = form("facility_type")
    login_id = form("login_id")
    pw = request.forms.getunicode("password") or ""
    errors = []
    if not name:
        errors.append("施設名を入力してください。")
    if ftype not in terms.FACILITY_TYPES:
        errors.append("施設のタイプを選んでください。")
    if len(login_id) < 3:
        errors.append("ログインIDは3文字以上にしてください。")
    if len(pw) < 8:
        errors.append("パスワードは8文字以上にしてください。")
    if form("email") and not valid_email(form("email")):
        errors.append("メールアドレスの形式が正しくありません。")
    if errors:
        for e in errors:
            flash(e, "error")
        go("/setup")
    with db.atomic():
        save_setting("facility_name", name)
        save_setting("facility_type", ftype)
        u = User.create(login_id=login_id, password_hash=hash_password(pw), name=form("admin_name") or "管理者",
                        role="admin", email=form("email"))
        if form_bool("sample_classes"):
            from ..models import Classroom
            from ..core import CLASS_COLORS
            for i, cname in enumerate(terms.facility(ftype)["sample_groups"]):
                Classroom.create(name=cname, color=CLASS_COLORS[i % len(CLASS_COLORS)], sort=i,
                                 nap_interval=5 if "0歳" in cname else 10)
    login_user(u)
    audit("setup", name)
    flash("初期設定が終わりました。まずは%sと%sを登録しましょう。" % (terms.facility(ftype)["group"], terms.facility(ftype)["member"]))
    go("/")


# ---------------------------------------------------------------- 招待コードで保護者登録
@app.get("/register")
def register_form():
    return render("auth/register.html", title="保護者の登録", code=query("code"))


@app.post("/register")
def register_post():
    code = form("code").upper().replace("-", "").replace(" ", "")
    key = "invite:" + client_ip()
    if too_many_attempts(key, limit=10):
        flash("試行回数が多すぎます。しばらくしてからお試しください。", "error")
        go("/register")
    inv = InviteCode.get_or_none(InviteCode.code == code)
    if not inv or inv.used_at or inv.expires_at < now() or not inv.child.is_active:
        record_attempt(key)
        flash("招待コードが見つからないか、有効期限が切れています。%sにお問い合わせください。" % settings()["facility_name"], "error")
        go("/register", code=code)
    user = current_user()
    if user and not user.is_guardian:
        flash("職員のアカウントでログイン中です。ログアウトしてから登録してください。", "error")
        go("/register", code=code)
    if user and user.is_guardian:
        # ログイン中の保護者：きょうだいの追加
        with db.atomic():
            GuardianChild.get_or_create(user=user, child=inv.child, defaults={"relation": inv.relation})
            inv.used_by, inv.used_at = user, now()
            inv.save()
        audit("register_sibling", user.login_id, inv.child.name)
        flash("%sさんを追加しました。" % inv.child.name)
        go("/")
    name = form("name")
    login_id = form("login_id")
    pw = request.forms.getunicode("password") or ""
    errors = []
    if not name:
        errors.append("お名前を入力してください。")
    if len(login_id) < 4:
        errors.append("ログインIDは4文字以上にしてください。")
    elif User.select().where(User.login_id == login_id).exists():
        errors.append("そのログインIDはすでに使われています。別のIDにしてください。")
    if len(pw) < 8:
        errors.append("パスワードは8文字以上にしてください。")
    if form("email") and not valid_email(form("email")):
        errors.append("メールアドレスの形式が正しくありません。")
    if errors:
        for e in errors:
            flash(e, "error")
        go("/register", code=code)
    with db.atomic():
        u = User.create(login_id=login_id, password_hash=hash_password(pw), name=name, role="guardian",
                        email=form("email"), phone=form("phone"))
        GuardianChild.create(user=u, child=inv.child, relation=form("relation") or inv.relation)
        inv.used_by, inv.used_at = u, now()
        inv.save()
    login_user(u)
    audit("register", u.login_id, inv.child.name)
    flash("登録が完了しました。")
    go("/")


# ---------------------------------------------------------------- アカウント
@app.get("/account")
@login_required()
def account():
    u = current_user()
    sessions = Session.select().where(Session.user == u, Session.expires_at > now()).count()
    return render("auth/account.html", title="アカウント", session_count=sessions)


@app.post("/account")
@login_required()
def account_post():
    u = current_user()
    if form("email") and not valid_email(form("email")):
        flash("メールアドレスの形式が正しくありません。", "error")
        go("/account")
    u.name = form("name") or u.name
    u.email = form("email")
    u.phone = form("phone")
    u.notify_email = form_bool("notify_email")
    u.notify_checkin = form_bool("notify_checkin")
    u.notify_items = form_bool("notify_items")
    u.save()
    flash("保存しました。")
    go("/account")


@app.get("/account/password")
@login_required()
def password_form():
    return render("auth/password.html", title="パスワードの変更")


@app.post("/account/password")
@login_required()
def password_post():
    u = current_user()
    if CFG.DEMO_MODE:
        flash("デモではパスワードを変更できません。", "info")
        go("/account")
    cur = request.forms.getunicode("current") or ""
    new = request.forms.getunicode("new") or ""
    if not u.must_change_password and not check_password(cur, u.password_hash):
        flash("今のパスワードが違います。", "error")
        go("/account/password")
    if len(new) < 8:
        flash("新しいパスワードは8文字以上にしてください。", "error")
        go("/account/password")
    if new != (request.forms.getunicode("new2") or ""):
        flash("確認用のパスワードが一致しません。", "error")
        go("/account/password")
    u.password_hash = hash_password(new)
    u.must_change_password = False
    u.save()
    end_sessions(u, keep_current=True)  # ほかの端末のログインは無効にする
    audit("password_change", u.login_id)
    flash("パスワードを変更しました。ほかの端末ではログインし直しが必要です。")
    go("/")


@app.post("/account/logout-all")
@login_required()
def logout_all():
    u = current_user()
    end_sessions(u, keep_current=True)
    audit("logout_all", u.login_id)
    flash("ほかの端末からログアウトしました。")
    go("/account")


# ---------------------------------------------------------------- パスワードを忘れたとき（メール）
RESET_HOURS = 1


@app.get("/password/forgot")
def forgot_form():
    return render("auth/forgot.html", title="パスワードの再設定", can_mail=reset_available())


@app.post("/password/forgot")
def forgot_post():
    addr = form("email")[:254]
    key = "forgot:" + client_ip()
    if too_many_attempts(key, limit=5, minutes=60):
        flash("しばらく時間をおいてからお試しください。", "error")
        go("/password/forgot")
    record_attempt(key)
    if reset_available() and valid_email(addr):
        # 同じアドレスのアカウントが複数あれば、それぞれに送る（本文にIDも書く）
        for u in User.select().where(User.email == addr, User.is_active == True).limit(5):  # noqa: E712
            ukey = "forgot-user:%d" % u.id
            if too_many_attempts(ukey, limit=3, minutes=60):
                continue
            record_attempt(ukey)
            token = secrets.token_urlsafe(32)
            PasswordReset.create(token_hash=token_hash(token), user=u,
                                 expires_at=now() + datetime.timedelta(hours=RESET_HOURS))
            body = ("%s さん（ログインID: %s）\n\n"
                    "パスワードの再設定を受け付けました。%d時間以内に次のURLを開いて、新しいパスワードを設定してください。\n\n"
                    "%s\n\n"
                    "心当たりがない場合は、このメールを破棄してください。パスワードは変わりません。"
                    % (u.name, u.login_id, RESET_HOURS, _reset_link(token)))
            mailer.queue(u.email, "【%s】パスワードの再設定" % settings()["facility_name"], body)
            audit("password_reset_request", u.login_id)
    # アドレスが登録されているかどうかは画面に出さない
    flash("登録されているメールアドレスであれば、再設定の案内を送りました。届かない場合は%sにご連絡ください。"
          % T()["facility"], "info")
    go("/login")


def reset_available():
    """メール送信の設定と BASE_URL があるときだけ使える。
    BASE_URL なしでリクエストの Host からURLを作ると、偽の Host で罠のURLを送らせる攻撃が成り立つため。"""
    return mailer.smtp_ready() and bool(CFG.BASE_URL)


def _reset_link(token):
    return CFG.BASE_URL.rstrip("/") + "/password/reset/" + token


def _valid_reset(token):
    r = PasswordReset.get_or_none(PasswordReset.token_hash == token_hash(token or ""))
    if not r or r.used_at or r.expires_at < now() or not r.user.is_active:
        return None
    return r


@app.get("/password/reset/<token>")
def reset_form(token):
    if not _valid_reset(token):
        flash("再設定のURLが無効か、有効期限が切れています。もう一度お手続きください。", "error")
        go("/password/forgot")
    return render("auth/reset.html", title="新しいパスワード", token=token)


@app.post("/password/reset/<token>")
def reset_post(token):
    r = _valid_reset(token)
    if not r or CFG.DEMO_MODE:
        flash("再設定のURLが無効か、有効期限が切れています。もう一度お手続きください。", "error")
        go("/password/forgot")
    new = request.forms.getunicode("new") or ""
    if len(new) < 8:
        flash("新しいパスワードは8文字以上にしてください。", "error")
        go("/password/reset/" + token)
    if new != (request.forms.getunicode("new2") or ""):
        flash("確認用のパスワードが一致しません。", "error")
        go("/password/reset/" + token)
    u = r.user
    with db.atomic():
        u.password_hash = hash_password(new)
        u.must_change_password = False
        u.save()
        PasswordReset.update(used_at=now()).where(PasswordReset.user == u, PasswordReset.used_at.is_null()).execute()
        Session.delete().where(Session.user == u).execute()
    audit("password_reset_done", u.login_id)
    flash("パスワードを変更しました。新しいパスワードでログインしてください。")
    go("/login")


# ---------------------------------------------------------------- デモ
@app.post("/demo/login")
def demo_login():
    if not CFG.DEMO_MODE:
        abort(404)
    u = User.get_or_none(User.login_id == form("login_id"), User.is_active == True)  # noqa: E712
    if u:
        login_user(u)
    go("/")


@app.post("/demo/switch")
def demo_switch():
    if not CFG.DEMO_MODE:
        abort(404)
    from .. import demo
    login_id = demo.ROLE_LOGINS.get(form("as"))
    u = User.get_or_none(User.login_id == login_id) if login_id else None
    if u:
        logout_user()
        login_user(u)
    go("/")

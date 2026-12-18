# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""アプリ本体・共通処理（認証、CSRF、テンプレート、URL、設定、アップロード、ログ）"""
import datetime
import functools
import hashlib
import hmac
import json
import mimetypes
import os
import secrets
import uuid

import bottle
from bottle import Bottle, HTTPResponse, abort, request, response
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

from . import __version__
from . import terms
from .config import ROOT_DIR, load_config
from .models import (AuditLog, Child, Classroom, GuardianChild, LoginAttempt, Session, Setting,
                     StaffClass, User, now, today)

CFG = load_config()
app = Bottle()
bottle.BaseRequest.MEMFILE_MAX = 1024 * 1024  # フォーム本文（ファイル以外）1MB

VIEWS_DIR = os.path.join(ROOT_DIR, "views")
STATIC_DIR = os.path.join(ROOT_DIR, "static")
UPLOAD_DIR = os.path.join(CFG.DATA_DIR, "uploads")

WEEKDAYS = "月火水木金土日"

# ---------------------------------------------------------------- 実行環境
def runtime_mode():
    """CGI / WSGI のどちらで動いているか"""
    env = request.environ
    if env.get("hoicco.runtime"):
        return env["hoicco.runtime"]
    if env.get("GATEWAY_INTERFACE", "").startswith("CGI"):
        return "CGI"
    return "WSGI"


def is_cgi():
    return runtime_mode() == "CGI"


# ---------------------------------------------------------------- 設定（DB）
SETTING_DEFAULTS = {
    "facility_name": "ひまわり保育園",
    "facility_type": "hoikuen",
    "modules": "",          # JSON配列。空なら施設タイプの既定
    "phone": "",
    "address": "",
    "open_hours": "7:00〜19:00",
    "accent": "teal",
    "absence_deadline": "9:00",  # 欠席連絡の受付目安（表示用）
    "photo_note": "代金は園の窓口でお支払いください。",
    "director_label": "園長",
}


def settings():
    cache = request.environ.get("hoicco.settings") if _in_request() else None
    if cache is not None:
        return cache
    s = dict(SETTING_DEFAULTS)
    for row in Setting.select():
        s[row.key] = row.value
    try:
        mods = json.loads(s["modules"]) if s["modules"] else None
    except ValueError:
        mods = None
    fac = terms.facility(s["facility_type"])
    s["module_list"] = mods if mods is not None else list(fac["modules"])
    if _in_request():
        request.environ["hoicco.settings"] = s
    return s


def save_setting(key, value):
    Setting.insert(key=key, value=value).on_conflict_replace().execute()
    if _in_request():
        request.environ.pop("hoicco.settings", None)


def T():
    """施設タイプに応じた用語辞書"""
    return terms.facility(settings()["facility_type"])


def has_module(name):
    return name in settings()["module_list"]


def _in_request():
    try:
        return bool(request.environ)
    except (AttributeError, RuntimeError):
        return False


# ---------------------------------------------------------------- URL
def script_root():
    return request.script_name.rstrip("/")


def url(path="/", **query):
    from urllib.parse import urlencode
    u = script_root() + path
    q = {k: v for k, v in query.items() if v is not None and v != ""}
    if q:
        u += "?" + urlencode(q)
    return u


def static_url(path):
    full = os.path.join(STATIC_DIR, path)
    try:
        v = int(os.path.getmtime(full))
    except OSError:
        v = 0
    return "%s/static/%s?v=%d" % (script_root(), path, v)


def absolute_url(path):
    if not CFG.BASE_URL:
        return ""
    return CFG.BASE_URL.rstrip("/") + path


def go(path, **query):
    """POST後のリダイレクトは 303（HTTP/1.0 の wsgiref でも GET で遷移させる）"""
    target = path if path.startswith("http") else url(path, **query)
    res = response.copy(cls=HTTPResponse)  # set_cookie 済みのクッキーを引き継ぐ
    res.status = 303
    res.body = ""
    res.set_header("Location", target)
    raise res


def current_path():
    qs = request.query_string
    return request.path + ("?" + qs if qs else "")


def safe_next(nxt):
    """リダイレクト先として安全な、同一サイト内のパスだけを返す（オープンリダイレクト対策）"""
    nxt = (nxt or "").strip()
    if not nxt.startswith("/") or nxt.startswith("//") or "\\" in nxt or any(ord(ch) < 32 for ch in nxt):
        return ""
    return nxt


def back(default="/"):
    """フォームの next（同一サイト内のパスのみ）に戻る"""
    nxt = safe_next(form("next") or query("next"))
    go(nxt or default)


# ---------------------------------------------------------------- フォーム
def form(name, default=""):
    v = request.forms.getunicode(name)
    if v is None:
        return default
    return v.strip()


def form_list(name):
    return [v.strip() for v in request.forms.decode().getall(name)]


def form_int(name, default=None):
    try:
        return int(form(name))
    except (TypeError, ValueError):
        return default


def form_float(name):
    try:
        return float(form(name).replace(",", "."))
    except (TypeError, ValueError):
        return None


def form_bool(name):
    return form(name) in ("1", "on", "true", "yes")


def parse_date(s, default=None):
    if not s:
        return default
    try:
        return datetime.datetime.strptime(s.strip(), "%Y-%m-%d").date()
    except ValueError:
        return default


def parse_datetime(s, default=None):
    if not s:
        return default
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.datetime.strptime(s.strip(), fmt)
        except ValueError:
            pass
    return default


def query(name, default=""):
    v = request.query.getunicode(name)
    return v if v is not None else default


def query_date(name="date"):
    return parse_date(query(name), today())


# ---------------------------------------------------------------- パスワード
def hash_password(pw):
    salt = secrets.token_hex(16)
    n = 120000
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt.encode(), n).hex()
    return "pbkdf2_sha256$%d$%s$%s" % (n, salt, h)


def check_password(pw, stored):
    try:
        algo, n, salt, h = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt.encode(), int(n)).hex()
        return hmac.compare_digest(calc, h)
    except (ValueError, AttributeError):
        return False


def token_hash(token):
    return hashlib.sha256((CFG.SECRET_KEY + ":" + token).encode()).hexdigest()


def random_code(n=8):
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 紛らわしい文字を除外
    return "".join(secrets.choice(alphabet) for _ in range(n))


# ---------------------------------------------------------------- セッション
SESSION_COOKIE = "hoicco_sid"
CSRF_COOKIE = "hoicco_csrf"


def cookie_path():
    return script_root() + "/" if script_root() else "/"


def is_https():
    env = request.environ
    if CFG.TRUST_PROXY and env.get("HTTP_X_FORWARDED_PROTO", "").split(",")[0].strip().lower() == "https":
        return True
    return request.urlparts.scheme == "https" or env.get("HTTPS") in ("on", "1")


def client_ip():
    if CFG.TRUST_PROXY:
        xff = request.environ.get("HTTP_X_FORWARDED_FOR", "")
        if xff:
            # 末尾は信頼できるプロキシが付けた値。先頭は利用者が偽装できるので使わない
            return xff.split(",")[-1].strip()
    return request.environ.get("REMOTE_ADDR", "")


def login_user(user):
    token = secrets.token_urlsafe(32)
    Session.create(token_hash=token_hash(token), user=user,
                   expires_at=now() + datetime.timedelta(days=CFG.SESSION_DAYS),
                   ip=client_ip()[:64], user_agent=request.environ.get("HTTP_USER_AGENT", "")[:250])
    response.set_cookie(SESSION_COOKIE, token, path=cookie_path(), httponly=True,
                        secure=is_https(), samesite="lax", max_age=CFG.SESSION_DAYS * 86400)
    user.last_login_at = now()
    user.save()
    request.environ["hoicco.user"] = user


def end_sessions(user, keep_current=False):
    """そのユーザーのセッションを削除（パスワード変更時・全端末ログアウト）"""
    q = Session.delete().where(Session.user == user)
    tok = request.get_cookie(SESSION_COOKIE) if keep_current and _in_request() else None
    if tok:
        q = q.where(Session.token_hash != token_hash(tok))
    q.execute()


def logout_user():
    tok = request.get_cookie(SESSION_COOKIE)
    if tok:
        Session.delete().where(Session.token_hash == token_hash(tok)).execute()
    response.delete_cookie(SESSION_COOKIE, path=cookie_path())


def current_user():
    env = request.environ
    if "hoicco.user" in env:
        return env["hoicco.user"]
    user = None
    tok = request.get_cookie(SESSION_COOKIE)
    if tok:
        s = (Session.select(Session, User).join(User)
             .where(Session.token_hash == token_hash(tok), Session.expires_at > now()).first())
        if s and s.user.is_active:
            user = s.user
    env["hoicco.user"] = user
    return user


def csrf_token():
    env = request.environ
    if "hoicco.csrf" in env:
        return env["hoicco.csrf"]
    tok = request.get_cookie(CSRF_COOKIE)
    if not tok or len(tok) < 20:
        tok = secrets.token_urlsafe(24)
        response.set_cookie(CSRF_COOKIE, tok, path=cookie_path(), httponly=True,
                            secure=is_https(), samesite="lax")
    env["hoicco.csrf"] = tok
    return tok


def csrf_input():
    return Markup('<input type="hidden" name="_csrf" value="%s">' % escape(csrf_token()))


def check_csrf():
    sent = request.forms.get("_csrf") or request.get_header("X-CSRF-Token") or ""
    cookie = request.get_cookie(CSRF_COOKIE) or ""
    if not cookie or not hmac.compare_digest(sent, cookie):
        abort(403, "画面の有効期限が切れました。ページを再読み込みしてからもう一度操作してください。")


# ---------------------------------------------------------------- 権限
def login_required(*roles):
    """@login_required() で全ログインユーザー、@login_required('admin','staff') で役割を限定"""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            u = current_user()
            if not u:
                go("/login", next=current_path() if request.method == "GET" else None)
            if roles and u.role not in roles:
                abort(403, "この画面を開く権限がありません。")
            if u.must_change_password and request.path not in ("/account/password", "/logout") and not CFG.DEMO_MODE:
                go("/account/password")
            return fn(*a, **kw)
        return wrapper
    return deco


staff_required = login_required("admin", "staff")
admin_required = login_required("admin")
guardian_required = login_required("guardian")


def module_required(name):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            if not has_module(name):
                abort(404, "この機能は使われていません（設定で有効にできます）。")
            return fn(*a, **kw)
        return wrapper
    return deco


def my_children(user=None):
    """保護者：自分の子ども / 職員：担当クラスの子ども（担当なしなら全員）"""
    user = user or current_user()
    if not user:
        return []
    if user.is_guardian:
        return list(Child.select().join(GuardianChild).where(
            GuardianChild.user == user, Child.is_active == True).order_by(Child.birthday))  # noqa: E712
    cids = my_class_ids(user)
    q = Child.select().where(Child.is_active == True)  # noqa: E712
    if cids:
        q = q.where(Child.classroom.in_(cids))
    return list(q.order_by(Child.kana))


def my_class_ids(user=None):
    user = user or current_user()
    return [sc.classroom_id for sc in StaffClass.select().where(StaffClass.user == user)]


def can_access_child(child, user=None):
    user = user or current_user()
    if not user or not child:
        return False
    if user.is_staff:
        return True
    return GuardianChild.select().where(GuardianChild.user == user, GuardianChild.child == child).exists()


def get_child_or_404(child_id):
    c = Child.get_or_none(Child.id == child_id)
    if not c or not can_access_child(c):
        abort(404, "見つかりません。")
    return c


def guardians_of(children):
    ids = [c.id if hasattr(c, "id") else c for c in children]
    if not ids:
        return []
    return list(User.select().join(GuardianChild).where(
        GuardianChild.child.in_(ids), User.is_active == True).distinct())  # noqa: E712


def active_child():
    """保護者画面で選択中の子ども（?child= かクッキー）"""
    kids = my_children()
    if not kids:
        return None
    want = query("child") or request.get_cookie("hoicco_child")
    for k in kids:
        if str(k.id) == str(want):
            if query("child"):
                response.set_cookie("hoicco_child", str(k.id), path=cookie_path(), samesite="lax")
            return k
    return kids[0]


# ---------------------------------------------------------------- フラッシュ
def flash(msg, kind="ok"):
    data = request.environ.setdefault("hoicco.flash_out", [])
    data.append([kind, msg])
    response.set_cookie("hoicco_flash", json.dumps(data, ensure_ascii=False).encode("utf-8").hex(),
                        path=cookie_path(), samesite="lax")


def pop_flashes():
    raw = request.get_cookie("hoicco_flash")
    if not raw:
        return []
    response.delete_cookie("hoicco_flash", path=cookie_path())
    try:
        return json.loads(bytes.fromhex(raw).decode("utf-8"))
    except ValueError:
        return []


# ---------------------------------------------------------------- 監査ログ
def audit(action, target="", detail=""):
    u = current_user() if _in_request() else None
    AuditLog.create(user=u, action=action, target=str(target)[:250], detail=detail,
                    ip=client_ip()[:64] if _in_request() else "")


# ---------------------------------------------------------------- 日付表示
def fmt_date(d, with_weekday=True):
    if not d:
        return ""
    if isinstance(d, str):
        d = parse_date(d[:10])
        if not d:
            return ""
    s = "%d月%d日" % (d.month, d.day)
    if with_weekday:
        s += "（%s）" % WEEKDAYS[d.weekday()]
    return s


def fmt_date_full(d):
    if not d:
        return ""
    return "%d年%s" % (d.year, fmt_date(d))


def fmt_time(dt):
    if not dt:
        return ""
    if isinstance(dt, str):
        return dt[11:16] if len(dt) >= 16 else dt
    return dt.strftime("%H:%M")


def fmt_datetime(dt):
    if not dt:
        return ""
    if isinstance(dt, str):
        dt = parse_datetime(dt[:16].replace(" ", "T")) or dt
        if isinstance(dt, str):
            return dt
    d = dt.date()
    if d == today():
        return "今日 " + dt.strftime("%H:%M")
    if d == today() - datetime.timedelta(days=1):
        return "昨日 " + dt.strftime("%H:%M")
    return fmt_date(d) + " " + dt.strftime("%H:%M")


def relative_day(d):
    if not d:
        return ""
    diff = (d - today()).days
    return {0: "今日", 1: "明日", 2: "あさって", -1: "昨日"}.get(diff, "")


def nl2br(text):
    if not text:
        return ""
    return Markup("<br>".join(escape(text).split("\n")))


def linkify(text):
    import re
    if not text:
        return ""
    esc = str(escape(text))
    esc = re.sub(r'(https?://[^\s<>"]+)', r'<a href="\1" target="_blank" rel="noopener">\1</a>', esc)
    return Markup(esc.replace("\n", "<br>"))


def csv_safe(v):
    """CSV（Excel）で式として解釈されないようにする（CSVインジェクション対策）"""
    if v is None:
        return ""
    if not isinstance(v, str):
        return v
    if v[:1] in ("=", "+", "-", "@", "\t", "\r", "|"):
        return "'" + v
    return v


def csv_row(writer, row):
    writer.writerow([csv_safe(v) for v in row])


def valid_email(addr):
    """ゆるいメールアドレス検査（改行・空白を含むものは拒否）"""
    import re
    return bool(addr) and len(addr) <= 254 and re.match(r"^[^@\s<>,;\"']+@[^@\s<>,;\"']+\.[^@\s<>,;\"']+$", addr) is not None


def yen(n):
    return "{:,}円".format(int(n or 0))


# ---------------------------------------------------------------- テンプレート
jinja = Environment(loader=FileSystemLoader(VIEWS_DIR), autoescape=select_autoescape(["html"]),
                    trim_blocks=True, lstrip_blocks=True)
jinja.filters.update(date=fmt_date, date_full=fmt_date_full, time=fmt_time, dt=fmt_datetime,
                     nl2br=nl2br, linkify=linkify, yen=yen, relday=relative_day)


def nav_badges():
    """ナビの未読・未対応件数"""
    from . import badges
    try:
        return badges.counts(current_user())
    except Exception:  # バッジ計算の失敗で画面を落とさない
        return {}


def render(name, **ctx):
    u = current_user()
    s = settings()
    base = dict(
        user=u, S=s, T=T(), CFG=CFG, url=url, static=static_url, csrf=csrf_input,
        has_module=has_module, today=today(), now=now(), flashes=pop_flashes(),
        demo=CFG.DEMO_MODE, runtime=runtime_mode(), version=__version__,
        path=request.path, weekdays=WEEKDAYS, terms=terms, query=query,
        csrf_value=csrf_token(), timedelta=datetime.timedelta,
        request_base="%s://%s" % (request.urlparts.scheme, request.urlparts.netloc),
    )
    if u:
        base["badges"] = nav_badges()
        if u.is_guardian:
            base.setdefault("kids", my_children(u))
    base.update(ctx)
    return jinja.get_template(name).render(**base)


def json_response(data, status=200):
    response.content_type = "application/json; charset=utf-8"
    response.status = status
    return json.dumps(data, ensure_ascii=False, default=str)


# ---------------------------------------------------------------- アップロード
ALLOWED_EXT = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".pdf",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv",
}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


def save_upload(upload, subdir="files", allowed=None):
    """FileUpload を data/uploads/<subdir>/ に保存し (保存名, 元ファイル名, サイズ, MIME) を返す"""
    allowed = allowed or ALLOWED_EXT
    raw_name = upload.raw_filename or upload.filename or "file"
    if isinstance(raw_name, bytes):
        raw_name = raw_name.decode("utf-8", "replace")
    try:
        raw_name = raw_name.encode("latin1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    raw_name = os.path.basename(raw_name.replace("\\", "/"))
    ext = os.path.splitext(raw_name)[1].lower()
    if ext not in allowed:
        raise ValueError("このファイル形式（%s）はアップロードできません。" % (ext or "拡張子なし"))
    folder = os.path.join(UPLOAD_DIR, subdir)
    os.makedirs(folder, exist_ok=True)
    stored = uuid.uuid4().hex + ext
    path = os.path.join(folder, stored)
    limit = CFG.MAX_UPLOAD_MB * 1024 * 1024
    size = 0
    with open(path, "wb") as out:
        upload.file.seek(0)
        while True:
            chunk = upload.file.read(65536)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                out.close()
                os.remove(path)
                raise ValueError("ファイルが大きすぎます（上限 %dMB）。" % CFG.MAX_UPLOAD_MB)
            out.write(chunk)
    if size == 0:
        os.remove(path)
        raise ValueError("空のファイルです。")
    mime = mimetypes.guess_type(raw_name)[0] or "application/octet-stream"
    return subdir + "/" + stored, raw_name, size, mime


def upload_path(stored):
    p = os.path.normpath(os.path.join(UPLOAD_DIR, stored))
    if not p.startswith(os.path.normpath(UPLOAD_DIR) + os.sep):
        abort(404)
    return p


def send_file(stored, filename=None, download=False, mime=None):
    from urllib.parse import quote
    p = upload_path(stored)
    if not os.path.exists(p):
        abort(404, "ファイルが見つかりません。")
    # Bottle 0.12 は "auto"、0.13 は True が自動判定の指定なので、自前で決めて渡す
    mime = mime or mimetypes.guess_type(p)[0] or "application/octet-stream"
    res = bottle.static_file(os.path.basename(p), root=os.path.dirname(p), mimetype=mime)
    if filename:
        disp = "attachment" if download else "inline"
        res.set_header("Content-Disposition", "%s; filename*=UTF-8''%s" % (disp, quote(filename)))
    res.set_header("Cache-Control", "private, max-age=3600")
    return res


def remove_upload(stored):
    if not stored:
        return
    try:
        os.remove(upload_path(stored))
    except OSError:
        pass


# ---------------------------------------------------------------- ログイン試行制限
def too_many_attempts(key, limit=8, minutes=15):
    since = now() - datetime.timedelta(minutes=minutes)
    return LoginAttempt.select().where(LoginAttempt.key == key, LoginAttempt.created_at > since).count() >= limit


def record_attempt(key):
    LoginAttempt.create(key=key)


def clear_attempts(key):
    LoginAttempt.delete().where(LoginAttempt.key == key).execute()


def classrooms():
    return list(Classroom.select().where(Classroom.is_active == True).order_by(Classroom.sort, Classroom.id))  # noqa: E712


CLASS_COLORS = ["sky", "peach", "leaf", "lemon", "lilac", "coral", "mint", "sand"]

# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""データモデル（Peewee / SQLite）"""
import datetime
import json

import peewee as pw

db = pw.SqliteDatabase(None)

SCHEMA_VERSION = 1


def now():
    return datetime.datetime.now().replace(microsecond=0)


def today():
    return datetime.date.today()


class JSONField(pw.TextField):
    def db_value(self, value):
        return json.dumps(value if value is not None else {}, ensure_ascii=False)

    def python_value(self, value):
        if not value:
            return {}
        try:
            return json.loads(value)
        except ValueError:
            return {}


class Base(pw.Model):
    class Meta:
        database = db


class Setting(Base):
    key = pw.CharField(primary_key=True)
    value = pw.TextField(default="")


class Classroom(Base):
    name = pw.CharField()
    color = pw.CharField(default="sky")   # CSSのクラス色キー
    sort = pw.IntegerField(default=0)
    nap_interval = pw.IntegerField(default=10)  # 午睡チェック間隔（分）0歳児は5分推奨
    is_active = pw.BooleanField(default=True)



class User(Base):
    login_id = pw.CharField(unique=True)
    password_hash = pw.CharField(default="")
    name = pw.CharField()
    role = pw.CharField(index=True)  # admin / staff / guardian
    email = pw.CharField(default="")
    phone = pw.CharField(default="")
    notify_email = pw.BooleanField(default=True)      # お知らせ・返信のメール通知
    notify_checkin = pw.BooleanField(default=False)   # 登降園の通知
    notify_items = pw.BooleanField(default=False)     # 前日夕方の持ち物通知
    is_active = pw.BooleanField(default=True)
    must_change_password = pw.BooleanField(default=False)
    created_at = pw.DateTimeField(default=now)
    last_login_at = pw.DateTimeField(null=True)

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def is_staff(self):
        return self.role in ("admin", "staff")

    @property
    def is_guardian(self):
        return self.role == "guardian"


class StaffClass(Base):
    user = pw.ForeignKeyField(User, backref="staff_classes", on_delete="CASCADE")
    classroom = pw.ForeignKeyField(Classroom, backref="staff_links", on_delete="CASCADE")

    class Meta:
        indexes = ((("user", "classroom"), True),)


class Session(Base):
    token_hash = pw.CharField(primary_key=True)
    user = pw.ForeignKeyField(User, on_delete="CASCADE")
    created_at = pw.DateTimeField(default=now)
    expires_at = pw.DateTimeField()
    ip = pw.CharField(default="")
    user_agent = pw.CharField(default="")


class PasswordReset(Base):
    """メールでのパスワード再設定（トークンはハッシュだけを保存）"""
    token_hash = pw.CharField(primary_key=True)
    user = pw.ForeignKeyField(User, on_delete="CASCADE")
    created_at = pw.DateTimeField(default=now)
    expires_at = pw.DateTimeField()
    used_at = pw.DateTimeField(null=True)


class LoginAttempt(Base):
    key = pw.CharField(index=True)
    created_at = pw.DateTimeField(default=now)


class Child(Base):
    name = pw.CharField()
    kana = pw.CharField(default="")
    birthday = pw.DateField(null=True)
    gender = pw.CharField(default="")
    classroom = pw.ForeignKeyField(Classroom, null=True, backref="children", on_delete="SET NULL")
    enrolled_on = pw.DateField(null=True)
    left_on = pw.DateField(null=True)
    is_active = pw.BooleanField(default=True)
    allergy = pw.TextField(default="")         # アレルギー（全職員に表示）
    allergy_action = pw.TextField(default="")  # 対応方法（除去・代替・エピペン等）
    medical_notes = pw.TextField(default="")   # 既往歴・配慮事項
    staff_notes = pw.TextField(default="")     # 職員のみ（発達・家庭環境の記録）
    photo_ok = pw.BooleanField(default=True)   # 写真掲載可
    qr_token = pw.CharField(unique=True)
    created_at = pw.DateTimeField(default=now)


    @property
    def age_text(self):
        if not self.birthday:
            return ""
        t = today()
        b = self.birthday
        months = (t.year - b.year) * 12 + (t.month - b.month) - (1 if t.day < b.day else 0)
        if months < 0:
            return ""
        y, m = divmod(months, 12)
        return "%d歳%dか月" % (y, m) if y < 3 else "%d歳" % y


class GuardianChild(Base):
    user = pw.ForeignKeyField(User, backref="child_links", on_delete="CASCADE")
    child = pw.ForeignKeyField(Child, backref="guardian_links", on_delete="CASCADE")
    relation = pw.CharField(default="")

    class Meta:
        indexes = ((("user", "child"), True),)


class InviteCode(Base):
    code = pw.CharField(unique=True)
    child = pw.ForeignKeyField(Child, backref="invites", on_delete="CASCADE")
    relation = pw.CharField(default="")
    created_at = pw.DateTimeField(default=now)
    expires_at = pw.DateTimeField()
    used_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    used_at = pw.DateTimeField(null=True)


class Contact(Base):
    """緊急連絡先・お迎え可能者。valid_from/until があるものは一時的な変更。"""
    child = pw.ForeignKeyField(Child, backref="contacts", on_delete="CASCADE")
    kind = pw.CharField(default="emergency")  # emergency / pickup
    name = pw.CharField()
    relation = pw.CharField(default="")
    phone = pw.CharField(default="")
    note = pw.CharField(default="")
    priority = pw.IntegerField(default=1)
    valid_from = pw.DateField(null=True)
    valid_until = pw.DateField(null=True)
    created_at = pw.DateTimeField(default=now)



class Attendance(Base):
    child = pw.ForeignKeyField(Child, backref="attendance", on_delete="CASCADE")
    date = pw.DateField(index=True)
    status = pw.CharField(default="present")  # present / absent
    checkin_at = pw.DateTimeField(null=True)
    checkout_at = pw.DateTimeField(null=True)
    checkin_person = pw.CharField(default="")
    checkout_person = pw.CharField(default="")
    method = pw.CharField(default="manual")  # manual / qr / kiosk
    note = pw.CharField(default="")
    updated_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    updated_at = pw.DateTimeField(default=now)

    class Meta:
        indexes = ((("child", "date"), True),)


class AbsenceNotice(Base):
    child = pw.ForeignKeyField(Child, backref="absences", on_delete="CASCADE")
    date = pw.DateField(index=True)
    kind = pw.CharField()  # absent / late / early
    reason = pw.CharField(default="")
    detail = pw.TextField(default="")
    temperature = pw.CharField(default="")
    time = pw.CharField(default="")  # 遅刻の登園予定 / 早退のお迎え時刻
    created_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    created_at = pw.DateTimeField(default=now)
    confirmed_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    confirmed_at = pw.DateTimeField(null=True)
    cancelled = pw.BooleanField(default=False)


class PickupPlan(Base):
    child = pw.ForeignKeyField(Child, backref="pickups", on_delete="CASCADE")
    date = pw.DateField(index=True)
    time = pw.CharField(default="")
    person = pw.CharField(default="")
    relation = pw.CharField(default="")
    note = pw.CharField(default="")
    created_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    created_at = pw.DateTimeField(default=now)
    confirmed_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    confirmed_at = pw.DateTimeField(null=True)
    cancelled = pw.BooleanField(default=False)


class NotebookEntry(Base):
    child = pw.ForeignKeyField(Child, backref="notebook", on_delete="CASCADE")
    date = pw.DateField(index=True)
    side = pw.CharField()  # home / facility
    data = JSONField(default=dict)
    comment = pw.TextField(default="")
    author = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    updated_at = pw.DateTimeField(default=now)
    read_at = pw.DateTimeField(null=True)   # 相手側が読んだ時刻

    class Meta:
        indexes = ((("child", "date", "side"), True),)


class NapSession(Base):
    child = pw.ForeignKeyField(Child, backref="naps", on_delete="CASCADE")
    date = pw.DateField(index=True)
    started_at = pw.DateTimeField()
    ended_at = pw.DateTimeField(null=True)
    staff = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")


class NapCheck(Base):
    nap = pw.ForeignKeyField(NapSession, backref="checks", on_delete="CASCADE")
    checked_at = pw.DateTimeField(default=now)
    position = pw.CharField(default="up")
    breathing_ok = pw.BooleanField(default=True)
    note = pw.CharField(default="")
    staff = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")



class Attachment(Base):
    owner_type = pw.CharField(index=True)  # announcement / message / medication
    owner_id = pw.IntegerField(index=True)
    filename = pw.CharField()
    stored = pw.CharField()
    mime = pw.CharField(default="application/octet-stream")
    size = pw.IntegerField(default=0)
    created_at = pw.DateTimeField(default=now)


class Announcement(Base):
    title = pw.CharField()
    body = pw.TextField(default="")
    category = pw.CharField(default="お知らせ")  # お知らせ / 園だより / 献立 / 緊急
    urgent = pw.BooleanField(default=False)
    require_read = pw.BooleanField(default=True)
    publish_at = pw.DateTimeField(default=now, index=True)
    expire_at = pw.DateTimeField(null=True)
    all_classes = pw.BooleanField(default=True)
    author = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    created_at = pw.DateTimeField(default=now)
    notified = pw.BooleanField(default=False)


class AnnouncementTarget(Base):
    announcement = pw.ForeignKeyField(Announcement, backref="targets", on_delete="CASCADE")
    classroom = pw.ForeignKeyField(Classroom, on_delete="CASCADE")


class AnnouncementRead(Base):
    announcement = pw.ForeignKeyField(Announcement, backref="reads", on_delete="CASCADE")
    user = pw.ForeignKeyField(User, on_delete="CASCADE")
    read_at = pw.DateTimeField(default=now)

    class Meta:
        indexes = ((("announcement", "user"), True),)


class Event(Base):
    title = pw.CharField()
    description = pw.TextField(default="")
    kind = pw.CharField(default="行事")  # 行事 / 休園 / 保護者参加 / 面談 / その他
    date = pw.DateField(index=True)
    end_date = pw.DateField(null=True)
    start_time = pw.CharField(default="")
    end_time = pw.CharField(default="")
    location = pw.CharField(default="")
    items = pw.TextField(default="")  # 持ち物（1行1つ）
    all_classes = pw.BooleanField(default=True)
    signup = pw.BooleanField(default=False)
    capacity = pw.IntegerField(default=0)  # 0 = 制限なし（家庭単位）
    deadline = pw.DateField(null=True)
    max_attendees = pw.IntegerField(default=2)  # 1家庭の参加人数上限
    author = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    created_at = pw.DateTimeField(default=now)


class EventTarget(Base):
    event = pw.ForeignKeyField(Event, backref="targets", on_delete="CASCADE")
    classroom = pw.ForeignKeyField(Classroom, on_delete="CASCADE")


class EventSignup(Base):
    event = pw.ForeignKeyField(Event, backref="signups", on_delete="CASCADE")
    child = pw.ForeignKeyField(Child, on_delete="CASCADE")
    user = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    attending = pw.BooleanField(default=True)
    attendees = pw.IntegerField(default=1)
    note = pw.CharField(default="")
    updated_at = pw.DateTimeField(default=now)

    class Meta:
        indexes = ((("event", "child"), True),)


class ItemRule(Base):
    """曜日ごとの持ち物（毎週月曜：お昼寝布団カバー など）"""
    title = pw.CharField()
    detail = pw.CharField(default="")
    weekday = pw.IntegerField()  # 0=月 ... 6=日
    classroom = pw.ForeignKeyField(Classroom, null=True, on_delete="CASCADE")
    is_active = pw.BooleanField(default=True)


class ItemRequest(Base):
    """個別のお願い（着替えの補充 など）"""
    child = pw.ForeignKeyField(Child, backref="item_requests", on_delete="CASCADE")
    title = pw.CharField()
    note = pw.CharField(default="")
    due_date = pw.DateField(null=True)
    created_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    created_at = pw.DateTimeField(default=now)
    done_at = pw.DateTimeField(null=True)


class Album(Base):
    title = pw.CharField()
    description = pw.TextField(default="")
    taken_on = pw.DateField(null=True)
    event = pw.ForeignKeyField(Event, null=True, on_delete="SET NULL")
    all_classes = pw.BooleanField(default=True)
    publish_from = pw.DateField(null=True)
    publish_until = pw.DateField(null=True)
    is_published = pw.BooleanField(default=False)
    allow_download = pw.BooleanField(default=True)
    for_sale = pw.BooleanField(default=False)
    price_l = pw.IntegerField(default=0)     # L判
    price_2l = pw.IntegerField(default=0)    # 2L判
    price_data = pw.IntegerField(default=0)  # データ
    order_deadline = pw.DateField(null=True)
    created_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    created_at = pw.DateTimeField(default=now)


class AlbumTarget(Base):
    album = pw.ForeignKeyField(Album, backref="targets", on_delete="CASCADE")
    classroom = pw.ForeignKeyField(Classroom, on_delete="CASCADE")


class Photo(Base):
    album = pw.ForeignKeyField(Album, backref="photos", on_delete="CASCADE")
    number = pw.IntegerField(default=0)  # 写真番号（注文用）
    stored = pw.CharField()
    thumb = pw.CharField(default="")
    preview = pw.CharField(default="")   # 透かし入り（販売用）
    filename = pw.CharField(default="")
    caption = pw.CharField(default="")
    width = pw.IntegerField(default=0)
    height = pw.IntegerField(default=0)
    created_at = pw.DateTimeField(default=now)



class PhotoOrder(Base):
    album = pw.ForeignKeyField(Album, backref="orders", on_delete="CASCADE")
    user = pw.ForeignKeyField(User, on_delete="CASCADE")
    child = pw.ForeignKeyField(Child, null=True, on_delete="SET NULL")
    status = pw.CharField(default="ordered")  # ordered / paid / delivered / cancelled
    total = pw.IntegerField(default=0)
    note = pw.CharField(default="")
    created_at = pw.DateTimeField(default=now)
    updated_at = pw.DateTimeField(default=now)


class PhotoOrderItem(Base):
    order = pw.ForeignKeyField(PhotoOrder, backref="items", on_delete="CASCADE")
    photo = pw.ForeignKeyField(Photo, on_delete="CASCADE")
    size = pw.CharField()  # l / 2l / data
    qty = pw.IntegerField(default=1)
    price = pw.IntegerField(default=0)


class Thread(Base):
    subject = pw.CharField()
    category = pw.CharField(default="message")  # message / consult
    anonymous = pw.BooleanField(default=False)
    child = pw.ForeignKeyField(Child, null=True, on_delete="SET NULL")
    guardian = pw.ForeignKeyField(User, null=True, backref="threads", on_delete="CASCADE")
    classroom = pw.ForeignKeyField(Classroom, null=True, on_delete="SET NULL")
    to_director = pw.BooleanField(default=False)  # 園長（管理者）あて
    created_at = pw.DateTimeField(default=now)
    last_at = pw.DateTimeField(default=now, index=True)
    closed = pw.BooleanField(default=False)


class Message(Base):
    thread = pw.ForeignKeyField(Thread, backref="messages", on_delete="CASCADE")
    sender = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    from_staff = pw.BooleanField(default=False)
    body = pw.TextField()
    created_at = pw.DateTimeField(default=now)



class ThreadRead(Base):
    thread = pw.ForeignKeyField(Thread, backref="reads", on_delete="CASCADE")
    user = pw.ForeignKeyField(User, on_delete="CASCADE")
    read_at = pw.DateTimeField(default=now)

    class Meta:
        indexes = ((("thread", "user"), True),)


class Measurement(Base):
    child = pw.ForeignKeyField(Child, backref="measurements", on_delete="CASCADE")
    date = pw.DateField(index=True)
    height = pw.FloatField(null=True)
    weight = pw.FloatField(null=True)
    bp_high = pw.IntegerField(null=True)
    bp_low = pw.IntegerField(null=True)
    pulse = pw.IntegerField(null=True)
    note = pw.CharField(default="")
    staff = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")

    class Meta:
        indexes = ((("child", "date"), True),)


class HealthRecord(Base):
    """予防接種・既往歴・健診"""
    child = pw.ForeignKeyField(Child, backref="health_records", on_delete="CASCADE")
    kind = pw.CharField(default="予防接種")
    name = pw.CharField()
    date = pw.DateField(null=True)
    note = pw.CharField(default="")
    created_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    created_at = pw.DateTimeField(default=now)


class MedicationRequest(Base):
    """与薬依頼（保護者→園）と与薬記録"""
    child = pw.ForeignKeyField(Child, backref="medications", on_delete="CASCADE")
    date = pw.DateField(index=True)
    medicine = pw.CharField()
    dosage = pw.CharField(default="")
    timing = pw.CharField(default="")   # 昼食後 など
    hospital = pw.CharField(default="")  # 処方医療機関
    note = pw.TextField(default="")
    requested_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    created_at = pw.DateTimeField(default=now)
    received_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    received_at = pw.DateTimeField(null=True)
    given_by = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    given_at = pw.DateTimeField(null=True)
    result_note = pw.CharField(default="")
    cancelled = pw.BooleanField(default=False)


class KioskDevice(Base):
    name = pw.CharField()
    token_hash = pw.CharField(unique=True)
    created_at = pw.DateTimeField(default=now)
    last_seen_at = pw.DateTimeField(null=True)
    is_active = pw.BooleanField(default=True)


class MailQueue(Base):
    to_addr = pw.CharField()
    subject = pw.CharField()
    body = pw.TextField()
    created_at = pw.DateTimeField(default=now, index=True)
    sent_at = pw.DateTimeField(null=True)
    tries = pw.IntegerField(default=0)
    error = pw.CharField(default="")
    skipped = pw.BooleanField(default=False)  # デモ・SMTP未設定で送らなかった


class AuditLog(Base):
    user = pw.ForeignKeyField(User, null=True, on_delete="SET NULL")
    action = pw.CharField()
    target = pw.CharField(default="")
    detail = pw.TextField(default="")
    ip = pw.CharField(default="")
    created_at = pw.DateTimeField(default=now, index=True)


ALL_MODELS = [
    Setting, Classroom, User, StaffClass, Session, PasswordReset, LoginAttempt, Child, GuardianChild, InviteCode,
    Contact, Attendance, AbsenceNotice, PickupPlan, NotebookEntry, NapSession, NapCheck,
    Attachment, Announcement, AnnouncementTarget, AnnouncementRead, Event, EventTarget, EventSignup,
    ItemRule, ItemRequest, Album, AlbumTarget, Photo, PhotoOrder, PhotoOrderItem,
    Thread, Message, ThreadRead, Measurement, HealthRecord, MedicationRequest, KioskDevice,
    MailQueue, AuditLog,
]


def init_db(path, journal_mode="wal"):
    db.init(path, pragmas={
        "journal_mode": journal_mode,
        "foreign_keys": 1,
        "busy_timeout": 5000,
        "synchronous": 1 if journal_mode == "wal" else 2,
    })
    db.connect(reuse_if_open=True)
    db.create_tables(ALL_MODELS, safe=True)
    db.close()

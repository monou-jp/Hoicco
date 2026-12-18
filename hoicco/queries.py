# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""複数画面で使う検索処理"""
import datetime

import peewee as pw

from .models import (AbsenceNotice, Album, AlbumTarget, Announcement, AnnouncementRead, AnnouncementTarget,
                     Child, Event, EventTarget, ItemRequest, ItemRule, MedicationRequest, Message,
                     NotebookEntry, PhotoOrder, PickupPlan, Thread, ThreadRead, now, today)


def child_class_ids(children):
    return list({c.classroom_id for c in children if c.classroom_id})


# ---------------------------------------------------------------- お知らせ
def visible_announcements(user, children=None):
    q = Announcement.select().where(Announcement.publish_at <= now(),
                                    (Announcement.expire_at.is_null()) | (Announcement.expire_at > now()))
    if user.is_guardian:
        cids = child_class_ids(children or [])
        sub = AnnouncementTarget.select(AnnouncementTarget.announcement).where(AnnouncementTarget.classroom.in_(cids or [0]))
        q = q.where((Announcement.all_classes == True) | (Announcement.id.in_(sub)))  # noqa: E712
    return q


def unread_announcement_count(user, children):
    read = AnnouncementRead.select(AnnouncementRead.announcement).where(AnnouncementRead.user == user)
    return visible_announcements(user, children).where(Announcement.id.not_in(read)).count()


def announcement_audience(a):
    """そのお知らせの対象となる保護者"""
    from .models import GuardianChild, User
    q = (User.select().join(GuardianChild).join(Child)
         .where(User.is_active == True, User.role == "guardian", Child.is_active == True))  # noqa: E712
    if not a.all_classes:
        cids = [t.classroom_id for t in a.targets]
        q = q.where(Child.classroom.in_(cids or [0]))
    return list(q.distinct())


# ---------------------------------------------------------------- 行事
def events_between(start, end, class_ids=None):
    """start〜end（両端含む）に掛かる行事。class_ids を渡すと全体＋そのクラス向けに絞る"""
    q = Event.select().where(
        (Event.date <= end) & (pw.fn.COALESCE(Event.end_date, Event.date) >= start))
    if class_ids is not None:
        sub = EventTarget.select(EventTarget.event).where(EventTarget.classroom.in_(class_ids or [0]))
        q = q.where((Event.all_classes == True) | (Event.id.in_(sub)))  # noqa: E712
    return list(q.order_by(Event.date, Event.start_time))


def event_visible_to(event, children):
    if event.all_classes:
        return True
    cids = {t.classroom_id for t in event.targets}
    return any(c.classroom_id in cids for c in children)


# ---------------------------------------------------------------- 持ち物
def items_for(day, child):
    """その日の持ち物：曜日ルール＋行事の持ち物＋個別のお願い"""
    out = []
    rules = ItemRule.select().where(ItemRule.weekday == day.weekday(), ItemRule.is_active == True,  # noqa: E712
                                    (ItemRule.classroom.is_null()) | (ItemRule.classroom == child.classroom_id))
    for r in rules:
        out.append({"title": r.title, "detail": r.detail, "source": "毎週" + "月火水木金土日"[day.weekday()] + "曜日"})
    for ev in events_between(day, day, [child.classroom_id] if child.classroom_id else []):
        if ev.date == day:
            for line in (ev.items or "").splitlines():
                if line.strip():
                    out.append({"title": line.strip(), "detail": "", "source": ev.title})
    reqs = ItemRequest.select().where(ItemRequest.child == child, ItemRequest.done_at.is_null(),
                                      (ItemRequest.due_date.is_null()) | (ItemRequest.due_date >= today()))
    for r in reqs:
        out.append({"title": r.title, "detail": r.note, "source": "園から", "request_id": r.id, "due": r.due_date})
    return out


# ---------------------------------------------------------------- 写真
def visible_albums(user, children):
    q = Album.select().where(Album.is_published == True)  # noqa: E712
    if user.is_guardian:
        t = today()
        q = q.where((Album.publish_from.is_null()) | (Album.publish_from <= t),
                    (Album.publish_until.is_null()) | (Album.publish_until >= t))
        cids = child_class_ids(children)
        sub = AlbumTarget.select(AlbumTarget.album).where(AlbumTarget.classroom.in_(cids or [0]))
        q = q.where((Album.all_classes == True) | (Album.id.in_(sub)))  # noqa: E712
    return q


# ---------------------------------------------------------------- メッセージ
def threads_for(user):
    q = Thread.select()
    if user.is_guardian:
        q = q.where(Thread.guardian == user)
    elif not user.is_admin:
        q = q.where(Thread.to_director == False)  # noqa: E712
    return q


def unread_thread_ids(user):
    """相手側からの最新メッセージを未読のスレッド"""
    ids = []
    reads = {r.thread_id: r.read_at for r in ThreadRead.select().where(ThreadRead.user == user)}
    for t in threads_for(user).where(Thread.closed == False):  # noqa: E712
        last = (Message.select().where(Message.thread == t).order_by(Message.created_at.desc(), Message.id.desc()).first())
        if not last:
            continue
        from_other = (last.from_staff != user.is_staff)
        if from_other and (t.id not in reads or reads[t.id] < last.created_at):
            ids.append(t.id)
    return ids


# ---------------------------------------------------------------- 職員の未対応
def pending_absences(class_ids=None):
    q = (AbsenceNotice.select(AbsenceNotice, Child).join(Child)
         .where(AbsenceNotice.confirmed_at.is_null(), AbsenceNotice.cancelled == False,  # noqa: E712
                AbsenceNotice.date >= today() - datetime.timedelta(days=1)))
    if class_ids:
        q = q.where(Child.classroom.in_(class_ids))
    return q


def pending_pickups(class_ids=None):
    q = (PickupPlan.select(PickupPlan, Child).join(Child)
         .where(PickupPlan.confirmed_at.is_null(), PickupPlan.cancelled == False, PickupPlan.date >= today()))  # noqa: E712
    if class_ids:
        q = q.where(Child.classroom.in_(class_ids))
    return q


def pending_medications(class_ids=None):
    q = (MedicationRequest.select(MedicationRequest, Child).join(Child)
         .where(MedicationRequest.date == today(), MedicationRequest.given_at.is_null(),
                MedicationRequest.cancelled == False))  # noqa: E712
    if class_ids:
        q = q.where(Child.classroom.in_(class_ids))
    return q


def new_photo_orders():
    return PhotoOrder.select().where(PhotoOrder.status == "ordered")


def unread_notebooks(user, children):
    """保護者：園から書かれて未読の連絡帳"""
    ids = [c.id for c in children]
    return NotebookEntry.select().where(NotebookEntry.child.in_(ids or [0]), NotebookEntry.side == "facility",
                                        NotebookEntry.read_at.is_null(),
                                        NotebookEntry.date >= today() - datetime.timedelta(days=7))


def open_item_requests(children):
    ids = [c.id for c in children]
    return ItemRequest.select().where(ItemRequest.child.in_(ids or [0]), ItemRequest.done_at.is_null())

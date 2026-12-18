# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""ホーム（職員：今日の状況 / 保護者：今日のようす）"""
import datetime

from .. import queries
from ..core import (active_child, app, classrooms, current_user, has_module, login_required, my_children, my_class_ids,
                    render)
from ..models import (AbsenceNotice, Announcement, AnnouncementRead, Attendance, MedicationRequest, NotebookEntry,
                      PickupPlan, Thread, today)


@app.get("/")
@login_required()
def home():
    u = current_user()
    if u.is_staff:
        return staff_home(u)
    return guardian_home(u)


def staff_home(u):
    d = today()
    cids = my_class_ids(u)
    kids = my_children(u)
    kid_ids = [k.id for k in kids]
    att = {a.child_id: a for a in Attendance.select().where(Attendance.date == d, Attendance.child.in_(kid_ids or [0]))}
    notices = list(AbsenceNotice.select().where(AbsenceNotice.date == d, AbsenceNotice.cancelled == False,  # noqa: E712
                                                AbsenceNotice.child.in_(kid_ids or [0])))
    absent_ids = {n.child_id for n in notices if n.kind == "absent"} | {a.child_id for a in att.values() if a.status == "absent"}
    present = sum(1 for a in att.values() if a.checkin_at and a.status == "present")
    left = sum(1 for a in att.values() if a.checkout_at)
    waiting = [k for k in kids if k.id not in absent_ids and not (att.get(k.id) and att[k.id].checkin_at)]
    tally = {"total": len(kids), "present": present - left, "left": left, "absent": len(absent_ids), "waiting": len(waiting)}

    pending_abs = list(queries.pending_absences(cids).order_by(AbsenceNotice.date, AbsenceNotice.created_at))
    pending_pick = list(queries.pending_pickups(cids).order_by(PickupPlan.date, PickupPlan.time)) if has_module("pickup") else []
    today_pickups = list(PickupPlan.select().where(PickupPlan.date == d, PickupPlan.cancelled == False,  # noqa: E712
                                                   PickupPlan.child.in_(kid_ids or [0])).order_by(PickupPlan.time))
    meds = list(MedicationRequest.select().where(MedicationRequest.date == d, MedicationRequest.cancelled == False,  # noqa: E712
                                                  MedicationRequest.child.in_(kid_ids or [0]))) if has_module("medication") else []
    allergy_kids = [k for k in kids if k.allergy and k.id not in absent_ids]
    events_today = queries.events_between(d, d, cids or None)
    events_next = [e for e in queries.events_between(d + datetime.timedelta(days=1), d + datetime.timedelta(days=7), cids or None)]
    unread_threads = []
    if has_module("messages"):
        ids = queries.unread_thread_ids(u)
        unread_threads = list(Thread.select().where(Thread.id.in_(ids or [0])).order_by(Thread.last_at.desc()).limit(5))
    # 既読率（直近の要確認お知らせ）
    reads = []
    for a in (Announcement.select().where(Announcement.require_read == True, Announcement.publish_at <= datetime.datetime.now())  # noqa: E712
              .order_by(Announcement.publish_at.desc()).limit(3)):
        audience = queries.announcement_audience(a)
        n = AnnouncementRead.select().where(AnnouncementRead.announcement == a,
                                            AnnouncementRead.user.in_([x.id for x in audience] or [0])).count()
        reads.append((a, n, len(audience)))
    my_classes = [c for c in classrooms() if not cids or c.id in cids]
    return render("staff/home.html", title="今日", tally=tally, pending_abs=pending_abs, pending_pick=pending_pick,
                  today_pickups=today_pickups, meds=meds, allergy_kids=allergy_kids, events_today=events_today,
                  events_next=events_next, unread_threads=unread_threads, reads=reads, waiting=waiting,
                  my_classes=my_classes)


def guardian_home(u):
    kids = my_children(u)
    child = active_child()
    if not child:
        return render("guardian/no_child.html", title="ホーム")
    d = today()
    tomorrow = d + datetime.timedelta(days=1)
    att = Attendance.get_or_none(Attendance.child == child, Attendance.date == d)
    notice = (AbsenceNotice.select().where(AbsenceNotice.child == child, AbsenceNotice.date == d,
                                          AbsenceNotice.cancelled == False).order_by(AbsenceNotice.id.desc()).first())  # noqa: E712
    pickup = (PickupPlan.select().where(PickupPlan.child == child, PickupPlan.date == d,
                                       PickupPlan.cancelled == False).order_by(PickupPlan.id.desc()).first())  # noqa: E712
    read_ids = AnnouncementRead.select(AnnouncementRead.announcement).where(AnnouncementRead.user == u)
    unread = list(queries.visible_announcements(u, kids).where(Announcement.id.not_in(read_ids))
                  .order_by(Announcement.urgent.desc(), Announcement.publish_at.desc()).limit(5))
    urgent = [a for a in unread if a.urgent]
    class_ids = [child.classroom_id] if child.classroom_id else []
    upcoming = queries.events_between(d, d + datetime.timedelta(days=21), class_ids)[:5]
    items_today = queries.items_for(d, child) if has_module("items") else []
    items_tomorrow = queries.items_for(tomorrow, child) if has_module("items") else []
    nb = None
    if has_module("notebook"):
        nb = (NotebookEntry.select().where(NotebookEntry.child == child, NotebookEntry.side == "facility")
              .order_by(NotebookEntry.date.desc()).first())
    return render("guardian/home.html", title="ホーム", child=child, att=att, notice=notice, pickup=pickup,
                  unread=unread, urgent=urgent, upcoming=upcoming, items_today=items_today,
                  items_tomorrow=items_tomorrow, tomorrow=tomorrow, nb=nb)


@app.get("/menu")
@login_required("guardian")
def guardian_menu():
    return render("guardian/menu.html", title="メニュー", child=active_child())

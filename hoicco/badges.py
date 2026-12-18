# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""ナビゲーションに出す未読・未対応の件数"""
from . import queries
from .core import has_module, my_class_ids, my_children


def counts(user):
    if not user:
        return {}
    c = {}
    if user.is_staff:
        cids = my_class_ids(user)
        c["absence"] = queries.pending_absences(cids).count()
        if has_module("pickup"):
            c["pickup"] = queries.pending_pickups(cids).count()
        c["contact"] = c["absence"] + c.get("pickup", 0)
        if has_module("messages"):
            c["messages"] = len(queries.unread_thread_ids(user))
        if has_module("medication"):
            c["medication"] = queries.pending_medications(cids).count()
        if has_module("photos") and user.is_admin:
            c["orders"] = queries.new_photo_orders().count()
    else:
        kids = my_children(user)
        c["announcements"] = queries.unread_announcement_count(user, kids)
        if has_module("messages"):
            c["messages"] = len(queries.unread_thread_ids(user))
        if has_module("notebook"):
            c["notebook"] = queries.unread_notebooks(user, kids).count()
    return c

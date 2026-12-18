# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""日本の祝日（カレンダー表示用の簡易計算。2000〜2099年）

内閣府の公表と異なる特例（臨時の祝日移動など）が出た場合は EXTRA / REMOVED で調整する。
"""
import datetime

EXTRA = {}     # {date: "名前"}
REMOVED = set()


def _nth_monday(y, m, n):
    d = datetime.date(y, m, 1)
    offset = (7 - d.weekday()) % 7
    return d + datetime.timedelta(days=offset + 7 * (n - 1))


def _vernal(y):
    return int(20.8431 + 0.242194 * (y - 1980) - int((y - 1980) / 4))


def _autumnal(y):
    return int(23.2488 + 0.242194 * (y - 1980) - int((y - 1980) / 4))


def holidays(year):
    y = year
    h = {
        datetime.date(y, 1, 1): "元日",
        _nth_monday(y, 1, 2): "成人の日",
        datetime.date(y, 2, 11): "建国記念の日",
        datetime.date(y, 2, 23): "天皇誕生日",
        datetime.date(y, 3, _vernal(y)): "春分の日",
        datetime.date(y, 4, 29): "昭和の日",
        datetime.date(y, 5, 3): "憲法記念日",
        datetime.date(y, 5, 4): "みどりの日",
        datetime.date(y, 5, 5): "こどもの日",
        _nth_monday(y, 7, 3): "海の日",
        datetime.date(y, 8, 11): "山の日",
        _nth_monday(y, 9, 3): "敬老の日",
        datetime.date(y, 9, _autumnal(y)): "秋分の日",
        _nth_monday(y, 10, 2): "スポーツの日",
        datetime.date(y, 11, 3): "文化の日",
        datetime.date(y, 11, 23): "勤労感謝の日",
    }
    # 国民の休日（祝日に挟まれた平日）
    for d in sorted(h):
        mid = d + datetime.timedelta(days=1)
        if mid not in h and (mid + datetime.timedelta(days=1)) in h and mid.weekday() != 6:
            h[mid] = "国民の休日"
    # 振替休日
    for d in sorted(list(h)):
        if d.weekday() == 6:
            sub = d + datetime.timedelta(days=1)
            while sub in h:
                sub += datetime.timedelta(days=1)
            h[sub] = "振替休日"
    h.update({d: n for d, n in EXTRA.items() if d.year == y})
    for d in REMOVED:
        h.pop(d, None)
    return h


def name(d):
    return holidays(d.year).get(d, "")

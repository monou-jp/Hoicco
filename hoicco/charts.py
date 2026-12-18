# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""依存ライブラリなしで描く小さな折れ線グラフ（SVG）"""
from markupsafe import Markup, escape


def line_chart(dates, series, width=640, height=240):
    """dates: [date], series: [(label, [value or None], css_class, unit)] 2系列まで（左右の軸）"""
    if not dates or not any(any(v is not None for v in s[1]) for s in series):
        return Markup("")
    pad_l, pad_r, pad_t, pad_b = 44, 44, 16, 28
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    n = len(dates)
    xs = [pad_l + (w * i / (n - 1) if n > 1 else w / 2) for i in range(n)]
    out = ['<svg viewBox="0 0 %d %d" role="img" aria-label="%s">' % (
        width, height, escape("、".join(s[0] for s in series) + "の推移"))]
    out.append('<g class="grid">')
    for i in range(5):
        y = pad_t + h * i / 4
        out.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f"/>' % (pad_l, pad_l + w, y, y))
    out.append("</g>")
    for idx, (label, values, cls, unit) in enumerate(series[:2]):
        vals = [v for v in values if v is not None]
        if not vals:
            continue
        lo, hi = min(vals), max(vals)
        if hi == lo:
            lo, hi = lo - 1, hi + 1
        span = hi - lo
        lo, hi = lo - span * 0.1, hi + span * 0.1

        def y_of(v):
            return pad_t + h - (v - lo) / (hi - lo) * h
        pts = [(xs[i], y_of(v)) for i, v in enumerate(values) if v is not None]
        out.append('<polyline class="%s" points="%s"/>' % (cls, " ".join("%.1f,%.1f" % p for p in pts)))
        for (x, y), v in zip(pts, [v for v in values if v is not None]):
            out.append('<circle class="pt-%s" cx="%.1f" cy="%.1f" r="3.5"><title>%s %s%s</title></circle>' % (
                cls[-1], x, y, escape(label), v, escape(unit)))
        out.append('<g class="axis">')
        ax = pad_l - 6 if idx == 0 else pad_l + w + 6
        anchor = "end" if idx == 0 else "start"
        for i in range(5):
            v = hi - (hi - lo) * i / 4
            out.append('<text x="%d" y="%.1f" text-anchor="%s" dominant-baseline="middle">%s</text>' % (
                ax, pad_t + h * i / 4, anchor, ("%.1f" % v).rstrip("0").rstrip(".")))
        out.append('<text x="%d" y="10" text-anchor="%s">%s(%s)</text>' % (ax, anchor, escape(label), escape(unit)))
        out.append("</g>")
    out.append('<g class="axis">')
    step = max(1, n // 6)
    long_span = (dates[-1] - dates[0]).days > 90
    for i in range(0, n, step):
        lab = "%d/%d" % (dates[i].year % 100, dates[i].month) if long_span else "%d/%d" % (dates[i].month, dates[i].day)
        out.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (xs[i], height - 8, lab))
    out.append("</g></svg>")
    return Markup("".join(out))

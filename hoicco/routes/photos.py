# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""写真配布（アルバム・公開期間・ダウンロード可否）と写真注文（集金は園で）"""
import csv
import io
import os
import tempfile
import zipfile

from bottle import abort, request, response

from .. import images, mailer, queries
from ..core import (CFG, IMAGE_EXT, app, audit, classrooms, csv_row, current_user, flash, form, form_bool, form_int,
                    form_list, go, json_response, login_required, module_required, my_children, parse_date, query,
                    remove_upload, render, save_upload, send_file, settings, staff_required, upload_path, yen, UPLOAD_DIR)
from ..models import Album, AlbumTarget, Child, Photo, PhotoOrder, PhotoOrderItem, User, db, now, today

SIZES = [("l", "L判"), ("2l", "2L判"), ("data", "データ")]
STATUS = {"ordered": "受付", "paid": "支払済み", "delivered": "お渡し済み", "cancelled": "取り消し"}


def price_of(album, size):
    return {"l": album.price_l, "2l": album.price_2l, "data": album.price_data}.get(size, 0)


def get_album(aid):
    u = current_user()
    a = Album.get_or_none(Album.id == aid) or abort(404)
    if u.is_guardian and not queries.visible_albums(u, my_children(u)).where(Album.id == a.id).exists():
        abort(404)
    return a


def _rel(path):
    return os.path.relpath(path, UPLOAD_DIR).replace(os.sep, "/") if path else ""


def sale_thumb_path(p):
    """販売用アルバムで保護者に見せる、透かし入りサムネイルの保存名"""
    return os.path.splitext(p.stored)[0] + "_pt.jpg"


def photo_files(p):
    return [p.stored, p.thumb, p.preview, sale_thumb_path(p)]


def sale_image(p, kind):
    """販売用アルバムの透かし入り画像（なければその場で作る）。Pillow がなければ空文字"""
    if not images.HAS_PIL:
        return ""
    if kind == "thumb":
        rel = sale_thumb_path(p)
        if os.path.exists(upload_path(rel)) or images.watermark_copy(upload_path(p.stored), upload_path(rel), p.number, 640):
            return rel
        return ""
    if p.preview and os.path.exists(upload_path(p.preview)):
        return p.preview
    rel = os.path.splitext(p.stored)[0] + "_p.jpg"
    if images.watermark_copy(upload_path(p.stored), upload_path(rel), p.number, 1200):
        p.preview = rel
        p.save()
        return rel
    return ""


def guardian_can_download(a):
    """販売用アルバムは、保護者には元画像を渡さない（注文してもらう）"""
    return a.allow_download and not a.for_sale


def cover_of(album):
    return Photo.select().where(Photo.album == album).order_by(Photo.number).first()


@app.get("/photos")
@login_required()
@module_required("photos")
def albums():
    u = current_user()
    q = queries.visible_albums(u, my_children(u)) if u.is_guardian else Album.select()
    items = [(a, cover_of(a), Photo.select().where(Photo.album == a).count())
             for a in q.order_by(Album.taken_on.desc(), Album.id.desc())]
    my_orders = []
    if u.is_guardian:
        my_orders = list(PhotoOrder.select().where(PhotoOrder.user == u).order_by(PhotoOrder.created_at.desc()).limit(10))
    return render("common/albums.html", title="写真", items=items, my_orders=my_orders, STATUS=STATUS)


@app.get("/photos/new")
@staff_required
@module_required("photos")
def album_new():
    return render("staff/album_form.html", title="アルバムを作る", a=None, classes=classrooms(), target_ids=[])


def _apply(a):
    a.title = form("title")
    a.description = form("description")
    a.taken_on = parse_date(form("taken_on"))
    a.publish_from = parse_date(form("publish_from"))
    a.publish_until = parse_date(form("publish_until"))
    a.is_published = form_bool("is_published")
    a.allow_download = form_bool("allow_download")
    a.for_sale = form_bool("for_sale")
    a.price_l = form_int("price_l", 0) or 0
    a.price_2l = form_int("price_2l", 0) or 0
    a.price_data = form_int("price_data", 0) or 0
    a.order_deadline = parse_date(form("order_deadline"))
    ids = [int(x) for x in form_list("classes") if x.isdigit()]
    a.all_classes = form_bool("all_classes") or not ids
    return ids


@app.post("/photos/new")
@staff_required
@module_required("photos")
def album_create():
    if not form("title"):
        flash("アルバム名を入力してください。", "error")
        go("/photos/new")
    with db.atomic():
        a = Album(created_by=current_user())
        ids = _apply(a)
        a.save()
        for cid in ([] if a.all_classes else ids):
            AlbumTarget.create(album=a, classroom=cid)
    flash("アルバムを作りました。写真を追加しましょう。")
    go("/photos/%d" % a.id)


@app.get("/photos/<aid:int>/edit")
@staff_required
def album_edit(aid):
    a = Album.get_or_none(Album.id == aid) or abort(404)
    return render("staff/album_form.html", title="アルバムの設定", a=a, classes=classrooms(),
                  target_ids=[t.classroom_id for t in a.targets])


@app.post("/photos/<aid:int>/edit")
@staff_required
def album_update(aid):
    a = Album.get_or_none(Album.id == aid) or abort(404)
    was_published = a.is_published
    with db.atomic():
        ids = _apply(a)
        a.save()
        AlbumTarget.delete().where(AlbumTarget.album == a).execute()
        for cid in ([] if a.all_classes else ids):
            AlbumTarget.create(album=a, classroom=cid)
    if a.is_published and not was_published and form_bool("notify"):
        notify_album(a)
    flash("保存しました。")
    go("/photos/%d" % a.id)


def notify_album(a):
    from ..models import GuardianChild
    q = User.select().join(GuardianChild).join(Child).where(User.role == "guardian", User.is_active == True, Child.is_active == True)  # noqa: E712
    if not a.all_classes:
        q = q.where(Child.classroom.in_([t.classroom_id for t in a.targets] or [0]))
    mailer.notify(list(q.distinct()), "【%s】写真「%s」を公開しました" % (settings()["facility_name"], a.title),
                  "アルバム「%s」を公開しました。%s" % (
                      a.title, ("\n公開は%sまでです。" % a.publish_until.strftime("%m/%d")) if a.publish_until else ""),
                  link_path="/photos/%d" % a.id)


@app.post("/photos/<aid:int>/delete")
@staff_required
def album_delete(aid):
    a = Album.get_or_none(Album.id == aid) or abort(404)
    for p in Photo.select().where(Photo.album == a):
        for s in photo_files(p):
            remove_upload(s)
    audit("album_delete", a.id, a.title)
    a.delete_instance(recursive=True)
    flash("アルバムを削除しました。")
    go("/photos")


@app.get("/photos/<aid:int>")
@login_required()
@module_required("photos")
def album(aid):
    u = current_user()
    a = get_album(aid)
    photos = list(Photo.select().where(Photo.album == a).order_by(Photo.number, Photo.id))
    orders = []
    if u.is_staff and a.for_sale:
        orders = list(PhotoOrder.select().where(PhotoOrder.album == a).order_by(PhotoOrder.created_at.desc()))
    my_order = None
    if u.is_guardian and a.for_sale:
        my_order = PhotoOrder.select().where(PhotoOrder.album == a, PhotoOrder.user == u,
                                             PhotoOrder.status != "cancelled").order_by(PhotoOrder.id.desc()).first()
    order_open = a.for_sale and (not a.order_deadline or a.order_deadline >= today())
    no_photo_kids = []
    if u.is_staff:
        q = Child.select().where(Child.is_active == True, Child.photo_ok == False)  # noqa: E712
        if not a.all_classes:
            q = q.where(Child.classroom.in_([t.classroom_id for t in a.targets] or [0]))
        no_photo_kids = list(q)
    return render("common/album.html", title=a.title, a=a, photos=photos, orders=orders, my_order=my_order,
                  order_open=order_open, SIZES=SIZES, STATUS=STATUS, has_pil=images.HAS_PIL,
                  can_dl=u.is_staff or guardian_can_download(a),
                  no_photo_kids=no_photo_kids, targets=[t.classroom for t in a.targets])


@app.post("/photos/<aid:int>/upload")
@staff_required
@module_required("photos")
def album_upload(aid):
    a = Album.get_or_none(Album.id == aid) or abort(404)
    if CFG.DEMO_MODE and Photo.select().where(Photo.album == a).count() >= 40:
        msg = "デモでは1アルバム40枚までです。"
        if request.get_header("X-Requested-With") == "fetch":
            return json_response({"ok": False, "error": msg}, 400)
        flash(msg, "error")
        go("/photos/%d" % a.id)
    added, errors = 0, []
    last = Photo.select().where(Photo.album == a).order_by(Photo.number.desc()).first()
    num = last.number if last else 0
    for up in request.files.getall("photos"):
        if not up or not up.raw_filename:
            continue
        try:
            stored, name, size, mime = save_upload(up, "photos/%d" % a.id, IMAGE_EXT)
        except ValueError as e:
            errors.append("%s: %s" % (up.raw_filename, e))
            continue
        num += 1
        path = upload_path(stored)
        thumb, preview, w, h = images.process_photo(path, num, watermark=a.for_sale)
        Photo.create(album=a, number=num, stored=stored, thumb=_rel(thumb), preview=_rel(preview),
                     filename=name, width=w, height=h)
        added += 1
    if request.get_header("X-Requested-With") == "fetch":
        return json_response({"ok": not errors, "added": added, "errors": errors})
    if added:
        flash("%d枚追加しました。" % added)
    for e in errors:
        flash(e, "error")
    go("/photos/%d" % a.id)


@app.post("/photos/<aid:int>/photos/delete")
@staff_required
def photos_delete(aid):
    a = Album.get_or_none(Album.id == aid) or abort(404)
    n = 0
    for pid in form_list("photo_ids"):
        p = Photo.get_or_none(Photo.id == pid, Photo.album == a)
        if p:
            for s in photo_files(p):
                remove_upload(s)
            p.delete_instance(recursive=True)
            n += 1
    flash("%d枚削除しました。" % n)
    go("/photos/%d" % a.id)


@app.get("/photo/<pid:int>/<kind>")
@login_required()
@module_required("photos")
def photo_file(pid, kind):
    u = current_user()
    p = Photo.get_or_none(Photo.id == pid) or abort(404)
    a = get_album(p.album_id)
    sale = a.for_sale and u.is_guardian  # 販売アルバムは保護者には透かし入りを表示
    if kind == "thumb":
        stored = (sale and sale_image(p, "thumb")) or p.thumb or p.stored
    elif kind == "view":
        stored = (sale and sale_image(p, "view")) or p.stored
    elif kind == "download":
        if u.is_guardian and not guardian_can_download(a):
            abort(403, "このアルバムはダウンロードできません。")
        return send_file(p.stored, "%s-%03d%s" % (a.title, p.number, os.path.splitext(p.stored)[1]), download=True)
    else:
        abort(404)
    return send_file(stored)


@app.get("/photos/<aid:int>/zip")
@login_required()
@module_required("photos")
def album_zip(aid):
    u = current_user()
    a = get_album(aid)
    if u.is_guardian and not guardian_can_download(a):
        abort(403, "このアルバムはダウンロードできません。")
    tmp = tempfile.TemporaryFile()
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        for p in Photo.select().where(Photo.album == a).order_by(Photo.number):
            path = upload_path(p.stored)
            if os.path.exists(path):
                z.write(path, "%03d%s" % (p.number, os.path.splitext(p.stored)[1]))
    size = tmp.tell()
    tmp.seek(0)
    from urllib.parse import quote
    response.content_type = "application/zip"
    response.set_header("Content-Length", str(size))
    response.set_header("Content-Disposition", "attachment; filename*=UTF-8''%s.zip" % quote(a.title))
    return tmp


# ---------------------------------------------------------------- 注文
@app.post("/photos/<aid:int>/order")
@login_required("guardian")
@module_required("photos")
def order_post(aid):
    u = current_user()
    a = get_album(aid)
    if not a.for_sale or (a.order_deadline and a.order_deadline < today()):
        flash("このアルバムは注文を受け付けていません。", "error")
        go("/photos/%d" % a.id)
    items = []
    for p in Photo.select().where(Photo.album == a):
        for size, _ in SIZES:
            if price_of(a, size) <= 0 and size != "l":
                continue
            q = form_int("q_%d_%s" % (p.id, size), 0) or 0
            if q > 0:
                items.append((p, size, min(q, 20)))
    if not items:
        flash("注文する写真の枚数を入力してください。", "error")
        go("/photos/%d" % a.id)
    kids = my_children(u)
    with db.atomic():
        PhotoOrder.update(status="cancelled", updated_at=now()).where(
            PhotoOrder.album == a, PhotoOrder.user == u, PhotoOrder.status == "ordered").execute()
        o = PhotoOrder.create(album=a, user=u, child=kids[0] if kids else None, note=form("note"))
        total = 0
        for p, size, q in items:
            pr = price_of(a, size)
            PhotoOrderItem.create(order=o, photo=p, size=size, qty=q, price=pr)
            total += pr * q
        o.total = total
        o.save()
    flash("注文を受け付けました（合計 %s）。%s" % (yen(total), settings()["photo_note"]))
    go("/photos/%d" % a.id)


@app.post("/photos/orders/<oid:int>/cancel")
@login_required("guardian")
def order_cancel(oid):
    o = PhotoOrder.get_or_none(PhotoOrder.id == oid, PhotoOrder.user == current_user()) or abort(404)
    if o.status != "ordered":
        flash("支払い後の注文は取り消せません。%sにご連絡ください。" % T_facility(), "error")
    else:
        o.status, o.updated_at = "cancelled", now()
        o.save()
        flash("注文を取り消しました。")
    go("/photos/%d" % o.album_id)


@app.post("/photos/orders/<oid:int>/status")
@staff_required
def order_status(oid):
    o = PhotoOrder.get_or_none(PhotoOrder.id == oid) or abort(404)
    if form("status") in STATUS:
        o.status, o.updated_at = form("status"), now()
        o.save()
    go("/photos/%d/orders" % o.album_id)


@app.get("/photos/<aid:int>/orders")
@staff_required
@module_required("photos")
def album_orders(aid):
    a = Album.get_or_none(Album.id == aid) or abort(404)
    orders = list(PhotoOrder.select().where(PhotoOrder.album == a).order_by(PhotoOrder.created_at))
    active = [o for o in orders if o.status != "cancelled"]
    # 写真ごと・サイズごとの集計（写真店への発注用）
    agg = {}
    for o in active:
        for it in o.items:
            key = (it.photo.number, it.size)
            agg[key] = agg.get(key, 0) + it.qty
    summary = sorted(agg.items())
    if query("format") == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        csv_row(w, ["注文番号", "保護者", T_member(), "写真番号", "サイズ", "枚数", "単価", "小計", "状態", "注文日時"])
        for o in active:
            for it in o.items:
                csv_row(w, [o.id, o.user.name, o.child.name if o.child else "", it.photo.number, dict(SIZES)[it.size],
                            it.qty, it.price, it.qty * it.price, STATUS[o.status], o.created_at])
        response.content_type = "text/csv; charset=utf-8"
        response.set_header("Content-Disposition", "attachment; filename=photo-orders-%d.csv" % a.id)
        return "﻿" + buf.getvalue()
    total = sum(o.total for o in active)
    paid = sum(o.total for o in active if o.status in ("paid", "delivered"))
    return render("staff/photo_orders.html", title="写真の注文", a=a, orders=orders, summary=summary,
                  total=total, paid=paid, SIZES=dict(SIZES), STATUS=STATUS)


def T_member():
    from ..core import T
    return T()["member"]


def T_facility():
    from ..core import T
    return T()["facility"]

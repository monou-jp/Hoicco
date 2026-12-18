# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""写真の加工（Pillow があれば）。

Pillow がない環境（一部のレンタルサーバ）でも動くよう、すべて任意機能にしている。
  あり: 位置情報などのEXIF削除・向き補正・縮小・サムネイル・販売用の透かし
  なし: 元画像をそのまま使う（サムネイルはブラウザ側で縮小表示）
"""
import os

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    HAS_PIL = True
except ImportError:  # pragma: no cover
    HAS_PIL = False

MAX_SIDE = 2400


def process_photo(path, number=0, watermark=False):
    """保存済みの写真を加工し、(thumb_path, preview_path, width, height) を返す（ないものは空文字）"""
    if not HAS_PIL:
        return "", "", 0, 0
    try:
        im = Image.open(path)
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        # EXIF（撮影位置など）を落として保存し直す
        fmt = "PNG" if path.lower().endswith(".png") else "JPEG"
        if fmt == "JPEG":
            im.save(path, "JPEG", quality=88, optimize=True)
        else:
            im.save(path, "PNG", optimize=True)
        w, h = im.size
        base, _ = os.path.splitext(path)
        thumb = base + "_t.jpg"
        t = im.copy()
        t.thumbnail((640, 640))
        t.convert("RGB").save(thumb, "JPEG", quality=80)
        preview = ""
        if watermark:
            preview = base + "_p.jpg"
            p = im.copy()
            p.thumbnail((1200, 1200))
            _stamp(p.convert("RGB"), "SAMPLE  No.%d" % number).save(preview, "JPEG", quality=78)
        return thumb, preview, w, h
    except Exception:
        return "", "", 0, 0


def watermark_copy(src, dest, number, max_side):
    """src から透かし入りの縮小コピーを dest に作る。成功したら True"""
    if not HAS_PIL:
        return False
    try:
        im = Image.open(src)
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        _stamp(im, "SAMPLE  No.%d" % number).save(dest, "JPEG", quality=78)
        return True
    except Exception:
        return False


def _stamp(im, text):
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    size = max(18, im.size[0] // 14)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except Exception:
        try:
            font = ImageFont.load_default(size)  # Pillow 10.1+
        except TypeError:
            font = ImageFont.load_default()
    step_y = size * 4
    for i, y in enumerate(range(-size, im.size[1] + size, step_y)):
        x = -size * 3 if i % 2 else 0
        while x < im.size[0]:
            d.text((x, y), text, font=font, fill=(255, 255, 255, 150), stroke_width=max(1, size // 18), stroke_fill=(40, 50, 60, 110))
            x += size * len(text) * 0.75
    return Image.alpha_composite(im.convert("RGBA"), over).convert("RGB")

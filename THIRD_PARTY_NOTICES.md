# 第三者のソフトウェア

## 同梱しているもの（`static/vendor/`）

| ソフトウェア | 作者 | ライセンス | ファイル |
|---|---|---|---|
| QR Code Generator for JavaScript | Kazuhiko Arase | MIT License | `static/vendor/qrcode.js`（ファイル先頭に表示） |
| jsQR | Cosmo Wolfe | Apache License 2.0 | `static/vendor/jsQR.js`、ライセンス全文 `static/vendor/jsQR.LICENSE` |

「QRコード」は株式会社デンソーウェーブの登録商標です。

## 実行時にインストールするもの（`requirements.txt`）

同梱はしていません。`pip install -r requirements.txt` でそれぞれの配布元から入手されます。

| ライブラリ | ライセンス |
|---|---|
| Bottle | MIT License |
| peewee | MIT License |
| Jinja2 / MarkupSafe | BSD 3-Clause License |
| Pillow（任意） | MIT-CMU License（HPND） |
| waitress（任意） | Zope Public License 2.1 |

## Web フォント

`USE_WEBFONTS = True`（既定）のとき、Google Fonts から次のフォントを読み込みます（同梱はしていません）。

- BIZ UDPGothic — SIL Open Font License 1.1
- Zen Maru Gothic — SIL Open Font License 1.1

## デモ用の画像

`demo_assets/` の写真はプログラムで描いたイラストで、実在の人物は写っていません。Hoicco 本体と同じライセンスで提供します。

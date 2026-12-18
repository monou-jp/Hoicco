# 開発

## 準備

```bash
python3 -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python3 run_local.py --demo       # http://127.0.0.1:8080
```

## テスト

```bash
python3 -m pytest
```

テストは一時フォルダにデモデータを作って、WebTest で画面の操作を確かめます（実際のサーバや `data/` は使いません）。

| ファイル | 内容 |
|---|---|
| `tests/test_smoke.py` | 全画面が表示できること |
| `tests/test_flows.py` | 欠席連絡・出欠・連絡帳・写真注文などの操作の流れ |
| `tests/test_security.py` | 権限・情報漏えい・入力の安全性（**他の家庭の情報が見えないこと**） |

権限や表示範囲に関わる変更をしたら、`test_security.py` に「見えてはいけない人に見えない」テストを追加してください。

## 構成

```
Hoicco/
├── index.cgi / .htaccess   CGI 入口（レンタルサーバ）
├── wsgi.py                 WSGI 入口
├── run_local.py            手元で起動
├── config.example.py       設定のひな形（config.py にコピー）
├── hoicco/                 アプリ本体
│   ├── app.py              組み立て・共通フック（CSRF・セキュリティヘッダ）・エラー画面
│   ├── core.py             認証・権限・テンプレート・URL・アップロード・共通処理
│   ├── models.py           データモデル（Peewee / SQLite）
│   ├── queries.py          表示範囲の絞り込み（保護者に見せる範囲など）
│   ├── terms.py            施設タイプ（言葉・機能・連絡帳の項目）
│   ├── mailer.py           メール送信（キュー経由）
│   ├── maintenance.py      古い記録の掃除
│   ├── images.py           写真の加工（Pillow）
│   ├── demo.py             デモデータ
│   └── routes/             画面ごとの処理
├── views/                  画面テンプレート（Jinja2）
├── static/                 CSS・JS・同梱ライブラリ（static/vendor/）
├── scripts/                cron・パスワード再設定・デモ投入
├── demo_assets/            デモ用のイラスト写真
├── docs/                   ドキュメント
├── tests/                  自動テスト（pytest + WebTest）
└── data/                   DB・アップロード（実行時に自動作成・Git 管理外）
```

## 方針

- **依存を増やさない**：Bottle / Peewee / Jinja2（＋任意で Pillow）だけで、レンタルサーバの CGI でも動くこと。ビルド工程はありません。
- **JavaScript なしでも基本操作ができる**：JS は操作を速くするための上乗せ。
- **インラインスクリプト禁止**：CSP で `script-src 'self'` にしています。動きは `static/js/app.js` に書き、HTML からは `data-*` 属性で指定します。
- **権限の確認はサーバ側で**：子どもに関わる処理は `get_child_or_404()`（保護者は自分の子だけ）、一覧は `queries.py` の関数（`visible_announcements` など）を通します。
- **言葉は施設タイプで変わる**：テンプレートでは `T.member`（園児／生徒／利用者）などを使います。
- **データベースの変更**：新しいテーブルは起動時に自動作成されます。既存のテーブルに列を足す場合は、既存の DB を移行する処理も用意してください。

## リリース

1. `hoicco/__init__.py` の `__version__` を上げる
2. `CHANGELOG.md` を書く
3. タグを付ける（`git tag v2.1.0 && git push --tags`）、GitHub の Releases を作成

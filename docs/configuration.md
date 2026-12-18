# 設定

設定は2か所に分かれています。

- **`config.py`**：サーバでしか決められない項目（秘密鍵・データの場所・メール送信など）。`config.example.py` をコピーして作ります。
- **管理画面の「設定」**：施設名・施設タイプ・使う機能・色など。管理者でログインして変更します。

## config.py

| 項目 | 既定値 | 説明 |
|---|---|---|
| `SECRET_KEY` | （自動生成） | セッションやトークンの署名に使う秘密鍵。**必ず長いランダム文字列に**。未設定なら `DATA_DIR/secret.key` に自動生成します。変更すると全員がログアウトされ、カレンダー購読URLも変わります |
| `DATA_DIR` | `data/` | DB・写真・添付の置き場所。**公開ディレクトリの外を推奨** |
| `BASE_URL` | `""` | 公開URL（例 `https://example.jp/hoicco`）。メールのリンクと、パスワードのメール再設定に必要 |
| `SETUP_KEY` | `""` | 「はじめての設定」画面の合言葉。インターネット上のサーバでは設定を推奨 |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` | | メール送信。`SMTP_HOST` が空ならメールは送らず「メール送信履歴」に記録だけ |
| `SMTP_STARTTLS` / `SMTP_SSL` | `True` / `False` | 587番は STARTTLS、465番は `SMTP_SSL = True`・`SMTP_STARTTLS = False` |
| `MAIL_FROM` | `""` | 差出人（例 `"ひまわり保育園 <noreply@example.jp>"`） |
| `MAIL_FLUSH_PER_REQUEST` | `5` | 操作のついでに送るメールの数。cron で送るなら 0 |
| `MAX_UPLOAD_MB` | `10` | 1ファイルの上限 |
| `SESSION_DAYS` | `14` | ログインを保持する日数 |
| `DB_JOURNAL_MODE` | `"wal"` | 通常 `wal`。NFS 等の共有ストレージで不具合が出る場合 `"delete"` |
| `USE_WEBFONTS` | `True` | Google Fonts を使うか。院内LANなど外に出られない環境では `False` |
| `TIMEZONE` | `"Asia/Tokyo"` | 記録の時刻。海外リージョンのサーバでも日本時間で記録します（Windows では無効） |
| `TRUST_PROXY` | `False` | nginx 等のリバースプロキシの後ろで動かすとき `True`。`X-Forwarded-For` / `X-Forwarded-Proto` を信頼します |
| `AUDIT_LOG_RETENTION_DAYS` | `730` | 操作ログ（IPアドレスを含む）の保存日数。0 で削除しない |
| `MAIL_LOG_RETENTION_DAYS` | `90` | メール送信履歴（本文にお子さまの名前などを含む）の保存日数。0 で削除しない |
| `SOURCE_URL` | GitHub のURL | 画面に表示する「ソースコード」リンク。**改変して運用する場合は、改変後のソースの公開先に変更**（AGPL 第13条） |
| `DEMO_MODE` | `False` | 公開デモ用。**誰でも管理者としてログインできる** ので本番では絶対に使わない |
| `DEMO_RESET_HOURS` | `24` | デモデータを作り直す間隔 |
| `DEMO_ENVIRONMENT_NOTE` | | デモのバナーに出す説明 |

環境変数でも一部を上書きできます（テストや複数施設の運用向け）。

| 環境変数 | 内容 |
|---|---|
| `HOICCO_CONFIG` | 読み込む設定ファイルのパス |
| `HOICCO_DATA_DIR` | `DATA_DIR` を上書き |
| `HOICCO_DEMO=1` | デモモードで起動 |

## 管理画面の「設定」

- 施設名・電話番号・住所・開所時間
- **施設タイプ**：画面の言葉と標準の機能、連絡帳の項目が切り替わります

  | タイプ | 呼び方 | 記録 | 主な違い |
  |---|---|---|---|
  | 保育園・認定こども園 | 園児／保護者／保育士 | 登園・降園 | すべての機能 |
  | 幼稚園 | 園児／保護者／教諭 | 登園・降園 | 午睡・与薬なし |
  | 学童保育 | 児童／保護者／支援員 | 入室・退室 | 連絡ノートに「帰り方（ひとり帰り等）」 |
  | 習い事・スクール | 生徒／保護者／講師 | 入室・退室 | レッスンノート（内容・課題） |
  | デイサービス | 利用者／ご家族／職員 | 来所・退所 | 連絡帳に血圧・入浴、測定は体重・血圧・脈拍 |

  `hoicco/terms.py` に追記すれば業種を増やせます。
- 使う機能（連絡帳・午睡チェック・写真・QR打刻 など）のON/OFF
- 画面の色、欠席連絡の受付目安、写真代金の支払い方法の案内、園長の呼び方

## 複数の施設で使う

1つのインストールで扱えるのは1施設です。複数の施設で使う場合は、施設ごとに `DATA_DIR`（と `config.py`）を分けて別々に動かしてください。

```bash
HOICCO_CONFIG=/etc/hoicco/a.py waitress-serve --listen=127.0.0.1:8081 wsgi:application
HOICCO_CONFIG=/etc/hoicco/b.py waitress-serve --listen=127.0.0.1:8082 wsgi:application
```

# インストール

Hoicco は同じコードのまま、置き場所に合わせて3通りの動かし方ができます。

| 入口 | 向いている場所 |
|---|---|
| [`run_local.py`](#1-手元のpcで試す) | 手元のPCで試す・小規模な院内LAN・開発 |
| [`index.cgi` + `.htaccess`](#2-レンタルサーバcgi) | レンタルサーバ（Xserver、ロリポップ、さくら等）、既存の Apache に CGI として追加 |
| [`wsgi.py`](#3-自前のサーバwsgi) | VPS・院内サーバ（waitress / gunicorn / mod_wsgi） |

> **インターネットに公開する前に** [docs/security.md](security.md) のチェックリストを必ず確認してください。

## 必要なもの

- Python **3.8 以上**
- 必須ライブラリ：`bottle` `peewee` `Jinja2`
- 任意（強く推奨）：`Pillow` — 写真の縮小、**撮影位置などの EXIF 情報の削除**、販売用写真の透かし。
  入っていないと、スマホで撮った写真の位置情報がそのまま保護者に配布されます。
- 任意：`waitress` — WSGI サーバ（同時アクセスに強くなります）

```bash
pip install -r requirements.txt
```

---

## 1. 手元のPCで試す

```bash
git clone https://github.com/monou-jp/Hoicco.git
cd Hoicco
python3 -m venv .venv
. .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python3 run_local.py --demo          # デモデータ入りで http://127.0.0.1:8080
```

ログイン画面のボタンで「園長」「担任」「保護者」を切り替えて試せます（パスワードはすべて `demo1234`）。

デモを終えて本番用に空の状態から始めるときは、デモのデータを消してから `--demo` なしで起動します。

```bash
# デモのデータを消す（data/ フォルダごと削除。写真・DB もすべて消えます）
rm -rf data/                         # Windows: rmdir /s data
python3 run_local.py                 # 「はじめての設定」が表示されます
```

LAN 内の他の端末（タブレット等）からも開く場合：

```bash
python3 run_local.py --host 0.0.0.0 --port 8080
```

> `run_local.py` は HTTP で動きます。インターネットに直接公開しないでください（パスワードが暗号化されずに流れます）。

---

## 2. レンタルサーバ（CGI）

1. **設定ファイルを作る**

   ```bash
   cp config.example.py config.py
   ```

   `config.py` を開き、少なくとも次を設定します。

   | 項目 | 設定例 |
   |---|---|
   | `SECRET_KEY` | `python3 -c "import secrets; print(secrets.token_hex(32))"` の出力 |
   | `DATA_DIR` | `"/home/USER/hoicco-data"`（**公開ディレクトリの外**） |
   | `BASE_URL` | `"https://example.jp/hoicco"` |
   | `SETUP_KEY` | 初期設定用の合言葉（任意の文字列） |

2. **アップロード**：フォルダごと公開ディレクトリに置きます（例 `public_html/hoicco/`）。
   `data/` `tests/` `.git/` はアップロード不要です。

3. **`index.cgi` の準備**
   - パーミッションを **755** に
   - 1行目をサーバの Python に合わせる（例 `#!/usr/bin/python3.9`）。サーバの説明書で Python のパスを確認してください
   - 改行コードは **LF**（Windows で編集した場合は注意。GitHub から取得したものは LF です）

4. **ライブラリを入れる**（SSH が使える場合）

   ```bash
   python3 -m pip install --user bottle peewee Jinja2 Pillow
   ```

   SSH が使えないサーバでは、サーバ会社の案内に従ってください。

5. **初期設定**：`https://example.jp/hoicco/` を開くと「はじめての設定」が表示されます。
   施設名・施設タイプ・管理者アカウントを登録してください。**設置したらすぐに** 行ってください（`SETUP_KEY` を設定していない場合、先に開いた人が管理者になれてしまいます）。

6. **cron を設定**（推奨。後述）

うまく動かないとき：

- 同梱の `.htaccess` が `index.cgi` を URL から隠し、`config.py`・`data/`・ソースコードへの直接アクセスを拒否します。
  サブフォルダでうまく動かない場合は `.htaccess` の `RewriteBase` を設定してください。
- 「Hoicco を起動できませんでした」と表示される場合は、表示された原因（ライブラリ不足など）を確認してください。詳しい内容はサーバのエラーログに出ます。
- 動作中のエラーは `DATA_DIR/error.log` に記録されます。
- `DATA_DIR` にはWebサーバの実行ユーザーが書き込める権限が必要です。
- **`https://example.jp/hoicco/config.py` や `https://example.jp/hoicco/data/` を開いて、403 または 404 になることを確認してください。**
  見えてしまう場合は `.htaccess` が効いていません（サーバ会社に `AllowOverride` の設定を確認してください）。

### CGI での制限

すべての機能が CGI でも動きます。そのかわり、CGI はアクセスのたびにプログラムを起動するため、次の点に注意してください。

| 項目 | WSGI | CGI |
|---|---|---|
| 画面の速さ | 速い | 1画面ごとに起動時間（0.1〜0.5秒程度） |
| メール通知 | 操作のついでに数通ずつ、または cron | 同左。一斉通知が多い施設は **cron を推奨** |
| 写真のアップロード | まとめて送信 | 画面側で1枚ずつ順番に送るので大量でも可。1枚の上限はサーバのPOST上限に従う |
| アルバムの一括ダウンロード（ZIP） | 問題なし | 大きなアルバムはサーバのタイムアウトに注意 |
| 同時アクセス | 数十〜百人程度 | 数十人程度（SQLite のため。大規模施設は WSGI を推奨） |

---

## 3. 自前のサーバ（WSGI）

VPS や院内サーバでは、WSGI サーバで動かし、前段に nginx / Apache を置いて HTTPS にするのがおすすめです。

```bash
sudo useradd --system --home /opt/hoicco hoicco
sudo git clone https://github.com/monou-jp/Hoicco.git /opt/hoicco
cd /opt/hoicco
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt waitress
sudo cp config.example.py config.py      # SECRET_KEY・DATA_DIR・BASE_URL・TRUST_PROXY=True を設定
sudo mkdir -p /var/lib/hoicco && sudo chown hoicco: /var/lib/hoicco
sudo chown root:hoicco config.py && sudo chmod 640 config.py
```

`config.py` の例：

```python
SECRET_KEY = "（ランダムな長い文字列）"
DATA_DIR = "/var/lib/hoicco"
BASE_URL = "https://hoicco.example.jp"
TRUST_PROXY = True        # nginx の後ろで動かすため
SETUP_KEY = "（初期設定用の合言葉）"
```

### systemd

`/etc/systemd/system/hoicco.service`

```ini
[Unit]
Description=Hoicco
After=network.target

[Service]
User=hoicco
WorkingDirectory=/opt/hoicco
ExecStart=/opt/hoicco/.venv/bin/waitress-serve --listen=127.0.0.1:8080 --threads=8 wsgi:application
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/var/lib/hoicco

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now hoicco
```

### nginx（HTTPS）

```nginx
server {
    listen 443 ssl http2;
    server_name hoicco.example.jp;
    ssl_certificate     /etc/letsencrypt/live/hoicco.example.jp/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/hoicco.example.jp/privkey.pem;

    client_max_body_size 20m;   # 写真1枚の上限（MAX_UPLOAD_MB）より少し大きく
    add_header Strict-Transport-Security "max-age=31536000" always;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
server {
    listen 80;
    server_name hoicco.example.jp;
    return 301 https://$host$request_uri;
}
```

> Hoicco は `X-Forwarded-For` の **末尾**（直前のプロキシが付けた値）を利用者のIPとして使います。プロキシを1段だけ置く構成にしてください。
> `TRUST_PROXY = False` のままだと全員のIPが 127.0.0.1 になり、ログイン失敗の制限が施設全体で共有されてしまいます。

### その他の WSGI サーバ

```bash
gunicorn -w 2 -b 127.0.0.1:8080 wsgi:application
# Apache mod_wsgi
#   WSGIScriptAlias /hoicco /opt/hoicco/wsgi.py
```

インターネットに出られない院内LANでは `config.py` で `USE_WEBFONTS = False` にしてください。
QRコードの生成・読み取りのライブラリは同梱しているので、外部への通信はありません。

---

## cron（推奨）

```cron
*/15 * * * * cd /path/to/hoicco && /usr/bin/python3 scripts/cron.py >/dev/null
```

次のことを行います。

- 予約公開したお知らせのメール通知
- 前日夕方（17〜20時の実行で1日1回）の持ち物通知
- 送信待ちメールの送信
- 期限切れのログイン・パスワード再設定の掃除、古いメール履歴・操作ログの削除
- （デモモードなら）デモデータの作り直し

cron がなくても、操作のついでにメール送信と掃除は行われます。ただし予約公開のお知らせ・持ち物の通知が遅れるので、使える場合は設定してください。

---

## QR打刻（玄関のタブレット）

1. 管理者で「設定」→ 使う機能で「QR打刻」を有効にする
2. 「QR打刻」→「URLを発行」。表示されたURLを玄関のタブレットで開き、ホーム画面に追加
3. 名簿の「QRカード」から印刷したカードを、各家庭に配る

カメラを使うには **HTTPS が必要** です（ブラウザの制約）。HTTP の環境では、端末で「名前で選ぶ」を使ってください。
端末URLは合言葉の代わりなので、他人に知られた場合は管理画面から無効にしてください。

---

## 次に読むもの

- [設定項目](configuration.md)
- [セキュリティと個人情報の取り扱い](security.md)
- [運用（バックアップ・更新・パスワードを忘れたとき）](operations.md)

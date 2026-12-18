# Hoicco への貢献

Issue・プルリクエストを歓迎します。保育・教育・福祉の現場で使われるシステムなので、
**「他の家庭・他のクラスの情報が見えないこと」と「わかりやすさ」** をいちばん大事にしています。

## はじめる前に

- **バグ報告・機能の提案**：[Issue](https://github.com/monou-jp/Hoicco/issues) からどうぞ。
  スクリーンショットやログに、お子さま・保護者の名前、写真、連絡先が写っていないか確認してください。
- **セキュリティ上の問題**：公開の Issue には書かず、[SECURITY.md](SECURITY.md) の方法で非公開で報告してください。
- **大きな変更**（新しい機能・画面の大きな変更・依存ライブラリの追加）は、先に Issue で相談してください。

## コントリビューター・ライセンス契約（CLA）

Hoicco は AGPL-3.0-or-later と商用ライセンスの [デュアルライセンス](COMMERCIAL-LICENSE.md) です。
そのため、プルリクエストを取り込むには [CLA.md](CLA.md) への同意が必要です。

- プルリクエスト本文の **CLA のチェックボックスにチェック** を入れてください（テンプレートに入っています）。
- チェックがないと、自動チェック（GitHub Actions の `CLA`）が失敗し、取り込めません。
- 著作権はあなたに残ります。門王（monou.jp）が、あなたの変更を AGPL と商用ライセンスの両方で配布できるようにするための契約です。
- 勤務先の業務として作った変更は、勤務先の許可を得てから送ってください。

## 開発の準備

```bash
git clone https://github.com/monou-jp/Hoicco.git
cd Hoicco
python3 -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python3 run_local.py --demo       # http://127.0.0.1:8080
python3 -m pytest                 # テスト
```

詳しくは [docs/development.md](docs/development.md) を参照してください。

## プルリクエストの決まりごと

1. `python -m pytest` が通ること。権限や表示範囲に関わる変更には、**見えてはいけない人に見えないこと** のテストを `tests/test_security.py` に追加してください。
2. 依存ライブラリは増やさない方針です（レンタルサーバの CGI でも動かすため）。どうしても必要な場合は Issue で相談してください。
3. JavaScript がなくても基本操作ができるようにしてください。インラインの `<script>` や `onclick=` は使えません（Content-Security-Policy で禁止しています）。
4. 画面の言葉は施設タイプで変わります。「園児」「保護者」などを直接書かず、`T.member` `T.guardian` などを使ってください（`hoicco/terms.py`）。
5. 新しいファイルの先頭には次を入れてください。

   ```python
   # SPDX-FileCopyrightText: 2026 門王 (monou.jp)
   # SPDX-License-Identifier: AGPL-3.0-or-later
   ```
6. テストやデモに使う名前・写真は架空のものにしてください。
7. 改行コードは LF、文字コードは UTF-8 です（`.editorconfig` / `.gitattributes` で設定済み）。

## 行動規範

相手への敬意を持って、建設的にやりとりしてください。現場の職員・保護者の立場からの意見も、技術的な意見と同じように大切にします。

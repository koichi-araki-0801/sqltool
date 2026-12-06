# SqlTool

SQL Server のオブジェクト（表・ビュー・プロシージャなど）をサーバー間で移行するデスクトップツールです。設計は `docs/superpowers/specs/2026-12-07-sqltool-design.md` にあります。

## 置き方

各自の端末の同じフォルダーに、`SqlTool.exe` と `appconfig.json` を置きます。起動すると、同じフォルダーに `logs\`（日ごとのログ）と `out\`（抽出とバックアップの出力）ができます。接続は Windows 認証だけで、ログイン画面はありません。

## appconfig.json

移行元（`sources`）と移行先（`targets`）のサーバーを並べます。見本は `appconfig.example.json` です。

```json
{
  "sources": [
    { "server": "SRV-DEV01" },
    { "server": "SRV-UAT01" }
  ],
  "targets": [
    { "server": "SRV-UAT01" },
    { "server": "SRV-PRD01", "production": true }
  ],
  "large_table_rows": 1000000
}
```

- `production`：`true` にしたサーバーは本番として扱い、実行の前に確認が出ます。
- `trust_server_certificate`：`true` にすると、サーバーの証明書を検証せずに接続します（ODBC Driver 18 で証明書の問題が出るときだけ）。
- `large_table_rows`：この行数を超える表は、大きな表として扱います（既定は 1000000）。

## 端末に要るもの

- SQL Server の ODBC ドライバー。「ODBC Driver 18 for SQL Server」「ODBC Driver 17 for SQL Server」「SQL Server」の順に、端末にある最初のものを使います。
- bcp コマンドラインツール（PATH に通っていること）。

## ビルド

PowerShell から流します（Git Bash では PATH の OpenSSL を拾うことがあるため）。

```powershell
uv run python scripts/build.py            # dist\SqlTool.exe（onefile）
uv run python scripts/build.py --onedir   # dist\SqlTool\（onedir）
```

ビルドは隔離した `.venv-build` で行い、終わると exe の大きさと SHA-256 を表示します。`QT_QPA_PLATFORM=offscreen` で `dist\SqlTool.exe --smoke` を流すと、窓を出さずに画面を読み込み、警告が 0 件なら終了コード 0 で終わります。

自前ポータル（`selfportal/client`）のビルドとの違いは、QML を Qt のリソースにせず、`qml\` をファイルのまま exe に同梱することです。`gen_qml_rc.py` の手順はありません。

## 試験

メモリの少ない端末でも流せるよう、単体試験と結合試験は分けて流します。Git Bash から流してください。

```bash
uv run pytest -q          # 単体試験（LocalDB を使わない）
uv run pytest -q -m db    # 結合試験（LocalDB の MSSQLLocalDB を使う）
```

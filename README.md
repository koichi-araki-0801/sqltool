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

## できないこと（範囲の外）

- 表のスクリプトに、外部キーとチェック制約は出しません。
- 別名の型（ユーザー定義のデータ型）は、元の型に展開して書きます。
- SPARSE・ROWGUIDCOL・テンポラル表・パーティション・索引のオプション（FILLFACTOR など）は書きません。
- 列の照合順序（COLLATE）は、移行元の DB の既定の照合順序と比べ、違うときだけ書きます。
- データ入替の間、グローバル一時表（`##swap_…`）は tempdb を使えるほかの利用者からも見えます。

## ビルドと試験に要るもの

- [uv](https://docs.astral.sh/uv/) と Python 3.13（`uv` が `pyproject.toml` の版をそろえます）。
- 結合試験には、LocalDB（`sqllocaldb`）と `sqlcmd` も要ります。

## ビルド

`scriptsuild.bat` をダブルクリックするか、PowerShell から流します（Git Bash では PATH の OpenSSL を拾うことがあるため）。`build.bat` は引数（`--onedir`・`--clean`）をそのまま `build.py` に渡します。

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
uv run pytest -q -m db    # 結合試験（LocalDB のインスタンス sqltool_src・sqltool_dst を作って使う）
```

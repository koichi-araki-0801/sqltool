# SqlTool

SQL Server のオブジェクト（表・ビュー・プロシージャなど）をサーバー間で移行するデスクトップツールです。設計は `docs/superpowers/specs/2026-12-07-sqltool-design.md` にあります。

## 置き方

ビルドでできた `dist\SqlTool\` フォルダー（`SqlTool.exe` と `_internal\`）を、各自の端末にフォルダーごと写します。`appconfig.json` は `SqlTool.exe` の隣に置きます。起動すると、同じフォルダーに `logs\`（日ごとのログ）と `out\`（抽出とバックアップの出力）ができます。接続は Windows 認証だけで、ログイン画面はありません。

新しい版にするときは、`SqlTool.exe` と `_internal\` だけを差し替えます。`_internal\` は、古いものを消してから新しいものを写します（上書きでは古いファイルが残るため）。`appconfig.json`・`logs\`・`out\` はそのまま残します。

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
  ]
}
```

- `production`：`true` にしたサーバーは本番として扱い、実行の前に確認が出ます。
- `trust_server_certificate`：`true` にすると、サーバーの証明書を検証せずに接続します（ODBC Driver 18 で証明書の問題が出るときだけ）。
- `cascade_checked`：「データ削除」の前に、行を消すと連鎖して消える表（`ON DELETE CASCADE` などの外部キー）が無いことを確かめます。ビューにだけ権限があるアカウントのように、確かめる権限（`VIEW DEFINITION`）が無いときは、ERROR で止まります。DB の管理者に無いことを確かめたら、移行先のサーバーに `true` を書くと流せます（例：`{ "server": "SRV-UAT01", "cascade_checked": true }`）。この印はサーバーの全部の DB と、後から増えた表にも効きます。表を増やしたときは、もう一度確かめてください。

## 端末に要るもの

- SQL Server の ODBC ドライバー。「ODBC Driver 18 for SQL Server」「ODBC Driver 17 for SQL Server」「SQL Server」の順に、端末にある最初のものを使います。
- bcp コマンドラインツール（PATH に通っていること）。

## できないこと（範囲の外）

- 表のスクリプトに、外部キーとチェック制約は出しません。
- 別名の型（ユーザー定義のデータ型）は、元の型に展開して書きます。
- 列ストアなど、クラスター化・非クラスター化のほかの索引は作りません（反映のたびに WARN で名前を出し、抽出したファイルにはコメントで残します）。
- SPARSE・ROWGUIDCOL・テンポラル表・パーティション・索引のオプション（FILLFACTOR など）は書きません。
- 列の照合順序（COLLATE）は、移行元の DB の既定の照合順序と比べ、違うときだけ書きます。
- データ入替の間、グローバル一時表（`##swap_…`）は tempdb を使えるほかの利用者からも見えます。
- データ入替は、移行先の退避から確定（dry-run なら取り消し）まで、ほかの人がその表に書くのを待たせます。
- データ入替は文字の列を Unicode で運ぶので、char・varchar の列では、端末の一時ファイルと退避のファイルが元の 2 倍ほどの大きさになります。
- ビューのデータ入替は、ビューが 1 つの表をそのまま見せる形を前提にします（結合や WHERE で絞ったビューは見分けません）。
- IDENTITY 列のある表の上のビューは、裏の表に `IDENTITY_INSERT` を掛ける権限（`ALTER`）が無いと入替できません（その旨の ERROR で飛ばします）。
- 本番の dry-run では、移行先がビューの入替は流さず、列と件数の確認だけを行います（裏の表のトリガーを確かめられないため）。

## 開発に要るもの

- Windows と Python 3.13。`py -3.13`（Python ランチャー）を優先し、ランチャーが無い端末では PATH の `python` を使います（3.13 系でなければ止まります）。
- 結合試験には、LocalDB（`sqllocaldb`）と `sqlcmd` も要ります。

作りは python-tools（pdftosvg・graph-editor）にそろえています。設計は `docs/superpowers/specs/2026-12-07-sqltool-build-design.md` にあります。

| bat | すること |
|---|---|
| `setup-dev.bat` | 開発用の `.venv` を作り、`requirements.txt` と `dev-requirements.txt` を入れる。`--clean` で作り直す |
| `run.bat` | `.venv` の Python で、ソースのまま起動する |
| `scripts\build.bat` | ビルド用の `.venv-build` を作り、`dist\SqlTool\` を作る |

最初に一度 `setup-dev.bat` を流します。2 回目からは、requirements が変わっていなければ導入を省きます。`run.bat` と `build.bat` は、`.venv` が無いときや、requirements が `.venv` を作ったときから変わっているとき（`.venv\sqltool-setup.json` の記録と比べます）は、`setup-dev.bat` の実行を促して止まります。グローバルの Python では動きません。

版は、間接の依存も含めて全部を `requirements.txt`（exe に入れるものと PyInstaller）と `dev-requirements.txt`（試験だけに使うもの）に `==` で書いています。

## ビルド

`scripts\build.bat` をダブルクリックします。引数はそのまま `scripts\build.py` に渡ります。

```bat
rem dist\SqlTool\ を作る
scripts\build.bat
rem .venv-build・build\・dist\SqlTool\ を作り直してから作る
scripts\build.bat clean
rem 最後に止まらない
scripts\build.bat --no-pause
```

ビルドは隔離した `.venv-build` で行い、PyInstaller の設定は `packaging\sqltool.spec` です。`.venv-build` は `requirements.txt` が変わっていなければ使い回し、変わっていれば作り直します（`.venv-build\sqltool-build.json` の記録と比べます）。出来上がりは onedir（`dist\SqlTool\SqlTool.exe` と `_internal\`）です。ビルドの後で、できた exe を `--smoke` で起動し（窓を出さずに画面を読み込みます）、QML の警告が 0 件でなければビルドを失敗にします。PyInstaller の出力の全文は `build\build.log` に残ります。

QML は Qt のリソースにせず、`qml\` をファイルのまま `_internal\` に同梱します。

## 試験

メモリの少ない端末でも流せるよう、単体試験と結合試験は分けて流します。

```bat
rem 単体試験（LocalDB を使わない）
.venv\Scripts\python.exe -m pytest -q
rem 結合試験（LocalDB のインスタンス sqltool_src・sqltool_dst を作って使う）
.venv\Scripts\python.exe -m pytest -q -m db
```

CI と Git のフックは置いていません。試験は手元で流します。

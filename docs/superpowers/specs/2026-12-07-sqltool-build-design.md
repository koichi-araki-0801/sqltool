# SqlTool のビルドと開発環境を python-tools の形にする（設計）

## 目的

SqlTool のビルドと開発環境を、`python-tools`（pdftosvg・graph-editor）と同じ使い方にそろえる。今は自前ポータルの作り（uv・`pyproject.toml`・onefile）を写しているが、利用者が想定していたのは python-tools の形（`setup-dev.bat`・`run.bat`・`scripts\build.bat`・`requirements.txt`・onedir）だった。

## 決めたこと（2026-12-07、dig で確認）

- リポジトリは sqltool のまま（非公開）。python-tools には入れない。
- 写す範囲は「入口と依存の形」と「venv の鮮度の検査」まで。requirements の書き方の検査・venv の中身の分離の検査・Git フック・CI は持ち込まない。
- 版は、間接の依存も含めて全部を `requirements.txt`・`dev-requirements.txt` に `==` で書く（今の `uv.lock` の版を写す）。ハッシュは固定しない。
- 出来上がりは onedir（`dist\SqlTool\`）。配るときはフォルダごと写す。更新は `SqlTool.exe` と `_internal\` だけを差し替え、`appconfig.json`・`logs\`・`out\` は残す。
- SHA-256 の表示はやめる。
- CI とフックは置かない。試験は手元で流す。

## 検討した案

- **写す範囲**：入口と依存の形だけ／それに鮮度の検査を足す／共有の基盤をまるごと写す（約 1,000 行）。鮮度の検査までを選んだ。python-tools と同じく、venv が古いまま動くことを防ぐため。共有の基盤まるごとは、複数ツール用の作りが単体のリポジトリでは無駄になるので採らない。
- **版の固定**：直接の依存だけ（python-tools と同じ）／全部 `==`／全部 `==` とハッシュ。全部 `==` を選んだ。今の `uv.lock` の再現性を落とさないため。
- **配り方**：zip とその SHA-256／フォルダごとで中身だけ差し替え／別名のフォルダに置き直し。フォルダごとで中身だけ差し替えを選んだ。

## 作り

### ファイル

| ファイル | 役目 |
|---|---|
| `setup-dev.bat` | `scripts\setup_dev.py` を流す入口。`--clean` を渡せる |
| `run.bat` | 開発用の `.venv` の Python で `run.py` を起動する。`pushd "%~dp0"`（UNC パスに対応）。`.venv` が無いか古ければ、`setup-dev.bat` の実行を促して止まる |
| `scripts\build.bat` | 開発用の `.venv` を確かめてから `scripts\build.py` を流す。引数はそのまま渡す |
| `scripts\setup_dev.py` | 基になる Python（`py -3.13`、無ければ PATH の `python`）が 3.13 系かを確かめ、`.venv` を作り、`requirements.txt` と `dev-requirements.txt` を pip で入れる。成功したら stamp（`.venv\sqltool-setup.json`）に 2 つのファイルのダイジェストを書く。stamp が今のファイルと一致すれば導入を省き、一致しなければ `.venv` を消して作り直す。`--clean` で必ず作り直す |
| `scripts\dev_venv.py` | 鮮度の判定。`--check` で stamp と今のファイルを比べ、ずれていれば `setup-dev.bat` の実行を促して終了コード 1。ダイジェストは、コメント行・空行・行内コメント・前後の空白を除き、行を並べ替えてから取る（python-tools の `dev_venv.py` と同じ規則） |
| `scripts\build.py` | 標準ライブラリだけを使う。基になる Python から `.venv-build` を作り、`requirements.txt` を入れ、`packaging\sqltool.spec` で PyInstaller を呼ぶ。位置引数 `clean` で `.venv-build`・`build\`・`dist\SqlTool\` を作り直す。`--no-pause` で最後の pause を省く。ビルドの後に `dist\SqlTool\SqlTool.exe --smoke`（offscreen）を流し、失敗ならビルドを失敗にする |
| `packaging\sqltool.spec` | onedir だけ。パスは `SPECPATH\..` を基準にする。upx は今と同じく使わない |
| `packaging\spec_keep.py` | 今の `spec_keep.py` を移す（中身は変えない） |
| `run.py` | 今の `run_sqltool.py` を改名する |
| `requirements.txt` | exe に入れる依存と pyinstaller を、間接の依存も含めて `==` で書く |
| `dev-requirements.txt` | pytest・pytest-qt と、その間接の依存を `==` で書く。`.venv-build` には入れない |
| `pyproject.toml` | pytest の設定（markers・addopts）と `requires-python` だけを残す。uv の節は消す |

消すもの：`uv.lock`、`build-requirements.txt`、直下の `SqlTool.spec`・`spec_keep.py`、`run_sqltool.py`。

### 試験

- 単体：`.venv\Scripts\python.exe -m pytest -q`
- 結合：`.venv\Scripts\python.exe -m pytest -q -m db`
- 新しく試験するもの：`dev_venv` のダイジェストの規則（コメント・空行・行の順序では変わらず、版を変えると変わる）、stamp の一致・不一致・欠落の判定、`setup_dev` の Python の版の確認、`build.py` の引数の解釈。`tests/test_spec_keep.py` は import のパスだけを直す。

### 文書

README（置き方・ビルド・試験・要るもの）、既存の設計書（8 行目と 241 行目の onefile と uv の記述）、計画（7 行目）をこの形に合わせる。

## 範囲の外

- 自前ポータル（`euc-poc\selfportal\client`）は uv と onefile のまま残す。
- アプリのコードは変えない（`main.py` の `base_dir()`・`resource_dir()` は onedir でもそのまま動く）。

## 実装者に任せること

bat の文言、`build.py` のログの出し方、stamp の JSON のキー名。

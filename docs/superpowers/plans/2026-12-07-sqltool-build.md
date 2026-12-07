# SqlTool のビルドと開発環境を python-tools の形にする 実装計画

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** uv と onefile をやめ、`setup-dev.bat`・`run.bat`・`scripts\build.bat`・`requirements.txt`・onedir（python-tools の形）でビルドと開発ができるようにする。

**Architecture:** 標準ライブラリだけで書いた `scripts\dev_venv.py`（鮮度の判定）と `scripts\setup_dev.py`（`.venv` を作る）を、bat の薄い入口から呼ぶ。`scripts\build.py` は `.venv-build` を pip で作り、`packaging\sqltool.spec`（onedir）で PyInstaller を呼び、できた exe の `--smoke` を流す。

**Tech Stack:** Python 3.13（`py -3.13` または PATH の `python`）、venv、pip、PyInstaller 6.22.3、pytest。

**Spec:** `docs/superpowers/specs/2026-12-07-sqltool-build-design.md`

## Global Constraints

- 版は全部 `==`。`requirements.txt`：`et-xmlfile==2.0.0`、`openpyxl==3.1.5`、`pyodbc==5.5.0`、`PySide6-Essentials==6.12.1`、`shiboken6==6.12.1`、`pyinstaller==6.22.3`、`altgraph==0.17.5`、`packaging==26.4`、`pefile==2024.8.26`、`pyinstaller-hooks-contrib==2026.10`、`pywin32-ctypes==0.2.3`、`setuptools==84.2.1`。`dev-requirements.txt`：`pytest==9.2.0`、`pytest-qt==4.5.0`、`colorama==0.4.6`、`iniconfig==2.3.1`、`pluggy==1.7.0`、`pygments==2.21.0`、`typing-extensions==4.16.0`（`packaging` は `requirements.txt` 側にあるので書かない）。
- stamp は `.venv\sqltool-setup.json`。ダイジェストの規則は、コメント行・空行・行内コメント（` #` 以降）・前後の空白を除き、残った行を並べ替えて `\n` でつないだものの SHA-256。
- 出来上がりは `dist\SqlTool\SqlTool.exe` と `dist\SqlTool\_internal\`。SHA-256 は表示しない。
- upx は使わない。アプリのコード（`sqltool\`・`qml\`）は変えない。
- CI と Git フックは置かない。自前ポータルには触らない。
- コミットメッセージに Co-Authored-By・Claude-Session の行を付けない。

## Review Focus

1. `.venv` が無い・stamp が無い・requirements を書き換えた後：`run.bat`・`build.bat` は `setup-dev.bat` を促して止まり、グローバルの Python では動かない。
2. コメントや行の順序だけを直したとき：作り直しを求めない。版を変えたときは必ず求める。
3. フォルダのパスに空白や日本語があるとき：bat も build も動く（`%~dp0` を引用符で囲む）。
4. `py` ランチャが無い端末（この端末）：PATH の `python` に落ち、3.13 でなければ止まる。
5. ビルド後の `--smoke` が失敗したとき：build は 0 以外で終わる。

---

### Task 1: 依存の固定と開発用の .venv（setup_dev・dev_venv・setup-dev.bat）

**Files:**
- Create: `requirements.txt`, `dev-requirements.txt`, `scripts/dev_venv.py`, `scripts/setup_dev.py`, `setup-dev.bat`, `tests/test_dev_setup.py`
- Modify: `pyproject.toml`（uv の節と `[project]` の dependencies・`[dependency-groups]` を消し、`pythonpath = [".", "scripts"]`）, `.gitignore`（`.venv/`）

**Interfaces:**
- Produces（`scripts/dev_venv.py`）:
  - `REQUIREMENTS: tuple[str, ...] = ("requirements.txt", "dev-requirements.txt")`
  - `STAMP_NAME = "sqltool-setup.json"`
  - `file_digest(path: Path) -> str`
  - `current_digests(root: Path) -> dict[str, str]`（キーはファイル名）
  - `check(root: Path) -> str | None`（最新なら None、古ければ利用者向けの文）
- Produces（`scripts/setup_dev.py`）:
  - `find_base_python() -> list[str]`（`py -3.13` が動けば `["py", "-3.13"]`、無ければ `["python"]`）
  - `python_version(cmd: list[str]) -> tuple[int, int]`
  - `require_313(cmd: list[str]) -> None`（3.13 でなければ `SystemExit("Python 3.13 が要ります（見つかったのは 3.x）")`）
  - `main(argv: list[str] | None = None) -> int`（`--clean`）

- [ ] **Step 1: 失敗する試験を書く**（`tests/test_dev_setup.py`）

```python
def test_digest_ignores_comments_blank_lines_and_order(tmp_path):
    a = tmp_path / "a.txt"; b = tmp_path / "b.txt"
    a.write_text("# head\nfoo==1.0\n\nbar==2.0  # why\n", encoding="utf-8")
    b.write_text("bar==2.0\r\nfoo==1.0\r\n", encoding="utf-8")
    assert dev_venv.file_digest(a) == dev_venv.file_digest(b)

def test_digest_changes_with_version(tmp_path):
    a = tmp_path / "a.txt"; a.write_text("foo==1.0\n", encoding="utf-8"); d1 = dev_venv.file_digest(a)
    a.write_text("foo==1.1\n", encoding="utf-8")
    assert dev_venv.file_digest(a) != d1

def test_check_missing_venv_stale_and_fresh(tmp_path):
    for n in dev_venv.REQUIREMENTS: (tmp_path / n).write_text("x==1\n", encoding="utf-8")
    assert "setup-dev.bat" in dev_venv.check(tmp_path)            # .venv が無い
    (tmp_path / ".venv").mkdir()
    assert "setup-dev.bat" in dev_venv.check(tmp_path)            # stamp が無い
    (tmp_path / ".venv" / dev_venv.STAMP_NAME).write_text(json.dumps(dev_venv.current_digests(tmp_path)), encoding="utf-8")
    assert dev_venv.check(tmp_path) is None                       # 最新
    (tmp_path / "requirements.txt").write_text("x==2\n", encoding="utf-8")
    assert "setup-dev.bat" in dev_venv.check(tmp_path)            # 版が変わった

def test_require_313_rejects_other_versions(monkeypatch):
    monkeypatch.setattr(setup_dev, "python_version", lambda cmd: (3, 12))
    with pytest.raises(SystemExit, match="3.13"):
        setup_dev.require_313(["python"])

def test_find_base_python_falls_back_to_python(monkeypatch):
    monkeypatch.setattr(setup_dev.shutil, "which", lambda name: None)
    assert setup_dev.find_base_python() == ["python"]

def test_pinned_files_have_only_exact_pins():
    for n in dev_venv.REQUIREMENTS:
        for line in dev_venv.normalized_lines((ROOT / n).read_text(encoding="utf-8")):
            assert re.fullmatch(r"[A-Za-z0-9_.\-]+==[A-Za-z0-9_.]+( ;.*)?", line), line
```

（`dev_venv.normalized_lines(text: str) -> list[str]` も公開する。）

- [ ] **Step 2: 試験が落ちることを確かめる** — Run: `uv run pytest tests/test_dev_setup.py -q` / Expected: import の失敗で FAIL
- [ ] **Step 3: `requirements.txt`・`dev-requirements.txt`（Global Constraints の版、先頭に用途のコメント）、`scripts/dev_venv.py`、`scripts/setup_dev.py`、`setup-dev.bat`（`chcp 65001`、`scripts\setup_dev.py` を基になる Python で流す。`py -3.13` が無ければ `python`。引数を渡す。失敗時は pause）を書く。** `setup_dev.main` は、`--clean` でなく `dev_venv.check` が None なら「.venv は最新です」で 0。そうでなければ `.venv` を消し、`<基> -m venv .venv`、`.venv\Scripts\python -m pip install -r requirements.txt -r dev-requirements.txt`、成功したら stamp を書く。`pyproject.toml` と `.gitignore` を直す。
- [ ] **Step 4: 試験が通ることを確かめる** — Run: `uv run pytest tests/test_dev_setup.py -q` / Expected: PASS
- [ ] **Step 5: 実際に .venv を作る** — Run: `cmd //c setup-dev.bat`、続けて `.venv/Scripts/python.exe scripts/dev_venv.py --check; echo $?` / Expected: 導入が通り、`0`。もう一度 `setup-dev.bat` を流すと「最新です」で導入を省く。
- [ ] **Step 6: 新しい .venv で全試験** — Run: `.venv/Scripts/python.exe -m pytest -q` と `-m db` / Expected: 単体・結合とも全件 PASS
- [ ] **Step 7: コミット** — `git commit -m "build: pin dependencies in requirements files and add setup-dev"`

### Task 2: run.bat と run.py

**Files:**
- Rename: `run_sqltool.py` → `run.py`
- Create: `run.bat`
- Modify: `tests/` で `run_sqltool` を参照しているところ（あれば）

- [ ] **Step 1: `git mv run_sqltool.py run.py`、`run.bat` を書く**（`pushd "%~dp0"`、`.venv\Scripts\python.exe` が無ければ `setup-dev.bat` を促して pause・終了コード 1、`scripts\dev_venv.py --check` が失敗なら pause・1、`.venv\Scripts\pythonw.exe run.py` で起動して窓を残さない）
- [ ] **Step 2: 確かめる** — Run: `QT_QPA_PLATFORM=offscreen .venv/Scripts/python.exe run.py --smoke` / Expected: `smoke: QML の警告 0 件`、終了コード 0。`.venv` を一時的に別名にして `cmd //c run.bat < nul` を流すと、促す文を出して 1 で終わる（確かめたら元に戻す）。
- [ ] **Step 3: コミット** — `git commit -m "build: add run.bat and rename the entry point to run.py"`

### Task 3: onedir のビルド（packaging・build.py・build.bat）と uv の片付け

**Files:**
- Move: `SqlTool.spec` → `packaging/sqltool.spec`、`spec_keep.py` → `packaging/spec_keep.py`
- Modify: `packaging/sqltool.spec`（onedir だけ。`ROOT = os.path.dirname(SPECPATH)` を基準に `run.py`・`qml`・`licenses`・`resources/sqltool.ico` を指す）、`scripts/build.py`（書き直し）、`scripts/build.bat`、`pyproject.toml`（`pythonpath` に `packaging`）、`tests/test_spec_keep.py`（変えずに通ること）
- Delete: `uv.lock`、`build-requirements.txt`
- Test: `tests/test_build_script.py`

**Interfaces:**
- Produces（`scripts/build.py`）: `parse_args(argv: list[str]) -> argparse.Namespace`（位置引数 `clean` は任意、`--no-pause`）、`main(argv: list[str] | None = None) -> int`

- [ ] **Step 1: 失敗する試験を書く**（`tests/test_build_script.py`）

```python
def test_parse_args():
    a = build.parse_args([]); assert not a.clean and not a.no_pause
    a = build.parse_args(["clean", "--no-pause"]); assert a.clean and a.no_pause

def test_spec_is_onedir_only():
    text = (ROOT / "packaging" / "sqltool.spec").read_text(encoding="utf-8")
    assert "COLLECT(" in text and "ST_ONEDIR" not in text and "upx=True" not in text

def test_no_uv_leftovers():
    assert not (ROOT / "uv.lock").exists() and not (ROOT / "build-requirements.txt").exists()
    assert "uv" not in (ROOT / "scripts" / "build.py").read_text(encoding="utf-8").split()
```

- [ ] **Step 2: 落ちることを確かめる** — Run: `.venv/Scripts/python.exe -m pytest tests/test_build_script.py -q` / Expected: FAIL
- [ ] **Step 3: 書く。** `build.py` は標準ライブラリだけで、`setup_dev.find_base_python()`・`require_313()` を使う（`sys.path` に `scripts` を足して import）。`clean` なら `.venv-build`・`build`・`dist\SqlTool` を消す。`.venv-build` が無ければ作り、`pip install -r requirements.txt`。`<.venv-build>\Scripts\python -m PyInstaller packaging\sqltool.spec --noconfirm --clean --distpath dist --workpath build` を流し、出力を `build\build.log` に書く。`ST_COLLECTED_BYTES` の行があれば大きさを表示。続けて `QT_QPA_PLATFORM=offscreen` と `QT_QPA_FONTDIR` を付けて `dist\SqlTool\SqlTool.exe --smoke` を流し、0 以外ならその出力を見せて失敗。最後にフォルダの合計の大きさを表示。`--no-pause` でなければ最後に `input()` で止まる。`build.bat` は `.venv` の確認（Task 2 の `run.bat` と同じ）をしてから `.venv\Scripts\python.exe scripts\build.py %*`。
- [ ] **Step 4: 試験が通る** — Run: `.venv/Scripts/python.exe -m pytest -q` / Expected: 全件 PASS（`test_spec_keep.py` を含む）
- [ ] **Step 5: 実際にビルドする（PowerShell）** — Run: `scripts\build.bat clean --no-pause` / Expected: `dist\SqlTool\SqlTool.exe` ができ、smoke が通り、0 で終わる
- [ ] **Step 6: コミット** — `git commit -m "build: build an onedir SqlTool with pip and packaging/sqltool.spec, drop uv"`

### Task 4: 文書をそろえる

**Files:**
- Modify: `README.md`（置き方：`SqlTool\` フォルダごと置き、`appconfig.json` は `SqlTool.exe` の隣。更新は `SqlTool.exe` と `_internal\` だけを差し替える。要るもの：Python 3.13〈`py -3.13` か PATH の `python`〉。ビルド：`scripts\build.bat`〈`clean`・`--no-pause`〉。試験：`setup-dev.bat` の後に `.venv\Scripts\python.exe -m pytest -q`・`-m db`。CI とフックは置かない）、`docs/superpowers/specs/2026-12-07-sqltool-design.md`（onefile と uv の記述を onedir と pip に。新しい設計書を指す）、`docs/superpowers/plans/2026-12-07-sqltool.md`（7 行目に、ビルドは後の計画で onedir と pip に替えたと注記）

- [ ] **Step 1: 書き直す。** `grep -rn "uv run\|onefile\|uv.lock\|run_sqltool\|SHA-256" README.md docs/` で残りが無いこと（新旧の設計書・計画の経緯の記述は除く）を確かめる
- [ ] **Step 2: コミット** — `git commit -m "docs: describe the python-tools style setup, build and onedir layout"`

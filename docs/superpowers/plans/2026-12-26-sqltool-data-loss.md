# sqltool：データを失う経路を閉じる 実装計画

> 作業する人へ：`superpowers:executing-plans` で 1 タスクずつ進めます。手順はチェックボックスで追います。

**Goal:** `sqltool` の検査の指摘 15 件（`11-A1`〜`11-A15`）を直し、PR #2 をマージできる状態にする。

**Architecture:** 入替の手順を「確かめる → 一時表を作る → 移行元を運ぶ → 移行先に共有ロックを掛ける → 退避 → 入れ替える」の順に組み直す。どの行を流すかの判定は `jobs.plan_steps` に集め、IDENTITY とトリガーの印は移行先から読む。ファイル名の重なりは 1 つの関数で防ぐ。

**Tech Stack:** Python 3.13、pyodbc、bcp、PySide6（QML）、pytest（`-m db` は LocalDB の `sqltool_src`・`sqltool_dst`）

**Spec:** `docs/superpowers/specs/2026-12-07-sqltool-design.md` の 4.2・8.6 と `2026-12-25-view-swap-design.md`。この計画の決定で 4.2・8.6 と、ビューの設計書の 5.3 を直す。

## 実測で確かめた前提（2026-12-26、LocalDB の一時 DB。後始末済み）

| 確かめたこと | 結果 |
|---|---|
| `ON DELETE CASCADE` の親を `DELETE` | 子の行も消えた。設計書 8.6 の「失敗する」は誤り |
| `bcp -n` で照合順序 Latin1 の `café` を往復 | `cafe` に変わった。`-N` では残った。日本語はどちらも残った |
| `NULL` を `NOT NULL` の列へ `bcp in` | 終了コード 1 で止まった。黙って落ちる形は再現していない |
| `WITH (TABLOCK, HOLDLOCK)` を掛けた後の `bcp out` | 別接続でも読めた。他人の `INSERT` は待たされ、自分の `DELETE` は通った。ビュー越しでも裏の表に掛かった |
| 実行中の SQL に別スレッドから `cursor.cancel()` | 0.5 秒で `HY008` で戻った。包んでいない文には効かない |
| 親の表かビューにだけ権限のある利用者 | 外部キーは 0 行に見えるのに、`DELETE` で子の行は消えた。`VIEW DEFINITION` の権限が無いと、連鎖の有無は確かめられない |
| 別接続が移行先を `TABLOCKX` で持つ間の `SELECT TOP 0 * INTO ##…` | これも待たされた |

## Global Constraints

- 作業は `feat/view-swap` の上で行う。push は最後に 1 回、承認を得てから。
- ロックの待ちに上限を設けない（設計書 8.6）。大きな表の警告と実行前の確かめ直しは復活させない（2026-12-25 に廃止）。
- 制約とトリガーを止めたり外したりしない。
- ビューにだけ権限のある利用者が使える状態を保つ（`2026-12-25-view-swap-design.md`）。
- 連鎖削除を確かめられないときは止める。`appconfig.json` のサーバーに `"cascade_checked": true` があれば流す（2026-12-26 ユーザー決定）。
- `db` の印の付いた試験は既定で外れる。必ず `-m db` を付けて流す：`.venv\Scripts\python.exe -m pytest <ファイル> -m db -q -k <名前>`。
- 動きを変えたタスクは、同じコミットで設計書と README の該当箇所も直す。
- コミット文は英語の `type: summary`（今の履歴に合わせる）。署名行は付けない。
- テストは、変更したファイルに関係する分だけを各タスクで流し、全体（`pytest` と `pytest -m db`）は最後に 1 回。

## Review Focus

- 移行先が重なる行：データ削除ありなら後の行を流さない。追加だけなら両方流し、退避はどちらも残る（Task 1・2）。
- 権限の足りない利用者：連鎖削除を確かめられないとき、親の表が見えていても止まる。印があれば流れる（Task 4）。
- ロックを待っている間の中止：1 秒以内に戻り、移行先は元のまま（Task 5）。
- bcp の「何行」の行が英語でも日本語でも読める。読めなければエラーで止まる（Task 3）。
- dry-run でも、退避とロックの順番が本実行と同じ（Task 4）。

## 画面とログに出る文の変更（承認に含めてください）

| 場面 | 出す文 |
|---|---|
| 移行先が重なる（データ削除あり） | WARN「{移行元}：移行先 {移行先} を同じ実行で先に入れ替えるため、この行の入替を飛ばします」 |
| 連鎖削除のある表（データ削除あり） | ERROR「{表}：削除すると {子の表} の行も消える（または NULL になる）ため入替しません」 |
| 連鎖削除を確かめられない（印なし） | ERROR「{移行先}：削除で連鎖して消える表があるか、権限が無く確かめられないため入替しません。DB の管理者に無いことを確かめたら、appconfig.json のこのサーバーに "cascade_checked": true を書いてください」 |
| 同じ（印あり） | INFO「{移行先}：連鎖して消える表の確認は、設定（cascade_checked）により省きました」 |
| 運んだ行数が合わない | ERROR「{表}：運んだ行数が合いません（移行元 {n} 行・取り込み {m} 行）」 |
| COMMIT の応答が無い | ERROR「{表}：確定したかどうか分かりません。移行先の件数を確かめてください：{理由}」 |
| 同じ移行元が 2 行ある | 移行先も同じなら WARN「{移行元}：同じ行が 2 つあるため、後の行を使いません」、移行先が違えば ERROR「{移行元}：移行先の違う行が 2 つあります」 |
| 未対応の索引 | WARN「{表}：未対応の索引は作りません（{索引名}）」 |
| Excel の前方一致の印が読めない（読み込み全体を止める） | ERROR「{行番号} 行目：前方一致の印「{値}」を読めません（○ か空欄にしてください）」。空欄・`×`・`0`・`FALSE`・`N`・`NO` は「前方一致でない」と読む |

---

### Task 1: 流す行の判定（`11-A2` の前半・`A3`・`A11`、`B3`・`B4`）

**Files:** Modify `sqltool/catalog.py`（`Target`・`_build`）、`sqltool/jobs.py`（`plan_steps`・`attach_dst_info`・`_base_item`・`_item`）／Test `tests/test_runner.py`

**Interfaces — Produces:** `Target.has_identity`・`has_trigger` は移行元の印だけを表す（対象の確認の表示に使う）。末尾に既定値つきで `dst_identity: bool = False`・`dst_trigger: bool = False`・`src_base: ObjName | None = None` を足す。`attach_dst_info` は表とビューの両方に付ける。

決め方：
- 本番の dry-run で「確認」にするのは、`dst_identity`・`dst_trigger` のどちらかが真か、`dst_kind` が None（無い・読めない）のとき。移行元の印は見ない（ビューの設計書 5.5 の決まりを、表の行にも広げる）。
- 移行元が表で `dst_kind` が None の行には、「IDENTITY・トリガーのある表」の WARN を出さない（移行元がビューの行の、今ある WARN は残す）。無い表は `check_table` が、読めない表は `attach_dst_info` が、それぞれ理由を出す。
- 本番でない dry-run の「IDENTITY の現在値は進みます」も `dst_identity` で決める。
- 移行先の重なりは、データ削除ありのときだけ後の手順を飛ばす。「後」は手順の順（反映を選ぶと依存の順）。表の比較はすべて `_table_key` を使う。
- ビューの「同じ実行で同じ裏の表」の既存の扱い（追加だけでも飛ばす）は変えない。

- [x] 失敗するテストを書く
  - `test_plan_same_dst_with_delete_skips_later`：`T1→X`・`T2→X`、`delete=True` → 手順は `入替 T1` だけ、WARN 1 件。`T2→x`（大小違い）でも同じ
  - `test_plan_same_dst_append_keeps_both`：`delete=False` → 手順は 2 件、WARN なし
  - `test_plan_prod_dry_run_uses_dst_flags`：移行元の印なし・`dst_trigger=True` → `確認`。移行元の印あり・移行先の印なし → `入替`。`dst_kind=None` → `確認` で WARN なし
  - `test_plan_same_table_ignores_case`：同じサーバーで `A.dbo.Fee → a.dbo.fee` → 手順なし、「同じ表です」の WARN。移行元のビューの裏の表が移行先のときも同じ
- [x] 試験の組み立て関数 `_t` に `dst_identity`・`dst_trigger` を足す。移行元の印を前提にした既存の試験（`test_plan_prod_dry_run_skips_identity_and_trigger`・`test_plan_prod_not_dry_run_keeps_identity`・`test_plan_nonprod_identity_warning`・`test_plan_prod_dry_run_view_to_table_uses_table_flags`）は、印を `dst_*` に書き替え、表の行には `dst_kind="表"` を渡す
- [x] `.venv\Scripts\python.exe -m pytest tests/test_runner.py -q` で、新しい 4 件が落ちることを見る → 実装する → 全件が通ることを見る
- [x] 設計書 8.6 に「移行先が重なる行」と「印は移行先から読む」を書く
- [x] `git commit -m "fix: decide swaps from the target's own flags and refuse a second replace of one table"`

### Task 2: 退避と抽出のファイルを上書きしない（`11-A2` の後半）

**Files:** Modify `sqltool/model.py`、`sqltool/transfer.py`、`sqltool/apply.py`（`_write_backup`）、`sqltool/catalog.py`（`write_extract`）／Test `tests/test_names.py`、`tests/test_swap.py`

**Interfaces — Produces:** `model.unused_path(path: Path) -> Path`。無ければそのまま、あれば `名前_2.拡張子`、`_3`…の最初に空いているもの。

- [x] 失敗するテスト：`test_unused_path`（`a.bcp` があれば `a_2.bcp`、両方あれば `a_3.bcp`。Windows で `A.bcp` と `a.bcp` は同じとみなす）、`test_swap_twice_keeps_both_backups`（db。同じ移行先へ追加を 2 回 → `backup` に 2 ファイル。1 つ目を `bcp in` で一時表へ戻すと、最初の件数になる）
- [x] 落ちることを見る → 実装する（3 か所の書き込みで使う）→ 通ることを見る
- [x] `git commit -m "fix: never overwrite a backup or an extracted script"`

### Task 3: bcp の文字と行数（`11-A4`・`A7`）

**Files:** Modify `sqltool/transfer.py`（`out_cmd`・`in_cmd`・`run_bcp`）／Test `tests/test_bcp.py`、`tests/test_swap.py`

**Interfaces — Produces:** `run_bcp(cmd, cancel) -> int`（運んだ行数。読めなければ `BcpError("bcp の出力から行数を読めません")`）。`copied_rows(text: str) -> int | None` は、数字で始まる最後の行の数字を返す。

- [x] 失敗するテスト：`test_out_cmd`・`test_in_cmd` の期待値を `-n` から `-N` に替える。`test_copied_rows`（`"1000 rows sent to SQL Server. Total sent: 1000\n1234 rows copied."` → 1234、`"1234 行コピーされました。"` → 1234、`""` → None）。`test_swap_keeps_non_cp932_text`（db。Latin1 の `café` が残る）。`test_swap_row_count_mismatch_is_error`（db。`run_bcp` の戻り値だけを差し替えて、移行元 100・取り込み 90 → ERROR、移行先は元のまま）
- [x] 落ちることを見る → 実装する。`swap_table` で「移行元の out」と「一時表の件数」を比べる（退避の件数は、ロックが入る Task 4 で比べる）→ 通ることを見る。設計書 4.2 とビューの設計書 5.3 の `-n` を `-N` に直し、README に「文字の列は一時ファイルが最大 2 倍になる」と書く
- [x] `git commit -m "fix: carry text as Unicode and compare the number of rows bcp moved"`

### Task 4: 入替の順番・ロック・連鎖削除・COMMIT（`11-A1`・`A6`・`A13`、`B1`）

**Files:** Modify `sqltool/transfer.py`（`swap_table`・`check_table`）、`sqltool/catalog.py`、`sqltool/model.py`（`Server`・`_servers`）、`sqltool/jobs.py`（`run` から `check_table` へ `ops.delete` を渡す）、`appconfig.example.json`、`README.md`／Test `tests/test_swap.py`、`tests/test_config.py`、`tests/test_runner.py`、`tests/sql/seed_dst.sql`

**Interfaces — Consumes:** Task 3 の `run_bcp -> int`。
**Produces:**
- `model.Server.cascade_checked: bool = False`（`appconfig.json` の `cascade_checked`）
- `catalog.cascade_children(cur, table: ObjName | None) -> list[str] | None`。連鎖（`delete_referential_action <> 0`）する子の表の名前。1 つでも見えたら、その一覧を返す。1 つも見えないとき、その DB の `VIEW DEFINITION` の権限があれば `[]`、無ければ None。`table` が None（ビューの裏の表が 1 つに決まらない）か、裏の表の DB がつないでいる DB と違うなら None
- `transfer.cascade_problem(cur, dst: Server, t: Target, kind: str) -> tuple[str, str] | None`。止める理由（ERROR）か、設定で省いた知らせ（INFO）
- `check_table(src, dst, t, delete: bool, cancel: threading.Event)`。`swap_table` の引数と戻り値は変えない

- [x] 失敗するテスト
  - `test_cascade_children_needs_view_definition`（db）：管理者は子の名前を返す。`EXECUTE AS USER` で親の表にだけ権限のある利用者と、ビューにだけ権限のある利用者は、どちらも None。連鎖の無い表は管理者で `[]`
  - `test_swap_delete_with_cascade_child_is_error`（db）：子の行が 1 行も減らず、ERROR に子の表の名前が出る。`SET NULL` でも同じ。`delete=False` なら流れる
  - `test_swap_unverified_cascade_stops_unless_checked`（db。`cascade_children` を None に差し替える）：止まる。`cascade_checked=True` なら流れて INFO が出る。連鎖する子が見えているときは、印があっても止まる
  - `test_check_table_reports_cascade`（db）：`delete=True` の「確認」でも同じ ERROR が出る
  - `test_swap_blocks_other_writers_after_backup`（db）：退避の後に別接続の `INSERT`（`LOCK_TIMEOUT 500`）が失敗し、入替は成功する
  - `test_swap_carries_source_before_locking`（db）：移行元の `run_bcp` が動いている間は、別接続の `INSERT` が通る
  - `test_swap_commit_failure_says_unknown`：`commit` が例外を投げたとき「確定したかどうか分かりません」と出て、「ROLLBACK しました」と出ない
  - `test_config_cascade_checked`：省けば False、`true` で True、文字列なら設定の誤り
- [x] 落ちることを見る
- [x] 実装する。`swap_table` を 3 つの関数に分ける
  1. `_prepare`：列・型・IDENTITY・（データ削除ありなら）連鎖削除を確かめ、一時表を作って確定する。ビューの裏の表は、ここで `catalog.view_base` から引く（`Target.dst_base` には頼らない）
  2. `_carry`：移行元を出して一時表へ入れ、件数を比べる。移行先のロックはまだ持たない
  3. `_replace`：`SELECT COUNT(*) … WITH (TABLOCK, HOLDLOCK)` でロックを掛け（この件数が `before`）、退避し（`run_bcp` の行数が `before` と違えば止める）、DELETE・INSERT・件数の照合・COMMIT か ROLLBACK までを 1 つのトランザクションで行う
- [x] 通ることを見る。既存の `test_swap_fk_error_rolls_back` も通ること。bcp の順番に頼る既存の試験 2 件（`test_swap_cancel_during_bcp_in_drops_temp` の `["out", "out", "in"]` と、`test_cancel_rolls_back_current_table` の「3 回目」）は、新しい順に直す
- [x] 設計書を直す：4.2 の順番。8.6 の「外部キーで参照されている表は `DELETE` で失敗する」を「連鎖しない外部キーなら失敗する。連鎖するか、確かめられないときは止める」に。README に `cascade_checked` の書き方の例と、サーバー単位の印なので全 DB と後から増える表にも効くことを書く。dry-run でも退避から ROLLBACK まで移行先への書き込みが待たされることも書く
- [x] `git commit -m "fix: hold the target from backup to commit and refuse a delete that may cascade"`

### Task 5: 中止を実行中の SQL に効かせる（`11-A9`）

**Files:** Modify `sqltool/transfer.py`／Test `tests/test_swap.py`

**Interfaces — Produces:** `cancellable(cur, cancel: threading.Event)`（コンテキストマネージャー。中にいる間だけ見張り、`cancel` が立ったら `cur.cancel()` を呼ぶ。`HY008` は `_Cancel` に替える）。

- [x] 失敗するテスト（db）：`test_swap_cancel_while_waiting_for_lock`：別接続が移行先を `TABLOCKX, HOLDLOCK` で持ち、0.5 秒後に中止 → 2 秒以内に「中止しました」で戻り、移行先は元のまま。一時表を作る所で待つ場合、`_replace` のロックで待つ場合、`check_table` の件数で待つ場合の 3 通り。ロックを持つ側は 10 秒で必ず手放す（失敗しても試験全体を固めないため）
- [x] 落ちることを見る → 実装する。移行先と一時表に触る文（一時表の作成・ロック・DELETE・INSERT・件数の数え上げ）と、`check_table` の移行元・移行先の件数の数え上げをすべて包む。COMMIT は包まない（確定したか分からなくなるため）→ 通ることを見る
- [x] `git commit -m "fix: let the stop button cancel a running statement"`

### Task 6: 型の比べ方を 1 つにする（`11-A10`、`B2`）

**Files:** Modify `sqltool/catalog.py`、`sqltool/transfer.py`（`_type_text` を消す）／Test `tests/test_swap.py`、`tests/sql/seed_src.sql`・`seed_dst.sql`（`CREATE TYPE` を足す）

**Interfaces — Produces:** `catalog.type_text(name, length, precision, scale) -> str`（`_type_sql` と共用）。`transfer.column_types` は別名の型を元の型に展開する（`_COLUMNS` と同じ `LEFT JOIN sys.types bt ON bt.user_type_id = t.system_type_id`）。

- [x] 失敗するテスト（db）：移行元 `PhoneNo`（`nvarchar(20)` の別名）と移行先 `nvarchar(20)` は入替できる。同じ名前で `decimal(10,2)` と `decimal(20,4)` は型違いのエラー
- [x] 落ちることを見る → 実装する → 通ることを見る → `git commit -m "fix: compare alias types by their base type"`

### Task 7: 入力の読み方（`11-A5`・`A8`・`A15`、`B5` の `unbracket`）

**Files:** Modify `sqltool/catalog.py`（`resolve`）、`sqltool/jobs.py`（`resolve_ordered`）、`sqltool/model.py`、`qml/SqlTool/SqlToolPage.qml`／Test `tests/test_catalog.py`、`tests/test_rows.py`、`tests/test_qml_load.py`、`tests/test_names.py`、`tests/test_resolve_ordered.py`、`tests/test_bridge.py`（`resolve` の差し替えを `lambda conn_for, rows, warn=None:` に直す）

**Interfaces — Produces:** `resolve(connect_src, rows, warn: Callable[[str], None] | None = None)`。戻り値 `(targets, errors)` は変えない（2 つ組で受ける試験が 10 か所以上あるため）。

決め方：
- 同じ移行元が重なり、移行先も同じ → 最初の 1 件を使い、オブジェクトごとに WARN。
- 移行先が違う → ERROR。先に採った方も取り消し、どちらも流さない。「解決できなかった行」には 1 件と数える。前方一致で当たった表と、名指しの行が重なるときも同じ。
- 画面の `unbracket` は、中に `.`・`[`・前後の空白があれば角かっこを残す。`]` だけなら今までどおり外す（既存の試験 `[a]]b].dbo.t` → `a]b.dbo.t` を変えない）。

- [x] 失敗するテスト
  - `test_duplicates_keep_first_and_unsupported` を、上の決め方に合わせて直す。`test_duplicate_source_with_two_targets_is_error` を足す（前方一致と名指しの重なりも含む）
  - `test_prefix_truthy_values` に `〇`（U+3007）と `◯`（U+25EF）を足す。`test_prefix_unknown_mark_names_the_row`：`?` は「2 行目」を含む誤り
  - `DB.dbo.[x[1]]]` と `[ a ]` は角かっこが残る。`[TrustDB].[dbo].[Fee]` は外れる
- [x] 落ちることを見る → 実装する。`model.unbracket` は試験だけが使うので、その試験とともに消す → 通ることを見る
- [x] 設計書の「対象の解決」の節に、重なりの扱いを書く
- [x] `git commit -m "fix: report duplicate rows and keep brackets that change a name"`

### Task 8: SQL を書式なしで見せる（`11-A12`）

**Files:** Modify `qml/SqlTool/SqlDialogs.qml`、`SqlToolPage.qml`／Test `tests/test_qml_load.py`

- [x] 失敗するテスト：差分とログの `Text` に `+   WHERE a<b AND c>d` を入れ、`textFormat` が `Text.PlainText` で、表示の文字が元と同じ
- [x] 落ちることを見る → `textFormat: Text.PlainText` を付ける → 通ることを見る
- [x] `git commit -m "fix: show SQL as plain text"`

### Task 9: 未対応の索引（`11-A14`）

**Files:** Modify `sqltool/catalog.py`（`table_ddl`）、`sqltool/apply.py`、`README.md`／Test `tests/test_apply.py`、`tests/test_scripter.py`

**Interfaces — Produces:** `catalog.unsupported_indexes(conn, object_id: int) -> list[str]`

決め方：索引の名前のコメントを、比べる定義（`definition_script`）に入れない。残したままだと、反映の 2 回目から「表の定義が違う」になり、入替も飛ばされ続ける。抽出のファイル（`script_for`）には、今までどおりコメントを残す。

- [x] 失敗するテスト（db）：列ストア索引のある表を反映 → 状態は ok、WARN に索引名。もう一度反映 → 「同じ定義のため飛ばしました」で、WARN は毎回出る（移行先に索引が無いままのため）
- [x] 落ちることを見る → 実装し、README の「できないこと」に「列ストアなどの索引は作りません」を足す → 通ることを見る
- [x] `git commit -m "fix: warn when an index is not carried over"`

### Task 10: 全体の確認と引き渡し

- [x] `.venv\Scripts\python.exe -m pytest -q` と `-m db -q` を 1 回ずつ、独立プロセスで直列に流し、全件通ること
- [x] 別のエージェントに `origin/main..HEAD` を読ませ、指摘の採否を決める
- [x] 台帳の `11-A1`〜`A15` に結果を書く
- [x] この計画を `docs/superpowers/plans/2026-12-26-sqltool-data-loss.md` としてコミットする
- [x] push と PR #2 のマージは、それだけを聞いて承認を得てから行う

## 確かめられないこと

- 会社の SQL Server（版・権限・照合順序）での動き。LocalDB 2022 だけで確かめます。
- 大きな表で共有ロックを持つ時間。退避から COMMIT（dry-run なら ROLLBACK）まで、ほかの人の書き込みは待たされます。
- 日本語版の bcp の実際の出力。読めない形なら、行数を読めないエラーで止まります。
- 大文字と小文字を区別する照合順序の DB では、`Fee` と `fee` を同じ表とみなします（既存のビューの扱いと同じ前提）。
- 2 台の端末が同じ移行先を同時に入れ替えると、片方がデッドロックで失敗し、ROLLBACK されます。文は「入替に失敗しました」のままにします。

## 反対目線の点検（別のエージェント）の指摘と採否

20 件のうち 18 件を採りました。

| 指摘 | 採否 |
|---|---|
| 1・2 権限が足りないと連鎖を見落とす | 採用。再実測で確かめ、止める＋設定で許可、に決めた（ユーザー決定） |
| 3 一時表の作成が中止できず、試験が固まる | 採用。再実測で確かめた |
| 4 ロックを持つ時間が長い | 採用。移行元を運んだ後に掛ける |
| 5 未対応の索引で 2 回目から反映できない | 採用（Task 9） |
| 6 `resolve` の戻り値を変えると試験が落ちる | 採用。戻り値を変えない形にした |
| 7・8 印の読み先、`check_table` にも連鎖の確認 | 採用 |
| 9 `-m db` の指定漏れ | 採用 |
| 13〜17 試験の形、裏の表の引き方、角かっこ、偽の印、原稿 | 採用 |
| 18 部品の削除と背景の共通化は原因ではない | 一度は外したが、「基本的にすべて直す」というユーザーの方針（2026-12-26）により、この段階で直した |
| 19 同時に入れ替えるとデッドロック | コードは変えない。害が無いため、限界として書いた |
| 20 `-N` の大きさ、大小無視 | コードは変えない。限界として書いた |

2 回目の点検の 8 件（中 4・低 4）は、すべて採りました。重さ「高」以上の指摘は残っていません。未解決の論点もありません。

全体の計画への指摘（10〜12）の採否は、`改善計画.md` に書きました。

## 実装の後の点検と、計画から変えた所

別のエージェントの点検で、重大な指摘は無く、中 3 件・低 10 件が挙がった。すべて直した。計画に無かった変更：

- `plan_steps` を、飛ばす理由（`_skip_reason`）と、入替か確認か（`_swap_op`）の 2 つの関数に分けた（`11-B3`）。飛ばした行の移行先を「先に入れ替えた」と数えない。
- `Target.has_trigger` を消した。`cascade_children` は、隣の関数と同じく接続を受け取る。
- 別名の型は、型の権限が無い利用者でも読める形で引く。読めない型があれば止める。
- 退避が途中で失敗したら、そのファイルを消す。
- 対象の確認の IDENTITY の印も、移行先のものを出す。
- 使っていない部品（`ConfirmDialog`・`Card`）を消し、ダイアログの背景を 1 つにした（`11-B5`・`B6`）。見た目は、前後の画面を画素で比べて、ログの時刻のほかは同じ（影はこの比べ方では描かれない）。
- ログの文が、承認の一覧より 3 つ多い：「{移行先}：中止しました」（確認の手順の中止）、「{移行元}：移行元のビューの表を読めません：…」、「{移行先}：運んだ行数が合いません（移行先 {n} 行・退避 {m} 行）」。

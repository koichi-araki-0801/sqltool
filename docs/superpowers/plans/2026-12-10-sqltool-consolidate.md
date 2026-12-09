# sqltool ファイル統合計画（2026-12-10、レビュー反映版）

## 目的

小さいファイルが多すぎる状態を解消する。あわせて、将来 sqltool を別の PySide6 アプリへ「1 画面（タブ／ページ）」として取り込めるよう、取り込むための境界を作っておく。

利用者が挙げた困りごとは次の 4 つ。

- 探しにくい、ファイル間の行き来が多い
- import の連鎖が追いにくい
- AI やレビューで読むファイル数が多い
- 統合先へ取り込むのが面倒

## 決まっている前提（利用者の回答）

- 統合先は PySide6 の Qt6 アプリで、SelfPortal ではない。
- QML も統合の対象にする。
- SelfPortal から写した UI 部品は 1〜2 ファイルに寄せる。写し元との同期は手放す。
- 統合先では 1 画面（タブ／ページ）として組み込む。

## 対象

- 作業するのは `C:\Users\caads\sqltool` の main。作業ブランチ `refactor/consolidate` を新しく切る。
- `sqltool-impl`（feat/sqltool）には触らない。

## Python：17 ファイルを 7 ファイルにする

| 新ファイル | 取り込む旧モジュール | 行数（実測の合計） | Qt 依存 |
|---|---|---|---|
| `model.py` | names, sqltext, config, rows, logfile | 337 | なし |
| `catalog.py` | db, catalog, scripter | 375 | なし |
| `apply.py` | apply（import と呼び出しの書き換えだけ） | 211 | なし |
| `transfer.py` | bcp, swap | 312 | なし |
| `jobs.py` | runner, jobs | 372 | なし |
| `ui.py` | bridge, icons, `install()` | 約 290 | あり |
| `main.py` | 単体 exe の起動（字体、`--smoke`、`base_dir`／`resource_dir`、`create_engine`） | 約 80 | あり |

- 依存は一方向にする：model → catalog → apply → transfer → jobs → ui → main。実際の import を並べても循環しないことを確認済み。統合後のモジュールの中で、最上位の名前がぶつからないことも確認済み。
- **規則：関数は from-import しない。** 別モジュールの関数は `module.func` の形で呼び、同じモジュールの中は名前だけで呼ぶ。こうしておけば、試験の `monkeypatch.setattr(module, name)` が効く。クラスと定数は from-import してよい（例：`from sqltool.model import ObjName`）。今 from-import している関数（`quote`、`parse_name`、`like_prefix`、`validate`、`load_config`）は、この規則に合わせて書き換える。
- 統合して名前の意味があいまいになるものは改名する。
  - `bcp.run` → `transfer.run_bcp`（`jobs.run` との混同を避ける）
  - `sqltext.compare` → `model.compare_text`（`apply.compare` との混同を避ける）
  - `transfer.Cancelled`（公開）と `_Cancel`（内部）は役割が違うので、そのまま残す。
- 公開しているクラスの名前（Target、TargetRow、ObjName、Server、Bridge、Ops、Step、Summary など）は変えない。旧モジュール名の互換用 shim は置かない。
  - 消える旧モジュール（names、sqltext、config、rows、logfile、db、scripter、bcp、swap、runner、bridge、icons）を import すると、ImportError で落ちる。
  - 名前が残るモジュール（catalog、apply、jobs、main）は ImportError にならない。代わりに、統合後に無くなった属性へのアクセスが AttributeError で落ちる。
- 各手順では、試験だけでなく、まだ統合していない旧モジュール側の import も合わせて直す。
- Qt に依存しないことの試験は、子プロセスで確かめる。pytest-qt が先に PySide6 を読み込むので、同じプロセスでは確かめられない。子プロセスで `import sqltool.model, sqltool.catalog, sqltool.apply, sqltool.transfer, sqltool.jobs` を実行し、`sys.modules` に PySide6 が入っていないことを確かめる。

### 統合先との契約（ui.py の docstring に書く）

```python
def install(engine: QQmlEngine, resources: Path) -> None:
    """qml の import path と画像プロバイダ "sqltool-icon" を engine に登録する。"""
```

統合先がすること：

1. `install(engine, resources)` を呼ぶ。
2. `Bridge(config_path, log_dir, out_dir)` を作り、`SqlTool.SqlToolPage { backend: <その Bridge> }` に渡す。
3. 窓やタブを閉じる前に `page.requestClose()` を呼ぶ。
   - true が返ったら、そのまま閉じてよい。
   - false が返ったら、閉じずに `closeAllowed` の合図を待つ。処理中のときは、page が中止を出して止まるのを待ってからこの合図を出す。
4. 終了するときは `Bridge.shutdown(30)` を呼ぶ。page（engine）は Bridge より先に壊す。

## QML：20 ファイルを 5 ファイルにする

| 新ファイル | 中身 | 行数 |
|---|---|---|
| `Theme.qml` | 現状のまま（pragma Singleton） | 58 |
| `SqlControls.qml` | QtObject をルートにし、inline component として UiButton, UiTextField, UiBadge, UiCheckBox, UiComboBox, Icon, FocusRing, SegmentedToggle, ThemeToggle, Card, Section, EnvPicker を置く | 約 630 |
| `SqlDialogs.qml` | QtObject をルートにし、inline component として ConfirmDialog, ProdConfirmDialog, PreviewDialog を置く | 約 420 |
| `SqlToolPage.qml` | 画面の本体。ルートは `Page`。Main.qml の header／footer／background と中身をそのまま移す | 約 690 |
| `SqlToolWindow.qml` | 単体 exe 用の ApplicationWindow。大きさ、題名、`onClosing` を持ち、`SqlToolPage` を包むだけ | 約 35 |

- inline component として使えることは、Qt 6.12.1 で実験して確かめた（警告 0 件）。確かめた内容：
  - 外から `SqlControls.UiButton` の形で使える。
  - 同じファイルの中で部品どうしを参照できる。
  - 部品ごとに `id: root` を重複して書ける。
  - Popup／Overlay.modal、default property alias、Theme シングルトンの参照、findChild が動く。
- 型名には `Sql` を付ける。統合先に同じ名前の型があると、import の順で黙って上書きされるため。
- 使われていない TableContainer と ErrorBanner は削除する。
- qmldir は 5 行になる。
- **ルートを `Page` にする理由：** header／footer をそのまま使える。Popup の親が contentItem のままになり、中央に寄せるときの基準が変わらない。
- **backend の渡し方：**
  - `SqlToolPage` は `required property QtObject backend` を持つ。
  - ダイアログには `SqlDialogs.PreviewDialog { backend: page.backend }` のように、id を付けて渡す。部品の中では `root.backend` と書く。
  - `backend: backend` と書くのは禁止。束縛ループになって値が null になることを、実験で確かめた。
  - コンテキストプロパティは `sqltoolBackend` に改名し、これを読むのは SqlToolWindow だけにする。
- **閉じる処理：** Main.qml の `onClosing` の中身（処理中なら中止を出し、止まったら閉じる）を、page の `requestClose()` と `signal closeAllowed()` に移す。SqlToolWindow の `onClosing` は、それを呼ぶだけにする。
- **窓の見出しの帯：** 題名と ThemeToggle を出す帯は、`property bool showHeader: true` で隠せるようにする。統合先では false にする。
- **大きさ：** 最小の大きさの代わりに、page に `implicitWidth: 1100` と `implicitHeight: 880` を持たせる。窓の最小の大きさは SqlToolWindow に残す。
- 画像プロバイダは `"icon"` から `"sqltool-icon"` に改名する。`icons.py` の `PROVIDER_ID` と `Icon.qml` の `image://icon/` は、同じコミットで直す。
- objectName はすべて残す。
- Theme が二重になる問題（統合先も Theme を持つ場合）は、統合するときに決める。Theme.qml の生成元（gen_theme.py）がリポジトリに無いことも、今回は扱わない。

## 試験

- 試験の import と `monkeypatch.setattr` の対象を、新しいモジュールに合わせて書き換える。現行の差し替えは、属性が無ければ AttributeError で落ちる形なので、差し替えが静かに外れることはない（レビューで確認済み）。from-import しない規則があるので、呼ばれた回数の assert を一律に足すことはしない。
- `test_qml_load.py`：
  - `_load` が `(engine, window, page)` を返すように変える。関数とプロパティ（addRow、done、total など）は page で、`close()` と `visible` は window で確かめる。`_drop_engines` は window を閉じる。
  - `create_engine` は main.py に残す。読み込むのは `SqlToolWindow` にする。
  - `diffLines` の試験（今の 294 行あたり）は必ず残す。`--smoke` はダイアログを開かないので、backend の改名漏れを拾えるのはこの試験だけになる。
  - **統合先を模した試験を足す。** 窓の中に TabBar と StackLayout を置き、その 1 枚として `SqlToolPage { backend: ...; showHeader: false }` を読む。確かめること：
    - 警告が 0 件であること
    - largeConfirm と previewDialog が実際に開くこと（`opened` を見る）
    - `requestClose()` が、処理中には false を返し、止まったあとに `closeAllowed` を出すこと
- Qt に依存しないことを確かめる試験（子プロセス）を 1 本足す。
- 試験ファイルの数は、今回は変えない。
- 試験は前景で分けて流す：純粋な処理 → LocalDB → QML → `--smoke`。

## 文書とビルド

- 旧計画 `plans/2026-12-07-sqltool.md` の冒頭に「モジュール構成は 2026-12-10 の統合計画で変わった」と 1 行足す。README に構成の記述があれば直す。設計書は「分け方の細部は決めない」としているので、直さない。
- `packaging/sqltool.spec` は変えない見込み。qml はフォルダーごと同梱していて、hiddenimports も空のため。exe をビルドし、`--smoke` で警告が 0 件になることを確かめる。

## 手順（コミットの単位）

1. ブランチを切り、試験が全部通ることを確かめる（基準）。
2. `model.py`（import の規則と改名を含む）→ 試験 → コミット。
3. `catalog.py` → 試験 → コミット。
4. `apply.py` の import を直し、`transfer.py` を作る → 試験 → コミット。
5. `jobs.py` → 試験 → コミット。
6. `ui.py`（`install` を足す。provider ID はまだ変えない）と `main.py`、Qt に依存しないことの試験 → コミット。
7. QML：使われていない 2 ファイルを削除 → コミット。
8. QML：`SqlControls.qml` と `SqlDialogs.qml` に寄せる → QML の試験と `--smoke` → コミット。
9. QML：`SqlToolPage`（ルートは Page）と `SqlToolWindow` に分け、`requestClose` と `showHeader` を足す。試験の `_load` を直す → コミット。
10. 名前を `sqltool-icon` と `sqltoolBackend` に変え、backend を required property で渡すようにする → コミット。
11. 統合先を模した試験 → コミット。
12. 文書を直し、exe をビルドして `--smoke` を流す → コミット。
13. ブランチ全体をレビューする。push するか、PR を作るかは、そのときに利用者に聞く。

## 危険と対策

- **差し替えが静かに外れる：** from-import しない規則で防ぐ。古い import と属性は ImportError か AttributeError で落ちる。
- **objectName を落とす：** `_find` が None を返して試験が落ちる。
- **窓が無いと Popup が黙って開かない：** 統合先を模した試験は窓の中に page を読み、`opened` を確かめる。
- **閉じる処理が漏れて bcp の子プロセスが残る：** `requestClose` の試験と、今ある onClosing の試験（254〜266 行）を page 経由に直したもので確かめる。

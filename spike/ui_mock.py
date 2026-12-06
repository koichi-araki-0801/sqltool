"""画面の試作（使い捨て）。DB には接続せず、ボタンはログに見本の文を出すだけ。

起動: uv run --with PySide6-Essentials==6.12.1 --with openpyxl python spike/ui_mock.py
"""
import getpass
import json
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSplitter,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

HERE = Path(__file__).resolve().parent
COLUMNS = ["サーバー", "DB", "名前"]


class EnvRow(QWidget):
    """移行元・移行先の選択と、選んだ環境の表示。"""

    def __init__(self, label, envs, on_change):
        super().__init__()
        self.envs = envs
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        title = QLabel(label)
        title.setMinimumWidth(48)
        title.setFont(QFont("", -1, QFont.Bold))
        self.combo = QComboBox()
        self.combo.setMinimumWidth(140)
        for e in envs:
            self.combo.addItem(e["name"])
        self.detail = QLabel()
        self.badge = QLabel(" 本番 ")
        self.badge.setStyleSheet(
            "background:#c62828;color:white;font-weight:bold;border-radius:3px;padding:2px 6px;")
        lay.addWidget(title)
        lay.addWidget(self.combo)
        lay.addWidget(self.detail, 1)
        lay.addWidget(self.badge)
        self.combo.currentIndexChanged.connect(lambda _: (self.refresh(), on_change()))
        self.setAutoFillBackground(True)
        self.refresh()

    def env(self):
        return self.envs[self.combo.currentIndex()]

    def refresh(self):
        e = self.env()
        self.detail.setText(f"サーバー: {e['server']}　DB: {e['database']}")
        prod = e.get("production", False)
        self.badge.setVisible(prod)
        self.setStyleSheet("EnvRow{background:#ffebee;}" if prod else "EnvRow{background:#f5f5f5;}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("sqltool（画面の試作）")
        self.resize(900, 680)
        envs = json.loads((HERE / "environments.json").read_text(encoding="utf-8"))["environments"]

        # 環境
        env_box = QGroupBox("環境（environments.json）")
        env_lay = QVBoxLayout(env_box)
        self.src = EnvRow("移行元", envs, self.on_env_changed)
        self.dst = EnvRow("移行先", envs, self.on_env_changed)
        self.dst.combo.setCurrentIndex(min(1, len(envs) - 1))
        env_lay.addWidget(self.src)
        env_lay.addWidget(self.dst)

        # 対象（3 項）
        tgt_box = QGroupBox("対象（サーバー・DB・名前）")
        tgt_lay = QVBoxLayout(tgt_box)
        bar = QHBoxLayout()
        b_excel = QPushButton("Excel 読込…")
        b_add = QPushButton("行追加")
        b_del = QPushButton("行削除")
        self.prefix = QCheckBox("前方一致")
        self.prefix.setToolTip("名前を LIKE '入力%' で探す")
        for w in (b_excel, b_add, b_del):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.prefix)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        tgt_lay.addLayout(bar)
        tgt_lay.addWidget(self.table)
        b_excel.clicked.connect(self.load_excel)
        b_add.clicked.connect(lambda: self.add_row(self.src.env()["server"], self.src.env()["database"], ""))
        b_del.clicked.connect(self.del_rows)
        self.add_row("SRV-DEV01", "TrustDB", "dbo.usp_Fee")
        self.add_row("SRV-DEV01", "TrustDB", "v_Holding")

        # 操作
        op_box = QGroupBox("操作")
        op_lay = QGridLayout(op_box)
        self.dry = QCheckBox("dry-run（流して ROLLBACK）")
        self.dry.setChecked(True)
        self.out = QLineEdit(str(HERE / "out"))
        b_out = QPushButton("参照…")
        b_out.clicked.connect(self.pick_out)
        self.b_extract = QPushButton("スクリプト抽出")
        self.b_apply = QPushButton("スクリプト反映")
        self.b_swap = QPushButton("データ入替")
        for b in (self.b_extract, self.b_apply, self.b_swap):
            b.setMinimumHeight(34)
        op_lay.addWidget(QLabel("出力先"), 0, 0)
        op_lay.addWidget(self.out, 0, 1, 1, 2)
        op_lay.addWidget(b_out, 0, 3)
        op_lay.addWidget(self.dry, 1, 0, 1, 1)
        op_lay.addWidget(self.b_extract, 1, 1)
        op_lay.addWidget(self.b_apply, 1, 2)
        op_lay.addWidget(self.b_swap, 1, 3)
        self.b_extract.clicked.connect(self.do_extract)
        self.b_apply.clicked.connect(self.do_apply)
        self.b_swap.clicked.connect(self.do_swap)

        # ログ
        log_box = QGroupBox("ログ")
        log_lay = QVBoxLayout(log_box)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(QFont("Consolas", 9))
        b_clear = QPushButton("クリア")
        b_clear.clicked.connect(self.log.clear)
        log_lay.addWidget(self.log)
        log_lay.addWidget(b_clear, 0, Qt.AlignRight)

        top = QWidget()
        top_lay = QVBoxLayout(top)
        top_lay.setContentsMargins(0, 0, 0, 0)
        top_lay.addWidget(env_box)
        top_lay.addWidget(tgt_box, 1)
        top_lay.addWidget(op_box)
        split = QSplitter(Qt.Vertical)
        split.addWidget(top)
        split.addWidget(log_box)
        split.setSizes([480, 200])
        self.setCentralWidget(split)

        self.write("INFO", f"起動しました（ユーザー: {getpass.getuser()}）")
        self.write("INFO", f"environments.json を読みました（{len(envs)} 件）")

    # --- 部品 ---
    def write(self, kind, msg):
        color = {"INFO": "#333", "WARN": "#b26a00", "ERROR": "#c62828", "DRY": "#1565c0"}[kind]
        ts = datetime.now().strftime("%H:%M:%S")
        self.log.appendHtml(f'<span style="color:{color}">{ts} [{kind:<5}] {msg}</span>')

    def add_row(self, server, db, name):
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, v in enumerate((server, db, name)):
            self.table.setItem(r, c, QTableWidgetItem(v))

    def del_rows(self):
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)

    def rows(self):
        out = []
        for r in range(self.table.rowCount()):
            vals = [(self.table.item(r, c).text().strip() if self.table.item(r, c) else "") for c in range(3)]
            if any(vals):
                out.append(vals)
        return out

    def load_excel(self):
        path, _ = QFileDialog.getOpenFileName(self, "Excel を選ぶ", str(HERE), "Excel (*.xlsx)")
        if not path:
            return
        try:
            import openpyxl
            ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
            data = [[("" if v is None else str(v)) for v in row[:3]] for row in ws.iter_rows(min_row=2, values_only=True)]
        except Exception as e:  # 試作なので広く拾う
            self.write("ERROR", f"Excel を読めませんでした: {e}")
            return
        self.table.setRowCount(0)
        for row in data:
            if any(row):
                self.add_row(*(row + [""] * (3 - len(row))))
        self.write("INFO", f"Excel を読みました: {Path(path).name}（{self.table.rowCount()} 行）")

    def pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "出力先", self.out.text())
        if d:
            self.out.setText(d)

    def on_env_changed(self):
        if hasattr(self, "log"):
            self.write("INFO", f"移行元 {self.src.env()['name']} → 移行先 {self.dst.env()['name']}")

    def targets(self):
        rows = self.rows()
        if not rows:
            self.write("WARN", "対象がありません")
            return None
        mode = "前方一致" if self.prefix.isChecked() else "完全一致"
        src = self.src.env()
        for s, d, n in rows:
            if (s, d) != (src["server"], src["database"]):
                self.write("ERROR", f"{s}/{d}/{n}: 移行元の環境（{src['server']}/{src['database']}）と一致しません")
                return None
        names = []
        for _, _, n in rows:
            if self.prefix.isChecked():
                names += [f"{n}_A", f"{n}_B"]  # 見本
            else:
                names.append(n)
        self.write("INFO", f"対象（{mode}）: {', '.join(names)}")
        return names

    def confirm_prod(self, op):
        dst = self.dst.env()
        if self.dry.isChecked() or not dst.get("production"):
            return True
        text, ok = QInputDialog.getText(
            self, "本番への実行",
            f"移行先は本番です。{op} を実行します。\n確かめるため、環境名「{dst['name']}」を入力してください。")
        if ok and text == dst["name"]:
            return True
        self.write("WARN", f"{op} を取りやめました（環境名が一致しません）")
        return False

    # --- 操作（見本） ---
    def do_extract(self):
        names = self.targets()
        if names is None:
            return
        folder = Path(self.out.text()) / f"{self.src.env()['name']}_{datetime.now():%Y%m%d_%H%M%S}"
        for n in names:
            self.write("INFO", f"抽出: {n} → {folder / (n + '.sql')}")
        self.write("INFO", f"スクリプト抽出 完了（{len(names)} 件）")

    def do_apply(self):
        if not self.confirm_prod("スクリプト反映"):
            return
        dry = self.dry.isChecked()
        self.write("DRY" if dry else "INFO", f"スクリプト反映 開始（移行先 {self.dst.env()['name']}）")
        self.write("DRY" if dry else "INFO", "dbo.usp_Fee.sql: 1/1 区切り OK")
        self.write("DRY" if dry else "INFO", "dbo.v_Holding.sql: 1/1 区切り OK")
        self.write("DRY" if dry else "INFO", "ROLLBACK しました（dry-run）" if dry else "COMMIT しました")

    def do_swap(self):
        names = self.targets()
        if names is None or not self.confirm_prod("データ入替"):
            return
        dry = self.dry.isChecked()
        k = "DRY" if dry else "INFO"
        for n in names:
            self.write(k, f"{n}: bcp out 1,204 行 → ##swap に bcp in 1,204 行")
            self.write(k, f"{n}: DELETE 1,198 行 / INSERT 1,204 行 → {'ROLLBACK（dry-run）' if dry else 'COMMIT'}")
        self.write("WARN", "dbo.v_Holding はビューのため飛ばしました（見本）")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setFont(QFont("Yu Gothic UI", 9))
    w = MainWindow()
    w.show()
    sys.exit(app.exec())

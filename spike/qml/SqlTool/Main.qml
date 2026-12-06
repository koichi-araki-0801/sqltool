// 画面の試作（使い捨て）。DB には接続せず、操作のボタンはログに見本の文を出すだけ。
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import SqlTool

ApplicationWindow {
    id: win
    width: 1100
    height: 880
    minimumWidth: 900
    minimumHeight: 600
    visible: true
    title: "SQL 移行ツール（画面の試作）"
    // 自前ポータルと同じ窓の地（background に muted の 40% を重ねた色）
    color: Qt.tint(Theme.background, Qt.alpha(Theme.muted, 0.4))

    readonly property bool excelMode: inputMode.currentIndex === 0
    readonly property bool dstProd: dstPicker.production
    // 抽出は移行元を読むだけなので、本番の確認は反映・入替を選んだときだけ
    readonly property bool writes: opApply.checked || opSwap.checked
    readonly property bool danger: dstProd && !dryRun.checked && writes
    readonly property bool anyOp: opExtract.checked || writes
    property string excelName: ""

    // 表の 1 行：移行元の名前、移行先の名前（任意）、前方一致。名前は DB を含む 3 部名。サーバーは上で選ぶ
    ListModel { id: targets; property int revision: 0 }
    ListModel { id: logs }

    readonly property var cols: [
        { key: "srcName", label: "移行元（DB.スキーマ.オブジェクト）", w: 3.3, mono: true },
        { key: "dstName", label: "移行先（省略時は移行元と同じ名前）", w: 3.3, mono: true }
    ]

    function now() { return Qt.formatTime(new Date(), "hh:mm:ss") }
    function logText() {
        var s = []
        for (var i = 0; i < logs.count; i++) { var l = logs.get(i); s.push(l.ts + " [" + l.kind + "] " + l.msg) }
        return s.join("\n")
    }
    function log(kind, msg) {
        logs.append({ ts: now(), kind: kind, msg: msg })
        logView.positionViewAtEnd()
    }
    // SQL Server の角かっこ（[TrustDB].[dbo].[usp_Fee]）を外す。]] は ] に戻す
    function unbracket(s) {
        return (s || "").replace(/\[((?:[^\]]|\]\])*)\]/g, function (_, inner) { return inner.replace(/\]\]/g, "]") }).trim()
    }
    function addRow(r) {
        targets.append({ srcName: unbracket(r[0]), dstName: unbracket(r[1]), prefix: r[2] === true })
        targets.revision++
    }
    function addBlankRow() {
        var last = targets.count > 0 ? targets.get(targets.count - 1) : null
        var db = last && last.srcName.indexOf(".") > 0 ? last.srcName.split(".")[0] + "." : ""
        addRow([db, "", false])
        rowView.positionViewAtEnd()
    }
    function resolveTargets(quiet) {
        var out = []
        for (var i = 0; i < targets.count; i++) {
            var r0 = targets.get(i)
            var r = { srcName: unbracket(r0.srcName), dstName: unbracket(r0.dstName), prefix: r0.prefix }
            if (!(r.srcName || r.dstName)) continue
            var no = (i + 1) + " 行目"
            if (!r.srcName) { log("ERROR", no + "：移行元の名前を入れてください（移行先は省略できます）"); return null }
            if (r.srcName.split(".").length < 2 || (r.dstName && r.dstName.split(".").length < 2)) {
                log("ERROR", no + "：名前は DB.スキーマ.オブジェクト（スキーマを省くなら DB..オブジェクト）で書いてください"); return null
            }
            var names = r.prefix ? [r.srcName + "_A", r.srcName + "_B"] : [r.srcName]  // 前方一致は見本
            for (var j = 0; j < names.length; j++) {
                var dname = r.prefix || !r.dstName ? names[j] : r.dstName
                out.push({ srcObj: names[j], dstObj: dname, src: srcPicker.server + " : " + names[j], dst: dstPicker.server + " : " + dname })
            }
        }
        if (out.length === 0) { log("WARN", "対象がありません"); return null }
        return out
    }
    property var pending: null
    function guarded(opName, fn) {
        if (danger) { pending = fn; prodDialog.operation = opName; prodDialog.envName = prodServerName(); prodDialog.open() }
        else fn()
    }
    function prodServerName() { return dstPicker.server }

    // ---- 対象の確認（見本のデータ）----
    // 本物では、移行元のカタログから前方一致で探し、移行先の定義と比べる
    function kindOf(name) {
        var o = name.split(".").pop().toLowerCase()
        return o.indexOf("v_") === 0 ? "ビュー" : o.indexOf("usp_") === 0 ? "プロシージャ" : o.indexOf("fn_") === 0 ? "関数" : "表"
    }
    function previewTargets() {
        var ts = resolveTargets(true)
        if (!ts) return null
        var diffs = ["違う", "同じ", "新規"]
        for (var i = 0; i < ts.length; i++) {
            ts[i].kind = kindOf(ts[i].srcObj)
            ts[i].rows = ts[i].kind === "表" ? (1204 + i * 3171) : -1
            ts[i].diff = diffs[i % 3]
        }
        return ts
    }
    function openPreview() {
        var ts = previewTargets()
        if (!ts) return
        previewDialog.items = ts
        previewDialog.open()
        log("INFO", "対象の確認：" + ts.length + " 件")
    }

    // ---- 実行（オブジェクトごとに 1 手順。失敗しても次へ進む）----
    property bool running: false
    property bool cancelRequested: false
    property var queue: []
    property int done: 0
    property int okCount: 0
    property int ngCount: 0
    property int skipCount: 0
    property string current: ""
    property string runFolder: ""

    function runSelected() {
        var ts = previewTargets()
        if (!ts) return
        var steps = []
        if (opExtract.checked) steps.push("スクリプト抽出")
        if (opApply.checked) steps.push("スクリプト反映")
        if (opSwap.checked) steps.push("データ入替" + (deleteData.checked ? "（データ削除あり）" : ""))
        runFolder = outDir.text + "\\" + Qt.formatDateTime(new Date(), "yyyyMMdd_hhmmss")
        log("INFO", "実行：" + steps.join(" → ") + (dryRun.checked ? "（dry-run）" : "") + "　出力先 " + runFolder)
        var q = []
        for (var i = 0; i < ts.length; i++) {
            if (opExtract.checked) q.push({ op: "抽出", t: ts[i] })
            if (opApply.checked) q.push({ op: "反映", t: ts[i] })
            if (opSwap.checked && ts[i].kind === "表") q.push({ op: "入替", t: ts[i] })
            else if (opSwap.checked) log("WARN", ts[i].srcObj + "：" + ts[i].kind + "のため入替を飛ばします")
        }
        queue = q; done = 0; okCount = 0; ngCount = 0; skipCount = 0; cancelRequested = false
        running = true
        stepTimer.start()
    }
    function stepOne() {
        if (cancelRequested) { finish("中止しました（処理中のオブジェクトは ROLLBACK 済み）"); return }
        if (done >= queue.length) { finish("完了"); return }
        var s = queue[done]
        var t = s.t
        var k = dryRun.checked ? "DRY" : "INFO"
        var end = dryRun.checked ? "ROLLBACK（dry-run）" : "COMMIT"
        current = t.srcObj + "（" + s.op + "）"
        // 見本：名前が _B で終わる表の入替は、外部キーで失敗させる
        if (s.op === "抽出") {
            log("INFO", "抽出：" + t.src + " → " + runFolder + "\\extract\\" + t.srcObj + ".sql")
            okCount++
        } else if (s.op === "反映") {
            // 同じ定義は常に飛ばす
            if (t.diff === "同じ") {
                log("INFO", "反映：" + t.dst + " は移行元と同じ定義のため飛ばしました"); skipCount++
            } else {
                // 反映の前は常に、移行先の今の定義を退避する
                if (t.diff !== "新規") log("INFO", "退避：" + t.dst + " の今の定義 → " + runFolder + "\\backup\\" + t.dstObj + ".sql")
                log(k, "反映：" + t.src + " の定義 → " + t.dst + "（" + (t.diff === "新規" ? "新規作成" : "置き換え") + "）→ " + end)
                okCount++
            }
        } else if (s.op === "入替") {
            // 入替の前は常に、移行先の表を退避する
            log("INFO", "退避：" + t.dst + " を bcp out → " + runFolder + "\\backup\\" + t.dstObj + ".bcp")
            log(k, t.src + "：bcp out " + t.rows.toLocaleString(Qt.locale("en_US"), "f", 0) + " 行 → ##swap に bcp in")
            if (/_B$/.test(t.srcObj)) {
                log("ERROR", t.dst + "：DELETE が外部キー FK_Order_Fee に違反しました → この表だけ ROLLBACK し、次へ進みます")
                ngCount++
            } else {
                log(k, t.dst + "：" + (deleteData.checked ? "DELETE / " : "削除なし / ") + "INSERT " + t.rows.toLocaleString(Qt.locale("en_US"), "f", 0) + " 行 → " + end)
                log("INFO", t.dst + "：件数の照合 OK（移行元 " + t.rows.toLocaleString(Qt.locale("en_US"), "f", 0) + " 行 = 移行先 " + t.rows.toLocaleString(Qt.locale("en_US"), "f", 0) + " 行）")
                okCount++
            }
        }
        done++
    }
    function finish(msg) {
        stepTimer.stop()
        running = false
        current = ""
        var kind = ngCount > 0 ? "WARN" : "INFO"
        log(kind, msg + "：成功 " + okCount + " ・失敗 " + ngCount + " ・飛ばし " + skipCount + "（全 " + queue.length + " 手順）")
    }
    Timer { id: stepTimer; interval: 120; repeat: true; onTriggered: win.stepOne() }

    // 試作の撮影用（--shot）
    function setDry(v) { dryRun.checked = v }
    function setMode(i) { inputMode.currentIndex = i }
    function demo() {
        dstPicker.currentIndex = 1
        addRow(["[TrustDB].[dbo].[Fee]", "", true])
        opExtract.checked = true
        opApply.checked = true
        opSwap.checked = true
        deleteData.checked = true
        stepTimer.interval = 400
        runSelected()
    }
    function demoPreview() {
        stepTimer.stop(); running = false
        openPreview()
        previewDialog.select(0)
    }

    Component.onCompleted: {
        addRow(["TrustDB.dbo.usp_Fee", "TrustDB.dbo.usp_Fee_new", false])
        addRow(["SalesDB.dbo.v_Holding", "", true])
        log("INFO", "起動しました")
        if (backend.envError) log("ERROR", backend.envError)
        else log("INFO", "appconfig.json を読みました（移行元 " + backend.sources.length + " 台・移行先 " + backend.targets.length + " 台）")
    }

    header: Rectangle {
        height: 56
        color: Theme.card
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 20
            anchors.rightMargin: 20
            spacing: 8
            Icon { name: "database"; size: 20; color: Theme.primary }
            Text {
                text: "SQL 移行ツール"
                color: Theme.primary
                font.pixelSize: Theme.font16
                font.weight: Font.Bold
                font.letterSpacing: 1.6
            }
            Item { Layout.fillWidth: true }
            ThemeToggle { dark: Theme.dark; onToggleRequested: Theme.dark = !Theme.dark }
        }
    }

    // 実行のバー。自前ポータルの DecisionBar（上に 1px の枠、muted の 40% の地）に合わせ、窓の下端に固定する
    footer: Rectangle {
        implicitHeight: runRow.implicitHeight + 20
        color: Qt.tint(Theme.card, Qt.alpha(Theme.muted, 0.4))
        Rectangle { width: parent.width; height: 1; color: Theme.border }
        RowLayout {
            id: runRow
            anchors.fill: parent
            anchors.leftMargin: 20; anchors.rightMargin: 20
            anchors.topMargin: 10; anchors.bottomMargin: 10
            spacing: 12
            UiCheckBox { id: dryRun; text: "dry-run（流して ROLLBACK）"; checked: true; enabled: !win.running }
            Item { Layout.fillWidth: true }
            // 実行中：進み具合
            ColumnLayout {
                visible: win.running
                spacing: 4
                Layout.preferredWidth: 360
                Text {
                    Layout.fillWidth: true
                    text: Math.min(win.done + 1, win.queue.length) + " / " + win.queue.length + "　" + win.current
                    color: Theme.foreground
                    font.pixelSize: Theme.font12
                    elide: Text.ElideMiddle
                }
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 6
                    radius: 3
                    color: Theme.muted
                    Rectangle {
                        width: parent.width * (win.queue.length ? win.done / win.queue.length : 0)
                        height: parent.height
                        radius: 3
                        color: win.ngCount > 0 ? Theme.warning : Theme.primary
                        Behavior on width { NumberAnimation { duration: 100 } }
                    }
                }
            }
            Text {
                visible: !win.running
                text: !win.anyOp ? "操作を選んでください" : (win.danger ? "本番が変わります" : "")
                color: win.danger ? Theme.destructive : Theme.mutedForeground
                font.pixelSize: Theme.font13
                font.weight: win.danger ? Font.DemiBold : Font.Normal
            }
            UiButton {
                visible: !win.running
                size: "lg"
                variant: "outline"
                iconName: "square-check"
                text: "対象の確認"
                enabled: targets.count > 0
                onClicked: win.openPreview()
            }
            UiButton {
                objectName: "runButton"
                visible: !win.running
                size: "lg"
                variant: win.danger ? "destructive" : "default"
                iconName: "send"
                text: dryRun.checked ? "dry-run で実行" : "実行"
                enabled: win.anyOp && targets.count > 0
                onClicked: win.guarded("選んだ操作", win.runSelected)
            }
            UiButton {
                visible: win.running
                size: "lg"
                variant: "outline"
                iconName: "x"
                text: win.cancelRequested ? "中止しています…" : "中止"
                enabled: !win.cancelRequested
                onClicked: { win.cancelRequested = true; win.log("WARN", "中止を受け付けました。処理中のオブジェクトを ROLLBACK して止めます") }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // 移行先が本番のときの帯
        Rectangle {
            Layout.fillWidth: true
            visible: win.dstProd
            implicitHeight: 36
            color: win.danger ? Theme.destructive : Qt.alpha(Theme.destructive, 0.12)
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.alpha(Theme.destructive, 0.4) }
            Row {
                x: 20
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                Icon {
                    name: "circle-alert"; size: 16
                    color: win.danger ? Theme.destructiveForeground : Theme.destructive
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: (win.danger ? "移行先は本番のサーバー（" + win.prodServerName() + "）です。dry-run が外れています（実行すると本番が変わります）"
                                      : "移行先は本番のサーバー（" + win.prodServerName() + "）です（dry-run 中）")
                    color: win.danger ? Theme.destructiveForeground : Theme.destructive
                    font.pixelSize: Theme.font13
                    font.weight: Font.DemiBold
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }

        SplitView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Vertical
            handle: Rectangle {
                implicitHeight: 9
                color: "transparent"
                Rectangle {
                    anchors.centerIn: parent
                    width: 40; height: 3; radius: 2
                    color: SplitHandle.hovered || SplitHandle.pressed ? Theme.ring : Theme.input
                }
            }

            // 上：サーバー・対象・操作
            // 窓が低いときは、重ならずにスクロールする
            ScrollView {
                id: topScroll
                SplitView.fillHeight: true
                SplitView.minimumHeight: 240
                contentWidth: availableWidth
                clip: true
                ColumnLayout {
                    x: 20
                    y: 20
                    width: topScroll.availableWidth - 40
                    height: Math.max(implicitHeight, topScroll.availableHeight - 28)
                    spacing: 16

                    Section {
                        title: "サーバー"
                        iconName: "database"
                        Layout.fillWidth: true
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            EnvPicker { id: srcPicker; label: "移行元"; servers: backend.sources; Layout.fillWidth: true }
                            Icon { name: "arrow-right"; size: 20; color: Theme.mutedForeground }
                            EnvPicker { id: dstPicker; label: "移行先"; servers: backend.targets; Layout.fillWidth: true }
                        }
                    }

                    Section {
                        title: "対象"
                        iconName: "file-text"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: implicitHeight
                        headerExtra: SegmentedToggle {
                            id: inputMode
                            options: ["Excel 読込", "表入力"]
                            currentIndex: 1
                            onActivated: (i) => currentIndex = i
                        }

                        // Excel 読込のときだけ：ファイルの選択
                        RowLayout {
                            visible: win.excelMode
                            Layout.fillWidth: true
                            spacing: 8
                            UiTextField {
                                Layout.fillWidth: true
                                readOnly: true
                                text: win.excelName
                                placeholderText: "Excel（.xlsx）を選んでください。列：A 移行元の名前、B 移行先の名前（省略可）、C 前方一致"
                                font.pixelSize: Theme.font13
                            }
                            UiButton { variant: "outline"; iconName: "file-spreadsheet"; text: "Excel を選ぶ"; onClicked: excelDialog.open() }
                            UiButton { variant: "ghost"; iconName: "download"; text: "ひな形"; onClicked: templateDialog.open() }
                        }

                        // 表
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumHeight: 96
                            implicitHeight: 124
                            radius: Theme.radiusLg
                            color: Theme.card
                            border.width: 1
                            border.color: Theme.border
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 1
                                spacing: 0
                                // 見出し（2 段）。下の段は行と同じ幅の決め方（win.cols の w）で並べ、列とそろえる。
                                Rectangle {
                                    Layout.fillWidth: true
                                    implicitHeight: 34
                                    color: Qt.alpha(Theme.muted, 0.6)
                                    topLeftRadius: Theme.radiusLg - 1
                                    topRightRadius: Theme.radiusLg - 1
                                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: 6
                                        anchors.rightMargin: 10
                                        spacing: 0
                                        RowLayout {
                                            spacing: 2
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: 26
                                            Repeater {
                                                model: win.cols
                                                Text {
                                                    required property var modelData
                                                    text: modelData.label
                                                    color: Theme.mutedForeground
                                                    font.pixelSize: Theme.font12
                                                    leftPadding: 8
                                                    verticalAlignment: Text.AlignVCenter
                                                    Layout.fillWidth: true
                                                    Layout.fillHeight: true
                                                    Layout.preferredWidth: modelData.w * 100
                                                }
                                            }
                                            Text {
                                                text: "前方一致"
                                                color: Theme.mutedForeground
                                                font.pixelSize: Theme.font12
                                                horizontalAlignment: Text.AlignHCenter
                                                verticalAlignment: Text.AlignVCenter
                                                Layout.fillHeight: true
                                                Layout.preferredWidth: 64
                                            }
                                            Item { implicitWidth: 28; visible: !win.excelMode }
                                        }
                                    }
                                }
                                ListView {
                                    id: rowView
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    clip: true
                                    model: targets
                                    boundsBehavior: Flickable.StopAtBounds
                                    ScrollBar.vertical: ScrollBar {}
                                    delegate: Rectangle {
                                        id: rowItem
                                        required property int index
                                        required property var model
                                        width: rowView.width
                                        height: 40
                                        color: hover.hovered ? Qt.alpha(Theme.accent, 0.6) : "transparent"
                                        HoverHandler { id: hover }
                                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
                                        RowLayout {
                                            anchors.fill: parent
                                            anchors.leftMargin: 6
                                            anchors.rightMargin: 10
                                            spacing: 2
                                            Repeater {
                                                model: win.cols
                                                TextField {
                                                    required property var modelData
                                                    required property int index
                                                    text: rowItem.model[modelData.key]
                                                    readOnly: win.excelMode
                                                    onTextEdited: { targets.setProperty(rowItem.index, modelData.key, text); targets.revision++ }
                                                    onEditingFinished: {
                                                        var v = win.unbracket(text)
                                                        if (v !== text) { text = v; targets.setProperty(rowItem.index, modelData.key, v); win.log("INFO", "角かっこを外しました：" + v) }
                                                    }
                                                    placeholderText: modelData.key === "dstName" ? "（移行元と同じ）" : ""
                                                    placeholderTextColor: Theme.mutedForeground
                                                    color: Theme.foreground
                                                    font.pixelSize: Theme.font13
                                                    font.family: modelData.mono ? "Consolas" : font.family
                                                    selectionColor: Theme.primarySoft
                                                    selectedTextColor: Theme.foreground
                                                    leftPadding: 8; rightPadding: 8
                                                    Layout.preferredWidth: modelData.w * 100
                                                    Layout.fillWidth: true
                                                    background: Rectangle {
                                                        radius: Theme.radiusSm
                                                        color: parent.activeFocus ? Theme.background : "transparent"
                                                        border.width: parent.activeFocus ? 1 : 0
                                                        border.color: Theme.ring
                                                    }
                                                }
                                            }
                                            Item {
                                                Layout.preferredWidth: 64
                                                Layout.fillHeight: true
                                                UiCheckBox {
                                                    anchors.centerIn: parent
                                                    checked: rowItem.model.prefix
                                                    enabled: !win.excelMode
                                                    Accessible.name: "前方一致"
                                                    onToggled: targets.setProperty(rowItem.index, "prefix", checked)
                                                }
                                            }
                                            UiButton {
                                                visible: !win.excelMode
                                                variant: "ghost"
                                                size: "iconSm"
                                                iconName: "trash-2"
                                                Accessible.name: "行を削除"
                                                onClicked: { targets.remove(rowItem.index); targets.revision++ }
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // 表の下：行の追加・削除（表入力のときだけ）
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            UiButton { visible: !win.excelMode; variant: "outline"; size: "sm"; iconName: "plus"; text: "行追加"; onClicked: win.addBlankRow() }
                            UiButton {
                                visible: !win.excelMode
                                variant: "ghost"; size: "sm"; iconName: "trash-2"; text: "すべて削除"
                                enabled: targets.count > 0
                                onClicked: { targets.clear(); targets.revision++ }
                            }
                            UiButton {
                                variant: "ghost"; size: "sm"; iconName: "download"; text: "Excel に書き出し"
                                enabled: targets.count > 0
                                onClicked: exportDialog.open()
                            }
                            Item { Layout.fillWidth: true; implicitHeight: 32 }
                            Text {
                                text: targets.count + " 行" + (win.excelMode ? "（Excel から読み込み。直すときは Excel を直して読み直す）" : "")
                                color: Theme.mutedForeground
                                font.pixelSize: Theme.font12
                            }
                        }
                    }

                    Section {
                        title: "操作"
                        iconName: "send"
                        Layout.fillWidth: true
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text { text: "出力先"; color: Theme.mutedForeground; font.pixelSize: Theme.font13 }
                            UiTextField { id: outDir; text: backend.defaultOut; Layout.fillWidth: true; font.family: "Consolas"; font.pixelSize: Theme.font13 }
                            UiButton { variant: "outline"; iconName: "folder-open"; text: "参照"; onClicked: folderDialog.open() }
                        }
                        // 行う操作（複数を選ぶと 抽出 → 反映 → 入替 の順に続けて行う）
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 24
                            enabled: !win.running
                            UiCheckBox { id: opExtract; text: "スクリプト抽出"; checked: true }
                            UiCheckBox { id: opApply; text: "スクリプト反映" }
                            UiCheckBox { id: opSwap; text: "データ入替" }
                            UiCheckBox {
                                id: deleteData
                                text: "データ削除（入替の前に移行先の表を DELETE）"
                                enabled: opSwap.checked
                                opacity: enabled ? 1 : 0.45
                            }
                            Item { Layout.fillWidth: true }
                        }
                    }
                }
            }

            // 下：ログ
            Item {
                SplitView.preferredHeight: 160
                SplitView.minimumHeight: 110
                Section {
                    anchors.fill: parent
                    anchors.margins: 20
                    anchors.topMargin: 8
                    title: "ログ"
                    iconName: "file-text"
                    padding: 14
                    headerExtra: [
                        UiButton { variant: "ghost"; size: "sm"; iconName: "folder-open"; text: "ログを開く"; onClicked: backend.openLogFolder() },
                        UiButton { variant: "ghost"; size: "sm"; iconName: "copy"; text: "コピー"; onClicked: { backend.copyText(win.logText()); win.log("INFO", "ログをクリップボードに写しました") } },
                        UiButton { variant: "ghost"; size: "sm"; iconName: "trash-2"; text: "クリア"; onClicked: logs.clear() }
                    ]
                    ListView {
                        id: logView
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: logs
                        spacing: 2
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Row {
                            required property string ts
                            required property string kind
                            required property string msg
                            spacing: 8
                            readonly property color tone: kind === "ERROR" ? Theme.destructive
                                                        : kind === "WARN" ? Theme.warning
                                                        : kind === "DRY" ? Theme.primary : Theme.foreground
                            Text { text: ts; color: Theme.mutedForeground; font.family: "Consolas"; font.pixelSize: Theme.font12 }
                            Text {
                                width: 46
                                text: "[" + kind + "]"
                                color: parent.tone
                                font.family: "Consolas"; font.pixelSize: Theme.font12; font.weight: Font.DemiBold
                            }
                            Text {
                                width: logView.width - 150
                                text: msg
                                color: parent.tone
                                wrapMode: Text.Wrap
                                font.family: "Consolas"; font.pixelSize: Theme.font12
                            }
                        }
                    }
                }
            }
        }
    }

    ProdConfirmDialog {
        id: prodDialog
        onConfirmed: { var f = win.pending; win.pending = null; if (f) f() }
        onCancelled: { win.pending = null; win.log("WARN", operation + "を取りやめました") }
    }
    FileDialog {
        id: excelDialog
        title: "Excel を選ぶ"
        nameFilters: ["Excel (*.xlsx)"]
        onAccepted: {
            var r = backend.loadExcel(selectedFile)
            if (!r.ok) { win.log("ERROR", "Excel を読めませんでした：" + r.error); return }
            targets.clear()
            for (var i = 0; i < r.rows.length; i++) win.addRow(r.rows[i])
            win.excelName = backend.toLocalPath(selectedFile)
            win.log("INFO", "Excel を読みました：" + r.name + "（" + targets.count + " 行）")
        }
    }
    PreviewDialog { id: previewDialog }
    FileDialog {
        id: exportDialog
        title: "Excel に書き出し"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "xlsx"
        nameFilters: ["Excel (*.xlsx)"]
        onAccepted: {
            var rows = []
            for (var i = 0; i < targets.count; i++) { var r = targets.get(i); rows.push([r.srcName, r.dstName, r.prefix]) }
            var res = backend.saveExcel(selectedFile, rows)
            win.log(res.ok ? "INFO" : "ERROR", res.ok ? "Excel に書き出しました：" + res.name : "書き出せませんでした：" + res.error)
        }
    }
    FileDialog {
        id: templateDialog
        title: "ひな形の Excel"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "xlsx"
        nameFilters: ["Excel (*.xlsx)"]
        onAccepted: {
            var res = backend.saveExcel(selectedFile, [])
            win.log(res.ok ? "INFO" : "ERROR", res.ok ? "ひな形を作りました：" + res.name : "作れませんでした：" + res.error)
        }
    }
    FolderDialog {
        id: folderDialog
        title: "出力先"
        onAccepted: outDir.text = backend.toLocalPath(selectedFolder)
    }
}

// 画面の本体（1 画面）。DB の処理は backend（sqltool/ui.py の Bridge）が別のスレッドで行い、合図でログ・
// 進み具合・結果を返す。単体の exe では SqlToolWindow が包む。統合先のアプリはタブやページとしてこれを置き、
// 閉じる前に requestClose() を呼ぶ（手順は sqltool/ui.py の install の説明）。
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import SqlTool

Page {
    id: page
    implicitWidth: 1100
    implicitHeight: 880
    // 自前ポータルと同じ窓の地（background に muted の 40% を重ねた色）
    background: Rectangle { color: Qt.tint(Theme.background, Qt.alpha(Theme.muted, 0.4)) }

    // 見出しの帯（題名とライト・ダークの切替）。統合先が自分の見出しを持つなら false にする
    property bool showHeader: true

    // 仕事を受け持つ backend（sqltool/ui.py の Bridge）。置く側が必ず渡す
    required property QtObject backend

    readonly property bool excelMode: inputMode.currentIndex === 0
    readonly property bool dstProd: dstPicker.production
    // 抽出は移行元を読むだけなので、本番の確認は反映・入替を選んだときだけ
    readonly property bool writes: opApply.checked || opSwap.checked
    readonly property bool danger: dstProd && !dryRun.checked && writes
    readonly property bool anyOp: opExtract.checked || writes
    readonly property bool configOk: page.backend.configError === ""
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
    // 画面から出すログ。backend がファイルに書き、log の合図で欄に戻ってくる
    function log(kind, msg) { page.backend.writeLog(kind, msg) }
    function appendLog(kind, msg) {
        logs.append({ ts: now(), kind: kind, msg: msg })
        logView.positionViewAtEnd()
    }
    // SQL Server の角かっこ（[TrustDB].[dbo].[usp_Fee]）を外す。]] は ] に戻す。
    // 点を含む部分（[My.DB]）は外すと分け方が変わるので、角かっこのまま残す（実行のときに backend が分ける）
    function unbracket(s) {
        return (s || "").replace(/\[((?:[^\]]|\]\])*)\]/g, function (m, inner) {
            return inner.indexOf(".") >= 0 ? m : inner.replace(/\]\]/g, "]")
        }).trim()
    }
    // 名前の先頭（DB）。角かっこの外の最初の点までを返す（[My.DB].dbo.t なら [My.DB]）。点が無ければ ""
    function dbPart(s) {
        var inBracket = false
        for (var i = 0; i < s.length; i++) {
            var c = s[i]
            if (c === "[" && !inBracket) inBracket = true
            else if (c === "]" && inBracket) {
                if (s[i + 1] === "]") i++
                else inBracket = false
            } else if (c === "." && !inBracket) return i > 0 ? s.substring(0, i) : ""
        }
        return ""
    }
    function addRow(r) {
        targets.append({ srcName: unbracket(r[0]), dstName: unbracket(r[1]), prefix: r[2] === true })
        targets.revision++
    }
    function addBlankRow() {
        var last = targets.count > 0 ? targets.get(targets.count - 1) : null
        var head = last ? dbPart(last.srcName) : ""
        var db = head ? head + "." : ""
        addRow([db, "", false])
        rowView.positionViewAtEnd()
    }
    function rowList() {
        var out = []
        for (var i = 0; i < targets.count; i++) { var r = targets.get(i); out.push([r.srcName, r.dstName, r.prefix]) }
        return out
    }
    property var pending: null
    function guarded(opName, fn) {
        if (danger) { pending = fn; prodDialog.operation = opName; prodDialog.envName = prodServerName(); prodDialog.open() }
        else fn()
    }
    function prodServerName() { return dstPicker.server }

    // ---- 対象の確認（backend が移行元のカタログから探し、移行先の定義と比べる。結果は previewReady）----
    function openPreview() {
        page.backend.preview(srcPicker.currentIndex, dstPicker.currentIndex, rowList())
    }

    // ---- 実行（オブジェクトごとに 1 手順。失敗しても次へ進む）----
    readonly property bool running: page.backend.running
    property bool cancelRequested: false
    property int done: 0
    property int total: 0
    property int ngCount: 0
    property string current: ""
    property var lastRun: null
    property bool runActive: false     // 実行（start）が走っている。対象の確認の間は偽（中止も進み具合も出さない）
    property bool closeWhenIdle: false // 処理中に閉じるを求められた。止まったら closeAllowed を出す

    // 閉じてよいときに出す（requestClose が false を返したあと、処理が止まったとき）
    signal closeAllowed()

    // 画面を閉じる前に呼ぶ。閉じてよければ true。処理中なら中止を出して false を返し、止まったら closeAllowed を出す
    function requestClose() {
        if (!page.backend.running) return true
        if (closeWhenIdle) return false
        closeWhenIdle = true
        cancelRequested = true
        log("WARN", "処理中のため、止めてから閉じます")
        page.backend.cancel()
        return false
    }
    onRunningChanged: {
        if (running) return
        runActive = false
        if (closeWhenIdle) { closeWhenIdle = false; Qt.callLater(page.closeAllowed) }
    }

    function runSelected(confirmLarge) {
        if (!anyOp) { log("WARN", "操作を 1 つ以上選んでください"); return }
        var rows = rowList()
        if (rows.length === 0) { log("WARN", "対象がありません"); return }
        lastRun = {
            src: srcPicker.currentIndex, dst: dstPicker.currentIndex, rows: rows, out: outDir.text,
            ops: { extract: opExtract.checked, apply: opApply.checked, swap: opSwap.checked,
                   delete: opSwap.checked && deleteData.checked, dryRun: dryRun.checked }
        }
        startRun(confirmLarge)
    }
    function startRun(confirmLarge) {
        var r = lastRun
        cancelRequested = false; done = 0; total = 0; ngCount = 0; current = ""
        runActive = page.backend.start(r.src, r.dst, r.rows, r.ops, r.out, confirmLarge)
    }

    Connections {
        target: page.backend
        function onLog(kind, msg) {
            page.appendLog(kind, msg)
            if (page.running && kind === "ERROR") page.ngCount++
        }
        function onProgress(d, t, c) { page.done = d; page.total = t; page.current = c }
        function onFinished(ok, error, skip, total, cancelled) { page.cancelRequested = false; page.current = "" }
        function onPreviewReady(result) {
            if (!result.ok) return
            previewDialog.items = result.items
            previewDialog.open()
        }
        function onNeedsLargeConfirm(count, limit) {
            largeDialog.title = count + " 個の表が " + limit + " 行を超えています。続けますか？"
            largeDialog.open()
        }
    }

    Component.onCompleted: {
        addRow(["", "", false])
        log("INFO", "起動しました")
        if (page.backend.configError) log("ERROR", page.backend.configError)
        else log("INFO", "appconfig.json を読みました（移行元 " + page.backend.sources.length + " 台・移行先 " + page.backend.targets.length + " 台）")
    }

    header: Rectangle {
        visible: page.showHeader
        height: 56
        color: Theme.card
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 20
            anchors.rightMargin: 20
            spacing: 8
            SqlControls.Icon { name: "database"; size: 20; color: Theme.primary }
            Text {
                text: "SQL 移行ツール"
                color: Theme.primary
                font.pixelSize: Theme.font16
                font.weight: Font.Bold
                font.letterSpacing: 1.6
            }
            Item { Layout.fillWidth: true }
            SqlControls.ThemeToggle { dark: Theme.dark; onToggleRequested: Theme.dark = !Theme.dark }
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
            SqlControls.UiCheckBox { id: dryRun; text: "dry-run（流して ROLLBACK）"; checked: true; enabled: !page.running }
            Item { Layout.fillWidth: true }
            // 実行中：進み具合
            ColumnLayout {
                visible: page.running && page.runActive
                spacing: 4
                Layout.preferredWidth: 360
                Text {
                    Layout.fillWidth: true
                    text: Math.min(page.done + 1, page.total) + " / " + page.total + "　" + page.current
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
                        width: parent.width * (page.total ? page.done / page.total : 0)
                        height: parent.height
                        radius: 3
                        color: page.ngCount > 0 ? Theme.warning : Theme.primary
                        Behavior on width { NumberAnimation { duration: 100 } }
                    }
                }
            }
            Text {
                visible: !page.runActive
                text: page.running ? "対象を確かめています…"
                                  : (!page.anyOp ? "操作を選んでください" : (page.danger ? "本番が変わります" : ""))
                readonly property bool alert: page.danger && !page.running
                color: alert ? Theme.destructive : Theme.mutedForeground
                font.pixelSize: Theme.font13
                font.weight: alert ? Font.DemiBold : Font.Normal
            }
            SqlControls.UiButton {
                objectName: "previewButton"
                visible: !page.running
                size: "lg"
                variant: "outline"
                iconName: "square-check"
                text: "対象の確認"
                enabled: targets.count > 0 && page.configOk
                onClicked: page.openPreview()
            }
            SqlControls.UiButton {
                objectName: "runButton"
                visible: !page.running
                size: "lg"
                variant: page.danger ? "destructive" : "default"
                iconName: "send"
                text: dryRun.checked ? "dry-run で実行" : "実行"
                enabled: page.anyOp && targets.count > 0 && page.configOk
                onClicked: page.guarded("選んだ操作", function () { page.runSelected(false) })
            }
            SqlControls.UiButton {
                objectName: "stopButton"
                visible: page.running && page.runActive
                size: "lg"
                variant: "outline"
                iconName: "x"
                text: page.cancelRequested ? "中止しています…" : "中止"
                enabled: !page.cancelRequested
                onClicked: {
                    page.cancelRequested = true
                    page.log("WARN", "中止を受け付けました。処理中のオブジェクトを ROLLBACK して止めます")
                    page.backend.cancel()
                }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // 移行先が本番のときの帯
        Rectangle {
            Layout.fillWidth: true
            visible: page.dstProd
            implicitHeight: 36
            color: page.danger ? Theme.destructive : Qt.alpha(Theme.destructive, 0.12)
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.alpha(Theme.destructive, 0.4) }
            Row {
                x: 20
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                SqlControls.Icon {
                    name: "circle-alert"; size: 16
                    color: page.danger ? Theme.destructiveForeground : Theme.destructive
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: (page.danger ? "移行先は本番のサーバー（" + page.prodServerName() + "）です。dry-run が外れています（実行すると本番が変わります）"
                                      : "移行先は本番のサーバー（" + page.prodServerName() + "）です（dry-run 中）")
                    color: page.danger ? Theme.destructiveForeground : Theme.destructive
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

                    SqlControls.Section {
                        title: "サーバー"
                        iconName: "database"
                        Layout.fillWidth: true
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            SqlControls.EnvPicker { id: srcPicker; label: "移行元"; servers: page.backend.sources; Layout.fillWidth: true }
                            SqlControls.Icon { name: "arrow-right"; size: 20; color: Theme.mutedForeground }
                            SqlControls.EnvPicker { id: dstPicker; label: "移行先"; servers: page.backend.targets; Layout.fillWidth: true }
                        }
                    }

                    SqlControls.Section {
                        title: "対象"
                        iconName: "file-text"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: implicitHeight
                        headerExtra: SqlControls.SegmentedToggle {
                            id: inputMode
                            options: ["Excel 読込", "表入力"]
                            currentIndex: 1
                            onActivated: (i) => currentIndex = i
                        }

                        // Excel 読込のときだけ：ファイルの選択
                        RowLayout {
                            visible: page.excelMode
                            Layout.fillWidth: true
                            spacing: 8
                            SqlControls.UiTextField {
                                Layout.fillWidth: true
                                readOnly: true
                                text: page.excelName
                                placeholderText: "Excel（.xlsx）を選んでください。列：A 移行元の名前、B 移行先の名前（省略可）、C 前方一致"
                                font.pixelSize: Theme.font13
                            }
                            SqlControls.UiButton { variant: "outline"; iconName: "file-spreadsheet"; text: "Excel を選ぶ"; onClicked: excelDialog.open() }
                            SqlControls.UiButton { variant: "ghost"; iconName: "download"; text: "ひな形"; onClicked: templateDialog.open() }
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
                                // 見出し（2 段）。下の段は行と同じ幅の決め方（page.cols の w）で並べ、列とそろえる。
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
                                                model: page.cols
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
                                            Item { implicitWidth: 28; visible: !page.excelMode }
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
                                                model: page.cols
                                                TextField {
                                                    required property var modelData
                                                    required property int index
                                                    text: rowItem.model[modelData.key]
                                                    readOnly: page.excelMode
                                                    onTextEdited: { targets.setProperty(rowItem.index, modelData.key, text); targets.revision++ }
                                                    onEditingFinished: {
                                                        var v = page.unbracket(text)
                                                        if (v !== text) { text = v; targets.setProperty(rowItem.index, modelData.key, v); page.log("INFO", "角かっこを外しました：" + v) }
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
                                                SqlControls.UiCheckBox {
                                                    anchors.centerIn: parent
                                                    checked: rowItem.model.prefix
                                                    enabled: !page.excelMode
                                                    Accessible.name: "前方一致"
                                                    onToggled: targets.setProperty(rowItem.index, "prefix", checked)
                                                }
                                            }
                                            SqlControls.UiButton {
                                                visible: !page.excelMode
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
                            SqlControls.UiButton { visible: !page.excelMode; variant: "outline"; size: "sm"; iconName: "plus"; text: "行追加"; onClicked: page.addBlankRow() }
                            SqlControls.UiButton {
                                visible: !page.excelMode
                                variant: "ghost"; size: "sm"; iconName: "trash-2"; text: "すべて削除"
                                enabled: targets.count > 0
                                onClicked: { targets.clear(); targets.revision++ }
                            }
                            SqlControls.UiButton {
                                variant: "ghost"; size: "sm"; iconName: "download"; text: "Excel に書き出し"
                                enabled: targets.count > 0
                                onClicked: exportDialog.open()
                            }
                            Item { Layout.fillWidth: true; implicitHeight: 32 }
                            Text {
                                text: targets.count + " 行" + (page.excelMode ? "（Excel から読み込み。直すときは Excel を直して読み直す）" : "")
                                color: Theme.mutedForeground
                                font.pixelSize: Theme.font12
                            }
                        }
                    }

                    SqlControls.Section {
                        title: "操作"
                        iconName: "send"
                        Layout.fillWidth: true
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text { text: "出力先"; color: Theme.mutedForeground; font.pixelSize: Theme.font13 }
                            SqlControls.UiTextField { id: outDir; text: page.backend.defaultOut; Layout.fillWidth: true; font.family: "Consolas"; font.pixelSize: Theme.font13 }
                            SqlControls.UiButton { variant: "outline"; iconName: "folder-open"; text: "参照"; onClicked: folderDialog.open() }
                        }
                        // 行う操作（複数を選ぶと 抽出 → 反映 → 入替 の順に続けて行う）
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 24
                            enabled: !page.running
                            SqlControls.UiCheckBox { id: opExtract; objectName: "opExtract"; text: "スクリプト抽出"; checked: true }
                            SqlControls.UiCheckBox { id: opApply; text: "スクリプト反映" }
                            SqlControls.UiCheckBox { id: opSwap; text: "データ入替" }
                            SqlControls.UiCheckBox {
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
                SqlControls.Section {
                    anchors.fill: parent
                    anchors.margins: 20
                    anchors.topMargin: 8
                    title: "ログ"
                    iconName: "file-text"
                    padding: 14
                    headerExtra: [
                        SqlControls.UiButton { variant: "ghost"; size: "sm"; iconName: "folder-open"; text: "ログを開く"; onClicked: page.backend.openLogFolder() },
                        SqlControls.UiButton { variant: "ghost"; size: "sm"; iconName: "copy"; text: "コピー"; onClicked: { page.backend.copyText(page.logText()); page.log("INFO", "ログをクリップボードに写しました") } },
                        SqlControls.UiButton { variant: "ghost"; size: "sm"; iconName: "trash-2"; text: "クリア"; onClicked: logs.clear() }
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

    SqlDialogs.ProdConfirmDialog {
        id: prodDialog
        onConfirmed: { var f = page.pending; page.pending = null; if (f) f() }
        onCancelled: { page.pending = null; page.log("WARN", operation + "を取りやめました") }
    }
    FileDialog {
        id: excelDialog
        title: "Excel を選ぶ"
        nameFilters: ["Excel (*.xlsx)"]
        onAccepted: {
            var r = page.backend.loadExcel(selectedFile)
            if (!r.ok) { page.log("ERROR", "Excel を読めませんでした：" + r.error); return }
            targets.clear()
            for (var i = 0; i < r.rows.length; i++) page.addRow(r.rows[i])
            page.excelName = page.backend.toLocalPath(selectedFile)
            page.log("INFO", "Excel を読みました：" + r.name + "（" + targets.count + " 行）")
        }
    }
    SqlDialogs.PreviewDialog { id: previewDialog; objectName: "previewDialog"; backend: page.backend }
    SqlDialogs.ConfirmDialog {
        id: largeDialog
        objectName: "largeConfirm"
        onConfirmed: page.startRun(true)
        onCancelled: page.log("WARN", "選んだ操作を取りやめました")
    }
    FileDialog {
        id: exportDialog
        title: "Excel に書き出し"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "xlsx"
        nameFilters: ["Excel (*.xlsx)"]
        onAccepted: {
            var rows = []
            for (var i = 0; i < targets.count; i++) { var r = targets.get(i); rows.push([r.srcName, r.dstName, r.prefix]) }
            var res = page.backend.saveExcel(selectedFile, rows)
            page.log(res.ok ? "INFO" : "ERROR", res.ok ? "Excel に書き出しました：" + res.name : "書き出せませんでした：" + res.error)
        }
    }
    FileDialog {
        id: templateDialog
        objectName: "templateDialog"
        title: "ひな形の Excel"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "xlsx"
        nameFilters: ["Excel (*.xlsx)"]
        onAccepted: {
            var res = page.backend.saveTemplate(selectedFile)
            page.log(res.ok ? "INFO" : "ERROR", res.ok ? "ひな形を作りました：" + res.name : "作れませんでした：" + res.error)
        }
    }
    FolderDialog {
        id: folderDialog
        title: "出力先"
        onAccepted: outDir.text = page.backend.toLocalPath(selectedFolder)
    }
}

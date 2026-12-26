// sqltool のダイアログ（確認・本番の確認・対象の確認）。各ダイアログは inline component で、
// 外からは SqlDialogs.PreviewDialog のように使う。
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import QtQuick.Layouts
import SqlTool

QtObject {
    // 確認ダイアログ。値は editor の ConfirmDialog.vue と overlays.ts（幅 448、内側 24、rounded-xl border bg-card
    // shadow-lg、背面 bg-black/50、題名 16 semibold、本文 14 muted・上 8、ボタンは右寄せ・間 8・上 24・size sm）。
    // Dialog の accepted・rejected と取り違えないよう、合図は confirmed・cancelled にする。
    component ConfirmDialog: Popup {
        id: root
        property string title: ""
        property string message: ""
        property string confirmText: "OK"
        property string cancelText: "キャンセル"
        property string variant: "default"
        signal confirmed()
        signal cancelled()
        property bool _decided: false

        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        width: Math.min(448, (parent ? parent.width : 480) - 32)
        padding: 24
        // 親の中央に置き、開いたまま親の大きさが変わっても追う。親は替えない（Overlay へ替えると幅 0 になった）。
        anchors.centerIn: parent
        margins: 16
        onAboutToShow: _decided = false
        onClosed: {
            if (!_decided) {
                _decided = true
                cancelled()
            }
        }
        function decide(ok) {
            _decided = true
            close()
            if (ok) confirmed(); else cancelled()
        }

        Overlay.modal: Rectangle { color: Theme.overlay }
        background: Item {
            Rectangle {
                id: shadowSource
                anchors.fill: parent
                radius: Theme.radiusXl
                color: Theme.card
                visible: false
            }
            MultiEffect {
                anchors.fill: parent
                source: shadowSource
                shadowEnabled: true
                shadowColor: Theme.shadowLgColor
                shadowOpacity: Theme.shadowLgOpacity
                shadowBlur: Theme.shadowLgBlur / 64
                blurMax: 64
                shadowVerticalOffset: Theme.shadowLgOffsetY
            }
            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusXl
                color: Theme.card
                border.width: 1
                border.color: Theme.border
            }
        }
        contentItem: Column {
            spacing: 0
            Text {
                width: parent.width
                text: root.title
                color: Theme.cardForeground
                font.pixelSize: Theme.font16
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
            }
            Item { width: 1; height: 8; visible: root.message !== "" }
            Text {
                visible: root.message !== ""
                width: parent.width
                text: root.message
                color: Theme.mutedForeground
                font.pixelSize: Theme.font14
                wrapMode: Text.Wrap
            }
            Item { width: 1; height: 24 }
            Row {
                anchors.right: parent.right
                spacing: 8
                SqlControls.UiButton {
                    objectName: "cancelButton"
                    variant: "outline"
                    size: "sm"
                    text: root.cancelText
                    onClicked: root.decide(false)
                }
                SqlControls.UiButton {
                    objectName: "confirmButton"
                    variant: root.variant === "destructive" ? "destructive" : "default"
                    size: "sm"
                    text: root.confirmText
                    onClicked: root.decide(true)
                }
            }
        }
    }

    // 本番への実行の確認。ConfirmDialog と同じ見た目で、環境名を打ち込むまで実行のボタンを押せない。
    component ProdConfirmDialog: Popup {
        id: root
        property string operation: ""
        property string envName: ""
        signal confirmed()
        signal cancelled()
        property bool _decided: false

        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        width: Math.min(448, (parent ? parent.width : 480) - 32)
        padding: 24
        anchors.centerIn: parent
        margins: 16
        onAboutToShow: { _decided = false; field.text = ""; field.forceActiveFocus() }
        onClosed: if (!_decided) { _decided = true; cancelled() }
        function decide(ok) { _decided = true; close(); if (ok) confirmed(); else cancelled() }

        Overlay.modal: Rectangle { color: Theme.overlay }
        background: Item {
            Rectangle { id: shadowSource; anchors.fill: parent; radius: Theme.radiusXl; color: Theme.card; visible: false }
            MultiEffect {
                anchors.fill: parent
                source: shadowSource
                shadowEnabled: true
                shadowColor: Theme.shadowLgColor
                shadowOpacity: Theme.shadowLgOpacity
                shadowBlur: Theme.shadowLgBlur / 64
                blurMax: 64
                shadowVerticalOffset: Theme.shadowLgOffsetY
            }
            Rectangle { anchors.fill: parent; radius: Theme.radiusXl; color: Theme.card; border.width: 1; border.color: Theme.border }
        }
        contentItem: Column {
            spacing: 0
            Row {
                spacing: 8
                SqlControls.Icon { name: "circle-alert"; size: 18; color: Theme.destructive; anchors.verticalCenter: parent.verticalCenter }
                Text {
                    text: "本番に" + root.operation + "を実行します"
                    color: Theme.cardForeground
                    font.pixelSize: Theme.font16
                    font.weight: Font.DemiBold
                }
            }
            Item { width: 1; height: 8 }
            Text {
                width: parent.width
                text: "dry-run ではありません。確かめるため、移行先の環境名「" + root.envName + "」を入力してください。"
                color: Theme.mutedForeground
                font.pixelSize: Theme.font14
                wrapMode: Text.Wrap
            }
            Item { width: 1; height: 16 }
            SqlControls.UiTextField {
                id: field
                objectName: "prodConfirmField"
                width: parent.width
                placeholderText: root.envName
                onAccepted: if (text === root.envName) root.decide(true)
            }
            Item { width: 1; height: 24 }
            Row {
                anchors.right: parent.right
                spacing: 8
                SqlControls.UiButton { variant: "outline"; size: "sm"; text: "キャンセル"; onClicked: root.decide(false) }
                SqlControls.UiButton {
                    variant: "destructive"
                    size: "sm"
                    text: root.operation + "を実行"
                    enabled: field.text === root.envName
                    onClicked: root.decide(true)
                }
            }
        }
    }

    // 対象の確認。実行の前に、前方一致で当たったオブジェクトと、移行先との差分を見せる。
    // 見た目は ConfirmDialog（card の地・枠・角丸 16・影・背面の幕）に合わせた。
    component PreviewDialog: Popup {
        id: root
        // 差分の行を読む backend（sqltool/ui.py の Bridge）。置く側が backend: page.backend のように id 付きで渡す
        // （backend: backend と書くと束縛のループになり null になる）
        required property QtObject backend
        // backend.previewReady の items：
        // [{src, dst, kind, rows, diff, columnsDiffer, tableDiffers, identity, missingPrincipals, error}]
        property var items: []
        property int selected: -1
        function select(i) { selected = i }

        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        width: Math.min(900, (parent ? parent.width : 900) - 48)
        height: Math.min(640, (parent ? parent.height : 640) - 48)
        padding: 24
        anchors.centerIn: parent
        onAboutToShow: selected = -1

        readonly property int nTables: count("kind", "表")
        readonly property int nDiff: count("diff", "違う")
        readonly property int nNew: count("diff", "新規")
        readonly property int nSame: count("diff", "同じ")
        readonly property int nError: { var n = 0; for (var i = 0; i < items.length; i++) if (items[i].error) n++; return n }
        function count(k, v) { var n = 0; for (var i = 0; i < items.length; i++) if (items[i][k] === v) n++; return n }
        function fmt(n) { return n < 0 ? "—" : n.toLocaleString(Qt.locale("en_US"), "f", 0) }

        Overlay.modal: Rectangle { color: Theme.overlay }
        background: Item {
            Rectangle { id: shadowSource; anchors.fill: parent; radius: Theme.radiusXl; color: Theme.card; visible: false }
            MultiEffect {
                anchors.fill: parent
                source: shadowSource
                shadowEnabled: true
                shadowColor: Theme.shadowLgColor
                shadowOpacity: Theme.shadowLgOpacity
                shadowBlur: Theme.shadowLgBlur / 64
                blurMax: 64
                shadowVerticalOffset: Theme.shadowLgOffsetY
            }
            Rectangle { anchors.fill: parent; radius: Theme.radiusXl; color: Theme.card; border.width: 1; border.color: Theme.border }
        }

        contentItem: ColumnLayout {
            spacing: 12
            RowLayout {
                spacing: 8
                SqlControls.Icon { name: "square-check"; size: 18; color: Theme.primary }
                Text { text: "対象の確認"; color: Theme.cardForeground; font.pixelSize: Theme.font16; font.weight: Font.DemiBold }
                Item { Layout.fillWidth: true }
                SqlControls.UiBadge { text: "全 " + root.items.length + " 件"; variant: "secondary" }
                SqlControls.UiBadge { text: "表 " + root.nTables; variant: "outline" }
                SqlControls.UiBadge { text: "違う " + root.nDiff; variant: "warning" }
                SqlControls.UiBadge { text: "新規 " + root.nNew; variant: "default" }
                SqlControls.UiBadge { text: "同じ " + root.nSame; variant: "outline" }
                SqlControls.UiBadge { visible: root.nError > 0; text: "エラー " + root.nError; variant: "destructive" }
            }

            // 一覧
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 220
                radius: Theme.radiusLg
                color: Theme.card
                border.width: 1
                border.color: Theme.border
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 1
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 32
                        color: Qt.alpha(Theme.muted, 0.6)
                        topLeftRadius: Theme.radiusLg - 1
                        topRightRadius: Theme.radiusLg - 1
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 14; anchors.rightMargin: 14
                            spacing: 10
                            Repeater {
                                model: [{ t: "移行元", w: 260 }, { t: "移行先", w: 260 }, { t: "種類", w: 90 }, { t: "行数", w: 80 }, { t: "移行先との差分", w: 110 }]
                                Text {
                                    required property var modelData
                                    text: modelData.t
                                    color: Theme.mutedForeground
                                    font.pixelSize: Theme.font12
                                    Layout.preferredWidth: modelData.w
                                    Layout.fillWidth: true
                                }
                            }
                        }
                    }
                    ListView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: root.items
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {}
                        delegate: AbstractButton {
                            id: row
                            required property var modelData
                            required property int index
                            // 注意の印（エラー・列が違う・表の定義が違う・IDENTITY・移行先に無い権限の相手）。
                            // あるときだけ 2 段目に出す
                            readonly property var notes: {
                                var n = []
                                var m = modelData || {}   // 一覧を入れ替える途中は undefined になる
                                if (m.error) n.push({ t: "エラー", v: "destructive" })
                                if (m.columnsDiffer) n.push({ t: "列が違う", v: "warning" })
                                if (m.tableDiffers) n.push({ t: "表の定義が違う（反映しません）", v: "warning" })
                                if (m.identity) n.push({ t: "IDENTITY あり", v: "outline" })
                                if (m.missingPrincipals && m.missingPrincipals.length > 0)
                                    n.push({ t: "移行先に無い権限の相手 " + m.missingPrincipals.length + " 件", v: "outline" })
                                return n
                            }
                            width: ListView.view.width
                            height: notes.length > 0 ? 58 : 36
                            hoverEnabled: true
                            onClicked: root.selected = index
                            background: Rectangle {
                                color: index === root.selected ? Qt.alpha(Theme.primarySoft, 0.6)
                                                               : (row.hovered ? Qt.alpha(Theme.accent, 0.6) : "transparent")
                                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
                            }
                            contentItem: ColumnLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 14; anchors.rightMargin: 14
                                spacing: 0
                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 36
                                    spacing: 10
                                    Text { objectName: "previewSrc"; textFormat: Text.PlainText; text: row.modelData.src; color: Theme.foreground; font.family: "Consolas"; font.pixelSize: Theme.font12; elide: Text.ElideMiddle; Layout.preferredWidth: 260; Layout.fillWidth: true }
                                    Text { objectName: "previewDst"; textFormat: Text.PlainText; text: row.modelData.dst; color: Theme.foreground; font.family: "Consolas"; font.pixelSize: Theme.font12; elide: Text.ElideMiddle; Layout.preferredWidth: 260; Layout.fillWidth: true }
                                    Text { text: row.modelData.kind; color: Theme.foreground; font.pixelSize: Theme.font12; Layout.preferredWidth: 90; Layout.fillWidth: true }
                                    Text { text: root.fmt(row.modelData.rows); color: Theme.foreground; font.pixelSize: Theme.font12; horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 80; Layout.fillWidth: true; rightPadding: 16 }
                                    Item {
                                        Layout.preferredWidth: 110; Layout.fillWidth: true; implicitHeight: 22
                                        SqlControls.UiBadge {
                                            visible: row.modelData.diff !== ""
                                            anchors.verticalCenter: parent.verticalCenter
                                            text: row.modelData.diff
                                            variant: row.modelData.diff === "違う" ? "warning" : row.modelData.diff === "新規" ? "default" : "outline"
                                        }
                                    }
                                }
                                // 注意の印（列が違う・移行先に無い権限の相手・エラー）。あるときだけ 2 段目に出す
                                RowLayout {
                                    visible: row.notes.length > 0
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 22
                                    spacing: 6
                                    Repeater {
                                        model: row.notes
                                        SqlControls.UiBadge { required property var modelData; objectName: "note-" + modelData.t; text: modelData.t; variant: modelData.v }
                                    }
                                    Text {
                                        objectName: "previewError"
                                        visible: text !== ""
                                        textFormat: Text.PlainText
                                        text: row.modelData && row.modelData.error ? row.modelData.error : ""
                                        color: Theme.destructive
                                        font.pixelSize: Theme.font12
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                    }
                                    Item { Layout.fillWidth: !(row.modelData && row.modelData.error) }
                                }
                                Item { Layout.fillHeight: true }
                            }
                        }
                    }
                }
            }

            // 差分（行を選ぶと出る。backend が対象の確認のときに作っておいた行）
            Text {
                objectName: "diffTitle"
                textFormat: Text.PlainText
                text: root.selected < 0 ? "行を選ぶと、移行先との差分を表示します"
                                        : "差分：" + root.items[root.selected].dst + "（− 移行先の今の定義 / ＋ 移行元の定義）"
                color: Theme.mutedForeground
                font.pixelSize: Theme.font12
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: Theme.radiusLg
                color: Theme.background
                border.width: 1
                border.color: Theme.border
                ListView {
                    anchors.fill: parent
                    anchors.margins: 8
                    clip: true
                    model: root.selected < 0 ? [] : root.backend.diffLines(root.selected)
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        required property var modelData
                        width: ListView.view.width
                        height: 20
                        color: modelData[0] === "+" ? Qt.alpha(Theme.success, 0.15) : modelData[0] === "-" ? Qt.alpha(Theme.destructive, 0.12) : "transparent"
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            x: 6
                            objectName: "diffLine"
                            textFormat: Text.PlainText  // 書式付きとして読むと、SQL の「a<b」から後ろが消える
                            text: modelData
                            color: modelData[0] === "+" ? Theme.success : modelData[0] === "-" ? Theme.destructive : Theme.foreground
                            font.family: "Consolas"
                            font.pixelSize: Theme.font12
                        }
                    }
                }
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                SqlControls.UiButton { variant: "outline"; size: "sm"; text: "閉じる"; onClicked: root.close() }
            }
        }
    }
}

// 対象の確認。実行の前に、前方一致で当たったオブジェクトと、移行先との差分を見せる。
// 見た目は ConfirmDialog（card の地・枠・角丸 16・影・背面の幕）に合わせた。
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import QtQuick.Layouts
import SqlTool

Popup {
    id: root
    // backend.previewReady の items：
    // [{src, dst, kind, rows, diff, columnsDiffer, tableDiffers, identity, large, missingPrincipals, error}]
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
            Icon { name: "square-check"; size: 18; color: Theme.primary }
            Text { text: "対象の確認"; color: Theme.cardForeground; font.pixelSize: Theme.font16; font.weight: Font.DemiBold }
            Item { Layout.fillWidth: true }
            UiBadge { text: "全 " + root.items.length + " 件"; variant: "secondary" }
            UiBadge { text: "表 " + root.nTables; variant: "outline" }
            UiBadge { text: "違う " + root.nDiff; variant: "warning" }
            UiBadge { text: "新規 " + root.nNew; variant: "default" }
            UiBadge { text: "同じ " + root.nSame; variant: "outline" }
            UiBadge { visible: root.nError > 0; text: "エラー " + root.nError; variant: "destructive" }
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
                        // 注意の印（エラー・列が違う・表の定義が違う・IDENTITY・大きい表・移行先に無い権限の相手）。
                        // あるときだけ 2 段目に出す
                        readonly property var notes: {
                            var n = []
                            var m = modelData || {}   // 一覧を入れ替える途中は undefined になる
                            if (m.error) n.push({ t: "エラー", v: "destructive" })
                            if (m.columnsDiffer) n.push({ t: "列が違う", v: "warning" })
                            if (m.tableDiffers) n.push({ t: "表の定義が違う（反映しません）", v: "warning" })
                            if (m.identity) n.push({ t: "IDENTITY あり", v: "outline" })
                            if (m.large) n.push({ t: "大きい表", v: "warning" })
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
                                Text { text: row.modelData.src; color: Theme.foreground; font.family: "Consolas"; font.pixelSize: Theme.font12; elide: Text.ElideMiddle; Layout.preferredWidth: 260; Layout.fillWidth: true }
                                Text { text: row.modelData.dst; color: Theme.foreground; font.family: "Consolas"; font.pixelSize: Theme.font12; elide: Text.ElideMiddle; Layout.preferredWidth: 260; Layout.fillWidth: true }
                                Text { text: row.modelData.kind; color: Theme.foreground; font.pixelSize: Theme.font12; Layout.preferredWidth: 90; Layout.fillWidth: true }
                                Text { text: root.fmt(row.modelData.rows); color: Theme.foreground; font.pixelSize: Theme.font12; horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 80; Layout.fillWidth: true; rightPadding: 16 }
                                Item {
                                    Layout.preferredWidth: 110; Layout.fillWidth: true; implicitHeight: 22
                                    UiBadge {
                                        visible: row.modelData.diff !== ""
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: row.modelData.diff
                                        variant: row.modelData.diff === "違う" ? "warning" : row.modelData.diff === "新規" ? "default" : "outline"
                                    }
                                }
                            }
                            // 注意の印（列が違う・大きい表・移行先に無い権限の相手・エラー）。あるときだけ 2 段目に出す
                            RowLayout {
                                visible: row.notes.length > 0
                                Layout.fillWidth: true
                                Layout.preferredHeight: 22
                                spacing: 6
                                Repeater {
                                    model: row.notes
                                    UiBadge { required property var modelData; objectName: "note-" + modelData.t; text: modelData.t; variant: modelData.v }
                                }
                                Text {
                                    visible: text !== ""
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
                model: root.selected < 0 ? [] : backend.diffLines(root.selected)
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    required property var modelData
                    width: ListView.view.width
                    height: 20
                    color: modelData[0] === "+" ? Qt.alpha(Theme.success, 0.15) : modelData[0] === "-" ? Qt.alpha(Theme.destructive, 0.12) : "transparent"
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 6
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
            UiButton { variant: "outline"; size: "sm"; text: "閉じる"; onClicked: root.close() }
        }
    }
}

// 移行元・移行先のサーバー。JSON のサーバー名だけを並べ、本番かどうかを出す。
import QtQuick
import QtQuick.Layouts
import SqlTool

Rectangle {
    id: root
    property string label: ""
    property var servers: []          // [{server, production}]
    property alias currentIndex: combo.currentIndex
    readonly property var env: servers.length > 0 && combo.currentIndex >= 0 ? servers[combo.currentIndex] : null
    readonly property string server: env ? env.server : ""
    readonly property bool production: env !== null && env.production === true

    implicitHeight: col.implicitHeight + 20
    implicitWidth: 300
    radius: Theme.radiusLg
    // 本番は destructive を薄く敷く。ライト・ダークのどちらでも Theme の色から作るので見分けられる。
    color: production ? Qt.alpha(Theme.destructive, Theme.dark ? 0.18 : 0.08) : Theme.background
    border.width: 1
    border.color: production ? Qt.alpha(Theme.destructive, 0.55) : Theme.border

    // 1 段：見出し・選択欄・本番の印
    RowLayout {
        id: col
        anchors.fill: parent
        anchors.margins: 10
        spacing: 10
        Text {
            text: root.label
            color: Theme.mutedForeground
            font.pixelSize: Theme.font12
            font.weight: Font.DemiBold
        }
        UiComboBox {
            id: combo
            objectName: "server-" + root.label
            Layout.fillWidth: true
            model: root.servers
            textRole: "server"
            font.family: "Consolas"
        }
        UiBadge { visible: root.production; text: "本番"; variant: "destructive" }
    }
}

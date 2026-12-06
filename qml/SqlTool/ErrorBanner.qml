// 上の帯のエラー（設計書 7.6「本体に届かない：上の帯にエラーを出す」）。
import QtQuick
import SqlTool

Rectangle {
    id: root
    property string message: ""
    property bool shown: false
    visible: shown
    implicitWidth: 400
    implicitHeight: shown ? row.implicitHeight + 16 : 0
    color: Qt.alpha(Theme.destructive, 0.1)
    Accessible.role: Accessible.AlertMessage
    Accessible.name: message
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.alpha(Theme.destructive, 0.3) }
    Row {
        id: row
        x: 20
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8
        Icon { name: "circle-alert"; size: 16; color: Theme.destructive; anchors.verticalCenter: parent.verticalCenter }
        Text {
            objectName: "bannerText"
            width: root.width - row.x - 16 - 8 - 20   // 左 20・アイコン 16・間 8・右 20
            wrapMode: Text.Wrap
            text: root.message
            color: Theme.destructive
            font.pixelSize: Theme.font13
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}

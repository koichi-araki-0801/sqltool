// チェックボックス。自前ポータルの部品に無いので、editor の Checkbox（16px・角丸 4・primary）に寄せて作った。
import QtQuick
import QtQuick.Controls.Basic
import SqlTool

CheckBox {
    id: root
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    spacing: 8
    padding: 0
    Accessible.name: text
    indicator: Rectangle {
        implicitWidth: 16; implicitHeight: 16
        x: root.leftPadding
        y: (root.height - height) / 2
        radius: 4
        color: root.checked ? Theme.primary : Theme.background
        border.width: 1
        border.color: root.checked ? Theme.primary : Theme.input
        Icon {
            anchors.centerIn: parent
            visible: root.checked
            name: "check"
            size: 12
            color: Theme.primaryForeground
        }
    }
    contentItem: Text {
        leftPadding: root.indicator.width + root.spacing
        text: root.text
        color: Theme.foreground
        font.pixelSize: Theme.font14
        verticalAlignment: Text.AlignVCenter
    }
    FocusRing { target: root.indicator; kind: "ring"; targetRadius: 4; shown: root.visualFocus }
}

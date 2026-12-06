// ライト・ダークの切替。値は editor の ThemeToggle.vue（36×36、角丸 9、枠、card の地、アイコン 17）。
// AbstractButton は toggled を既に持つので、押されたことは toggleRequested で知らせる。
import QtQuick
import QtQuick.Controls.Basic
import SqlTool

AbstractButton {
    id: root
    property bool dark: false
    signal toggleRequested()
    objectName: "themeToggle"
    Accessible.name: dark ? "ライトにする" : "ダークにする"
    Accessible.role: Accessible.Button
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    implicitWidth: 36; implicitHeight: 36
    onClicked: toggleRequested()
    background: Rectangle {
        radius: 9
        color: root.hovered ? Theme.accent : Theme.card
        border.width: 1
        border.color: Theme.border
    }
    contentItem: Item {
        Icon {
            objectName: "toggleIcon"
            anchors.centerIn: parent
            name: root.dark ? "sun" : "moon"
            size: 17
            color: Theme.mutedForeground
        }
    }
    FocusRing { target: root; kind: "soft"; targetRadius: 9 }
}

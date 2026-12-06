// 選択欄。自前ポータルの部品に無いので、UiTextField と同じ高さ・角丸・枠で作った。
import QtQuick
import QtQuick.Controls.Basic
import SqlTool

ComboBox {
    id: root
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    implicitHeight: 36
    leftPadding: 12
    rightPadding: 32
    font.pixelSize: Theme.font14

    background: Rectangle {
        radius: Theme.radiusMd
        color: root.hovered ? Theme.accent : Theme.background
        border.width: 1
        border.color: Theme.input
    }
    contentItem: Text {
        text: root.displayText
        color: Theme.foreground
        font: root.font
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Icon {
        x: root.width - width - 10
        y: (root.height - height) / 2
        name: "chevron-down"
        size: 16
        color: Theme.mutedForeground
    }
    delegate: ItemDelegate {
        id: item
        required property var modelData
        required property int index
        width: root.width - 8
        x: 4
        height: 32
        hoverEnabled: true
        contentItem: Text {
            text: root.textRole ? item.modelData[root.textRole] : item.modelData
            color: Theme.popoverForeground
            font.pixelSize: Theme.font14
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: Theme.radiusSm
            color: item.highlighted || item.hovered ? Theme.accent : "transparent"
        }
        highlighted: root.highlightedIndex === index
    }
    popup: Popup {
        y: root.height + 4
        width: root.width
        padding: 4
        implicitHeight: contentItem.implicitHeight + 8
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
        }
        background: Rectangle {
            radius: Theme.radiusMd
            color: Theme.popover
            border.width: 1
            border.color: Theme.border
        }
    }
    FocusRing { target: root; kind: "ring"; shown: root.visualFocus }
}

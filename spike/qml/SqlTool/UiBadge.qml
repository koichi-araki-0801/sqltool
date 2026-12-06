// バッジ。値は editor の components/ui/Badge.vue の写し（どの variant も 1px の枠を持つ）。
import QtQuick
import SqlTool

Item {
    id: root
    property string variant: "default"   // default | secondary | destructive | success | warning | outline
    property string text: ""
    implicitWidth: label.implicitWidth + 20
    implicitHeight: label.implicitHeight + 4
    Accessible.role: Accessible.StaticText
    Accessible.name: text

    readonly property color bgColor: {
        switch (variant) {
        case "default": return Theme.primary
        case "secondary": return Theme.secondary
        case "destructive": return Theme.destructive
        case "success": return Theme.success
        case "warning": return Qt.alpha(Theme.warning, 0.15)
        default: return "transparent"
        }
    }
    readonly property color borderColor: {
        switch (variant) {
        case "secondary": return Qt.alpha(Theme.secondaryForeground, 0.2)
        case "warning": return Qt.alpha(Theme.warning, 0.3)
        case "outline": return Theme.border
        default: return bgColor   // editor の border-transparent
        }
    }
    readonly property color fg: {
        switch (variant) {
        case "default": return Theme.primaryForeground
        case "secondary": return Theme.secondaryForeground
        case "destructive": return Theme.destructiveForeground
        case "success": return Theme.successForeground
        case "warning": return Theme.warningForeground
        default: return Theme.foreground
        }
    }

    Rectangle {
        objectName: "badgeBg"
        anchors.fill: parent
        radius: Theme.radiusMd
        color: root.bgColor
        border.width: 1
        border.color: root.borderColor
    }
    Text {
        id: label
        anchors.centerIn: parent
        text: root.text
        color: root.fg
        font.pixelSize: Theme.font12
        font.weight: Font.DemiBold
        wrapMode: Text.NoWrap
    }
}

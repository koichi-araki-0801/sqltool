// ボタン。値は editor の components/ui/Button.vue の buttonVariants の写し。
// 名前に Ui を付けるのは、Controls の Button と取り違えないため。
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import SqlTool

AbstractButton {
    id: root
    property string variant: "default"   // default | destructive | outline | secondary | ghost | link
    property string size: "default"      // default | sm | lg | icon | iconSm
    property string iconName: ""
    readonly property bool iconOnly: size === "icon" || size === "iconSm"
    readonly property bool hasShadow: variant === "default" || variant === "destructive"
                                      || variant === "outline" || variant === "secondary"
    readonly property color fg: {
        switch (variant) {
        case "default": return Theme.primaryForeground
        case "destructive": return Theme.destructiveForeground
        case "secondary": return (hovered ? Theme.accentForeground : Theme.secondaryForeground)
        case "link": return Theme.primary
        default: return hovered ? Theme.accentForeground : Theme.foreground
        }
    }
    readonly property color bgColor: {
        switch (variant) {
        case "default": return hovered ? Theme.primaryHover : Theme.primary
        case "destructive": return hovered ? Theme.destructiveHover : Theme.destructive
        case "outline": return hovered ? Theme.accent : Theme.background
        case "secondary": return hovered ? Theme.accent : Theme.secondary
        case "ghost": return hovered ? Theme.accent : "transparent"
        default: return "transparent"
        }
    }

    focusPolicy: Qt.StrongFocus
    opacity: enabled ? 1.0 : 0.5
    implicitHeight: size === "sm" ? 32 : size === "lg" ? 40 : size === "iconSm" ? 28 : 36
    implicitWidth: iconOnly ? implicitHeight : contentItem.implicitWidth + leftPadding + rightPadding
    leftPadding: iconOnly ? 0 : size === "sm" ? 12 : size === "lg" ? 32 : 16
    rightPadding: leftPadding
    hoverEnabled: true
    Accessible.role: Accessible.Button
    Accessible.name: text

    background: Item {
        // 影は本体の後ろの別の矩形に layer.effect で付ける。隠した source を MultiEffect に渡す形では、
        // 文言が短くなって幅が縮んだとき、影の層が古い幅のまま残った（無効の半透明で右に透けて見えた）。
        Rectangle {
            id: shadowSource
            anchors.fill: parent
            radius: Theme.radiusMd
            color: root.bgColor
            visible: root.hasShadow
            layer.enabled: root.hasShadow
            layer.effect: MultiEffect {
                shadowEnabled: true
                shadowColor: Theme.shadowSmColor
                shadowOpacity: Theme.shadowSmOpacity
                shadowBlur: Theme.shadowSmBlur / 32
                blurMax: 32
                shadowVerticalOffset: Theme.shadowSmOffsetY
            }
        }
        Rectangle {
            objectName: "bg"
            anchors.fill: parent
            radius: Theme.radiusMd
            color: root.bgColor
            border.width: root.variant === "outline" ? 1 : 0
            border.color: Theme.input
        }
    }
    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 8
            Icon {
                visible: root.iconName !== ""
                name: root.iconName
                color: root.fg
                size: 16
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                visible: !root.iconOnly && root.text !== ""
                text: root.text
                color: root.fg
                font.pixelSize: root.size === "sm" ? Theme.font12 : Theme.font14
                font.weight: Font.Medium
                font.underline: root.variant === "link" && root.hovered
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }
    FocusRing { target: root; kind: "ring" }
}

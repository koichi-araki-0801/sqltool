// sqltool の小さな部品（ボタン・入力欄・バッジ・アイコン・区画など）。各部品は inline component で、
// 外からは SqlControls.UiButton のように使う。同じファイルの中では部品どうしを名前だけで参照する。
// UiButton・UiTextField・UiBadge・Icon・FocusRing・SegmentedToggle・ThemeToggle・Card は自前ポータル（SelfPortal）
// の部品の写しから始めたが、ここに寄せたので写し元とは同期しない。
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import QtQuick.Layouts
import QtQuick.Window
import SqlTool

QtObject {
    // ボタン。値は editor の components/ui/Button.vue の buttonVariants の写し。
    // 名前に Ui を付けるのは、Controls の Button と取り違えないため。
    component UiButton: AbstractButton {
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

    // 1 行の入力欄。UI Automation の AutomationId は Accessible.id から出るので、使う側で objectName を入れる。
    component UiTextField: TextField {
        id: root
        Accessible.id: objectName
        implicitHeight: 36
        leftPadding: 12; rightPadding: 12
        color: Theme.foreground
        placeholderTextColor: Theme.mutedForeground
        selectionColor: Theme.primarySoft
        selectedTextColor: Theme.foreground
        font.pixelSize: Theme.font14
        background: Rectangle {
            radius: Theme.radiusMd
            color: Theme.background
            border.width: 1
            border.color: Theme.input
        }
        FocusRing { target: root; kind: "ring"; shown: root.activeFocus }
    }

    // バッジ。値は editor の components/ui/Badge.vue の写し（どの variant も 1px の枠を持つ）。
    component UiBadge: Item {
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

    // チェックボックス。自前ポータルの部品に無いので、editor の Checkbox（16px・角丸 4・primary）に寄せて作った。
    component UiCheckBox: CheckBox {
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

    // 選択欄。自前ポータルの部品に無いので、UiTextField と同じ高さ・角丸・枠で作った。
    component UiComboBox: ComboBox {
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

    // lucide のアイコン。色付けは Python の image provider（spclient/icons.py）が行い、シェーダーを使わない。
    // sourceSize を物理の画素で求めるので、表示倍率 150% でもぼけない。
    component Icon: Item {
        id: root
        property string name: ""
        property color color: Theme.foreground
        property int size: 16
        implicitWidth: size; implicitHeight: size
        width: size; height: size
        readonly property real dpr: Screen.devicePixelRatio > 0 ? Screen.devicePixelRatio : 1
        Image {
            objectName: "iconImage"
            anchors.fill: parent
            visible: root.name !== ""
            source: root.name === "" ? "" : "image://sqltool-icon/" + root.name + "/" + root.color.toString().slice(-6)
            sourceSize: Qt.size(Math.round(root.size * root.dpr), Math.round(root.size * root.dpr))
            smooth: true
            cache: true
        }
    }

    // キーボードで移したフォーカスの輪。target の外側に重ねて描く（target の大きさは変えない）。
    // kind "ring"：1px の background の隙間の外に 2px の ring（editor の focus-visible:ring-2 ring-offset-1）。
    // kind "soft"：2px の background の外に ring の 0.55 の 2px（editor の .ring-focus）。
    component FocusRing: Rectangle {
        id: root
        objectName: "focusRing"
        property Item target: parent
        property string kind: "ring"
        property real targetRadius: Theme.radiusMd
        // 既定は Controls の visualFocus（Tab などで移したときだけ真）。入力欄は activeFocus を渡す。
        property bool shown: target !== null && target.visualFocus === true
        readonly property int gap: kind === "soft" ? 2 : 1
        visible: shown
        anchors.fill: target
        anchors.margins: -(gap + 2)
        radius: targetRadius + gap + 2
        color: "transparent"
        border.width: 2
        border.color: kind === "soft" ? Qt.alpha(Theme.ring, 0.55) : Theme.ring
        z: 10
        Rectangle {
            anchors.fill: parent
            anchors.margins: 2
            radius: root.targetRadius + root.gap
            color: "transparent"
            border.width: root.gap
            border.color: Theme.background
        }
    }

    // 絞り込みの切替（未完了・すべて）。editor に同じ部品はないので、ボタンの outline・sm の値を使う
    // （高さ 32、角丸 radiusMd、外枠 1px の input、選択中は background の地と影 sm、字 12・太さ 500）。
    component SegmentedToggle: Rectangle {
        id: root
        property var options: []
        property int currentIndex: 0
        signal activated(int index)
        implicitHeight: 32
        implicitWidth: row.implicitWidth + 4
        radius: Theme.radiusMd
        color: Theme.muted
        border.width: 1
        border.color: Theme.input
        Accessible.role: Accessible.PageTabList
        Row {
            id: row
            x: 2; y: 2
            height: root.height - 4
            spacing: 2
            Repeater {
                model: root.options
                AbstractButton {
                    id: seg
                    required property var modelData
                    required property int index
                    readonly property bool selected: index === root.currentIndex
                    objectName: "segment-" + modelData
                    text: modelData
                    height: row.height
                    leftPadding: 12; rightPadding: 12
                    focusPolicy: Qt.StrongFocus
                    hoverEnabled: true
                    Accessible.role: Accessible.PageTab
                    Accessible.name: modelData
                    onClicked: root.activated(index)
                    background: Item {
                        Rectangle {
                            id: segShadow
                            anchors.fill: parent
                            radius: Theme.radiusMd - 2
                            color: Theme.background
                            visible: false
                        }
                        MultiEffect {
                            anchors.fill: parent
                            source: segShadow
                            visible: seg.selected
                            shadowEnabled: true
                            shadowColor: Theme.shadowSmColor
                            shadowOpacity: Theme.shadowSmOpacity
                            shadowBlur: Theme.shadowSmBlur / 32
                            blurMax: 32
                            shadowVerticalOffset: Theme.shadowSmOffsetY
                        }
                        Rectangle {
                            objectName: "segmentBg"
                            anchors.fill: parent
                            radius: Theme.radiusMd - 2
                            color: seg.selected ? Theme.background : (seg.hovered ? Theme.accent : Theme.muted)
                        }
                    }
                    contentItem: Text {
                        text: seg.text
                        color: seg.selected ? Theme.foreground : Theme.mutedForeground
                        font.pixelSize: Theme.font12
                        font.weight: Font.Medium
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    FocusRing { target: seg; kind: "ring"; targetRadius: Theme.radiusMd - 2 }
                }
            }
        }
    }

    // ライト・ダークの切替。値は editor の ThemeToggle.vue（36×36、角丸 9、枠、card の地、アイコン 17）。
    // AbstractButton は toggled を既に持つので、押されたことは toggleRequested で知らせる。
    component ThemeToggle: AbstractButton {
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

    // カード。本体は普通の Rectangle（地と境界線と角丸）。影は本体の後ろの別の Item に付け、
    // 本体を layer にしない（ソフトウェア描画で影が消えてもカードは残る）。
    component Card: Item {
        id: root
        default property alias content: body.data
        property alias padding: body.padding
        implicitWidth: body.implicitWidth
        implicitHeight: body.implicitHeight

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
            shadowColor: Theme.dark ? "#000000" : "#3c4250"
            shadowOpacity: Theme.dark ? 0.5 : 0.12
            shadowBlur: 0.6
            shadowVerticalOffset: 4
        }
        Rectangle {
            objectName: "card"
            anchors.fill: parent
            radius: Theme.radiusXl
            color: Theme.card
            border.color: Theme.border
            border.width: 1
            Column {
                id: body
                property int padding: 22
                anchors.fill: parent
                anchors.margins: padding
                spacing: 18
            }
        }
    }

    // 区画。見た目は Card（card の地・枠・角丸 16・影）と同じで、題名と、中身に合わせた高さを持つ。
    // Card は高さを外から決める作りなので、Layout の中で中身の高さに合わせられるよう別に作った。
    component Section: Item {
        id: root
        property string title: ""
        property string iconName: ""
        property int padding: 18
        default property alias content: body.data
        property alias headerExtra: extra.data
        implicitWidth: body.implicitWidth + padding * 2
        implicitHeight: col.implicitHeight + padding * 2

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
            shadowColor: Theme.shadowMdColor
            shadowOpacity: Theme.shadowMdOpacity
            shadowBlur: Theme.shadowMdBlur / 64
            blurMax: 64
            shadowVerticalOffset: Theme.shadowMdOffsetY / 2
        }
        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusXl
            color: Theme.card
            border.width: 1
            border.color: Theme.border
        }
        ColumnLayout {
            id: col
            anchors.fill: parent
            anchors.margins: root.padding
            spacing: 12
            RowLayout {
                visible: root.title !== ""
                spacing: 8
                Layout.fillWidth: true
                Icon {
                    visible: root.iconName !== ""
                    name: root.iconName
                    size: 16
                    color: Theme.mutedForeground
                }
                Text {
                    text: root.title
                    color: Theme.cardForeground
                    font.pixelSize: Theme.font14
                    font.weight: Font.DemiBold
                }
                Item { Layout.fillWidth: true }
                Row { id: extra; spacing: 8 }
            }
            ColumnLayout {
                id: body
                spacing: 12
                Layout.fillWidth: true
                Layout.fillHeight: true
            }
        }
    }

    // 移行元・移行先のサーバー。JSON のサーバー名だけを並べ、本番かどうかを出す。
    component EnvPicker: Rectangle {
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
}

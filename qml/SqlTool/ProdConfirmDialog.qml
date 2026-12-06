// 本番への実行の確認。ConfirmDialog と同じ見た目で、環境名を打ち込むまで実行のボタンを押せない。
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import SqlTool

Popup {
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
            Icon { name: "circle-alert"; size: 18; color: Theme.destructive; anchors.verticalCenter: parent.verticalCenter }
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
        UiTextField {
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
            UiButton { variant: "outline"; size: "sm"; text: "キャンセル"; onClicked: root.decide(false) }
            UiButton {
                variant: "destructive"
                size: "sm"
                text: root.operation + "を実行"
                enabled: field.text === root.envName
                onClicked: root.decide(true)
            }
        }
    }
}

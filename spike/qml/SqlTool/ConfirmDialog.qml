// 確認ダイアログ。値は editor の ConfirmDialog.vue と overlays.ts（幅 448、内側 24、rounded-xl border bg-card
// shadow-lg、背面 bg-black/50、題名 16 semibold、本文 14 muted・上 8、ボタンは右寄せ・間 8・上 24・size sm）。
// Dialog の accepted・rejected と取り違えないよう、合図は confirmed・cancelled にする。
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import SqlTool

Popup {
    id: root
    property string title: ""
    property string message: ""
    property string confirmText: "OK"
    property string cancelText: "キャンセル"
    property string variant: "default"
    signal confirmed()
    signal cancelled()
    property bool _decided: false

    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    width: Math.min(448, (parent ? parent.width : 480) - 32)
    padding: 24
    // 親の中央に置き、開いたまま親の大きさが変わっても追う。親は替えない（Overlay へ替えると幅 0 になった）。
    anchors.centerIn: parent
    margins: 16
    onAboutToShow: _decided = false
    onClosed: {
        if (!_decided) {
            _decided = true
            cancelled()
        }
    }
    function decide(ok) {
        _decided = true
        close()
        if (ok) confirmed(); else cancelled()
    }

    Overlay.modal: Rectangle { color: Theme.overlay }
    background: Item {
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
            shadowColor: Theme.shadowLgColor
            shadowOpacity: Theme.shadowLgOpacity
            shadowBlur: Theme.shadowLgBlur / 64
            blurMax: 64
            shadowVerticalOffset: Theme.shadowLgOffsetY
        }
        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusXl
            color: Theme.card
            border.width: 1
            border.color: Theme.border
        }
    }
    contentItem: Column {
        spacing: 0
        Text {
            width: parent.width
            text: root.title
            color: Theme.cardForeground
            font.pixelSize: Theme.font16
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
        }
        Item { width: 1; height: 8; visible: root.message !== "" }
        Text {
            visible: root.message !== ""
            width: parent.width
            text: root.message
            color: Theme.mutedForeground
            font.pixelSize: Theme.font14
            wrapMode: Text.Wrap
        }
        Item { width: 1; height: 24 }
        Row {
            anchors.right: parent.right
            spacing: 8
            UiButton {
                objectName: "cancelButton"
                variant: "outline"
                size: "sm"
                text: root.cancelText
                onClicked: root.decide(false)
            }
            UiButton {
                objectName: "confirmButton"
                variant: root.variant === "destructive" ? "destructive" : "default"
                size: "sm"
                text: root.confirmText
                onClicked: root.decide(true)
            }
        }
    }
}

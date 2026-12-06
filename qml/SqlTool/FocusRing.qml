// キーボードで移したフォーカスの輪。target の外側に重ねて描く（target の大きさは変えない）。
// kind "ring"：1px の background の隙間の外に 2px の ring（editor の focus-visible:ring-2 ring-offset-1）。
// kind "soft"：2px の background の外に ring の 0.55 の 2px（editor の .ring-focus）。
import QtQuick
import SqlTool

Rectangle {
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

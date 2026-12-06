// 1 行の入力欄。UI Automation の AutomationId は Accessible.id から出るので、使う側で objectName を入れる。
import QtQuick
import QtQuick.Controls.Basic
import SqlTool

TextField {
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

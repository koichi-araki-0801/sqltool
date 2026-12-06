// カード。本体は普通の Rectangle（地と境界線と角丸）。影は本体の後ろの別の Item に付け、
// 本体を layer にしない（ソフトウェア描画で影が消えてもカードは残る）。
import QtQuick
import QtQuick.Effects
import SqlTool

Item {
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

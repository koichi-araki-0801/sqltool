// 区画。見た目は Card（card の地・枠・角丸 16・影）と同じで、題名と、中身に合わせた高さを持つ。
// Card は高さを外から決める作りなので、Layout の中で中身の高さに合わせられるよう別に作った。
import QtQuick
import QtQuick.Effects
import QtQuick.Layouts
import SqlTool

Item {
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

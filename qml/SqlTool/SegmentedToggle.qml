// 絞り込みの切替（未完了・すべて）。editor に同じ部品はないので、ボタンの outline・sm の値を使う
// （高さ 32、角丸 radiusMd、外枠 1px の input、選択中は background の地と影 sm、字 12・太さ 500）。
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import SqlTool

Rectangle {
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

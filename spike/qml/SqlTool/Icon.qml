// lucide のアイコン。色付けは Python の image provider（spclient/icons.py）が行い、シェーダーを使わない。
// sourceSize を物理の画素で求めるので、表示倍率 150% でもぼけない。
import QtQuick
import QtQuick.Window
import SqlTool

Item {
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
        source: root.name === "" ? "" : "image://icon/" + root.name + "/" + root.color.toString().slice(-6)
        sourceSize: Qt.size(Math.round(root.size * root.dpr), Math.round(root.size * root.dpr))
        smooth: true
        cache: true
    }
}

// 一覧の枠。値は editor の TableContainer.vue（rounded-lg border bg-card overflow-hidden）。
// 角の切り抜きに clip（四角）やシェーダーのマスク（ソフトウェア描画で効かない）を使わず、
// 最初と最後の行が自分の地の外側の角を丸める（TaskRow の Positioner.isFirstItem・isLastItem）。
import QtQuick
import SqlTool

Rectangle {
    id: root
    default property alias rows: column.data
    implicitWidth: 400
    implicitHeight: column.implicitHeight + 2
    radius: Theme.radiusLg
    color: Theme.card
    border.width: 1
    border.color: Theme.border
    Column {
        id: column
        x: 1; y: 1
        width: root.width - 2
    }
}

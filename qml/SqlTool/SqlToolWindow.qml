// 単体の exe の窓。画面の本体は SqlToolPage で、この窓はそれを包み、閉じる操作を本体に問い合わせるだけ。
import QtQuick
import QtQuick.Controls.Basic
import SqlTool

ApplicationWindow {
    id: win
    width: 1100
    height: 880
    minimumWidth: 900
    minimumHeight: 600
    visible: true
    title: "SQL 移行ツール"
    color: Qt.tint(Theme.background, Qt.alpha(Theme.muted, 0.4))

    // 処理中なら閉じずに本体が止めにいき、止まったら closeAllowed でもう一度閉じる
    onClosing: (close) => { if (!page.requestClose()) close.accepted = false }

    SqlToolPage {
        id: page
        objectName: "sqlToolPage"
        anchors.fill: parent
        backend: sqltoolBackend
        onCloseAllowed: win.close()
    }
}

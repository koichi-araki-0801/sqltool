import spec_keep


def test_keeps_dialogs():
    assert spec_keep.keep("PySide6/qml/QtQuick/Dialogs/qmldir")
    assert spec_keep.keep("PySide6/qml/QtQuick/Dialogs/qtquickdialogsplugin.dll")
    assert spec_keep.keep("PySide6/qml/QtQuick/Dialogs/quickimpl/qmldir")
    assert spec_keep.keep("PySide6/qml/Qt/labs/folderlistmodel/qmldir")
    assert spec_keep.keep("PySide6/Qt6QuickDialogs2.dll")
    assert spec_keep.keep("PySide6/Qt6QuickDialogs2QuickImpl.dll")
    assert spec_keep.keep("PySide6/Qt6QuickDialogs2Utils.dll")
    assert spec_keep.keep("PySide6/Qt6LabsFolderListModel.dll")


def test_drops_unused_modules():
    assert not spec_keep.keep("PySide6/Qt6WebEngineCore.dll")
    assert not spec_keep.keep("PySide6/Qt6Quick3D.dll")
    assert not spec_keep.keep("PySide6/Qt6Pdf.dll")
    assert not spec_keep.keep("PySide6/qml/QtQuick/Controls/Material/qmldir")
    assert not spec_keep.keep("PySide6/qml/QtQuick/Pdf/qmldir")
    assert not spec_keep.keep("PySide6/plugins/imageformats/qjpeg.dll")


def test_keeps_core_and_python():
    assert spec_keep.keep("PySide6/Qt6Quick.dll")
    assert spec_keep.keep("PySide6/Qt6Svg.dll")
    assert spec_keep.keep("PySide6/plugins/platforms/qwindows.dll")
    assert spec_keep.keep("PySide6/qml/QtQuick/Effects/qmldir")
    assert spec_keep.keep("PySide6/qml/QtQuick/Controls/Basic/Button.qml")
    assert spec_keep.keep("python313.dll")
    assert spec_keep.keep("pyodbc.cp313-win_amd64.pyd")


def test_keeps_offscreen_for_smoke():
    assert spec_keep.keep("PySide6/plugins/platforms/qoffscreen.dll")

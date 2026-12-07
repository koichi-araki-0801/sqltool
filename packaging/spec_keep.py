"""packaging/sqltool.spec が使う「PySide6 の配下で残すもの」の判定（試験から読めるように spec の外に置く）。

PySide6 の外（Python 本体・pyodbc・openpyxl など）は全部残す。QtSvg はアイコンを Python（QSvgRenderer）で描くために残す。
FileDialog・FolderDialog のため QtQuick/Dialogs（と、その代わりの画面が読む Qt.labs.folderlistmodel）を残す。
"""
import re

_QML_DIRS = ("Controls/Basic/", "Controls/impl/", "Templates/", "Effects/", "Window/", "Layouts/",
             "Dialogs/")
_DLLS = re.compile(
    r"^(Qt6(Core|Gui|Widgets|Network|Qml|QmlModels|QmlMeta|QmlWorkerScript|Quick|QuickControls2"
    r"|QuickControls2Basic|QuickControls2BasicStyleImpl|QuickControls2Impl|QuickTemplates2"
    r"|QuickEffects|QuickLayouts|OpenGL|Svg"
    r"|QuickDialogs2|QuickDialogs2QuickImpl|QuickDialogs2Utils|LabsFolderListModel)\.dll"
    r"|pyside6.*\.dll|shiboken6.*"
    r"|(msvcp|vcruntime|concrt|vccorlib)[0-9_a-z]*\.dll"
    r"|Qt(Core|Gui|Widgets|Network|Qml|Quick|QuickControls2|OpenGL|Svg)\.pyd)$",
    re.IGNORECASE,
)
_PLUGINS = {"plugins/platforms/qwindows.dll", "plugins/platforms/qoffscreen.dll",  # offscreen は --smoke 用
            "plugins/imageformats/qico.dll",
            "plugins/styles/qmodernwindowsstyle.dll"}
_TRANSLATIONS = {"translations/qtbase_ja.qm", "translations/qtdeclarative_ja.qm"}


def keep(dest: str) -> bool:
    d = dest.replace("\\", "/")
    if not d.startswith("PySide6/"):
        return True
    rest = d[len("PySide6/"):]
    if rest.startswith("qml/"):
        q = rest[len("qml/"):]
        if q.startswith(("QtQml/", "Qt/labs/folderlistmodel/")):
            return True
        if q.startswith("QtQuick/"):
            sub = q[len("QtQuick/"):]
            if "/" not in sub:
                return True
            if sub.startswith("Controls/") and "/" not in sub[len("Controls/"):]:
                return True
            return sub.startswith(_QML_DIRS)
        return False
    if rest.startswith("plugins/"):
        return rest in _PLUGINS
    if rest.startswith("translations/"):
        return rest in _TRANSLATIONS
    if "/" in rest:
        return False
    return bool(_DLLS.match(rest))

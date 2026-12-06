// 生成物。手で直さない。scripts/gen_theme.py で作り直す。元: theme/editor-tokens.css
pragma Singleton
import QtQuick

QtObject {
    property bool dark: false
    readonly property int radiusSm: 8
    readonly property int radiusMd: 10
    readonly property int radiusLg: 12
    readonly property int radiusXl: 16
    readonly property color overlay: "#80000000"
    readonly property int font11: 11
    readonly property int font12: 12
    readonly property int font13: 13
    readonly property int font14: 14
    readonly property int font15: 15
    readonly property int font16: 16
    property color shadowSmColor: dark ? "#000000" : "#5d646f"
    property real shadowSmOpacity: dark ? 0.4 : 0.059
    property real shadowSmBlur: dark ? 2 : 2
    property real shadowSmOffsetY: dark ? 1 : 1
    property color shadowMdColor: dark ? "#000000" : "#5d646f"
    property real shadowMdOpacity: dark ? 0.502 : 0.071
    property real shadowMdBlur: dark ? 14 : 24
    property real shadowMdOffsetY: dark ? 4 : 8
    property color shadowLgColor: dark ? "#000000" : "#3f4858"
    property real shadowLgOpacity: dark ? 0.62 : 0.161
    property real shadowLgBlur: dark ? 44 : 36
    property real shadowLgOffsetY: dark ? 18 : 12
    property color background: dark ? "#14161a" : "#fbfaf7"
    property color foreground: dark ? "#e6e4e0" : "#35383e"
    property color card: dark ? "#1c1e22" : "#fffefc"
    property color cardForeground: dark ? "#e6e4e0" : "#35383e"
    property color popover: dark ? "#202327" : "#fffefc"
    property color popoverForeground: dark ? "#e6e4e0" : "#35383e"
    property color primary: dark ? "#4b9bcf" : "#3783b4"
    property color primaryHover: dark ? "#5eade2" : "#085d90"
    property color primarySoft: dark ? "#203b50" : "#dcf0ff"
    property color primaryForeground: dark ? "#f9f8f6" : "#fdfcf9"
    property color secondary: dark ? "#24262a" : "#f5f3f0"
    property color secondaryForeground: dark ? "#e0deda" : "#35383e"
    property color muted: dark ? "#24262a" : "#f5f3f0"
    property color mutedForeground: dark ? "#8f9298" : "#6b6f76"
    property color accent: dark ? "#2b2e32" : "#f0ede9"
    property color accentForeground: dark ? "#e6e4e0" : "#35383e"
    property color destructive: dark ? "#da534f" : "#c53732"
    property color destructiveHover: dark ? "#c43f3e" : "#ac1a1c"
    property color destructiveForeground: dark ? "#f9f8f6" : "#fdfcf9"
    property color success: dark ? "#60a37d" : "#4c8b68"
    property color successForeground: dark ? "#0b0d12" : "#fdfcf9"
    property color warning: dark ? "#dab060" : "#cc9c42"
    property color warningForeground: dark ? "#f0d08f" : "#492f0e"
    property color canvasBackdrop: dark ? "#262b36" : "#e4e7ec"
    property color changeMark: dark ? "#377ab8" : "#377ab8"
    property color border: dark ? "#303338" : "#e5e3de"
    property color input: dark ? "#3f4248" : "#d3d1cb"
    property color ring: dark ? "#4b9bcf" : "#3783b4"
}

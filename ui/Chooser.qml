import QtQuick
import QtQuick.Layouts
import qs.Commons

Tool {
  id: button
  required property var desk
  required property string kind
  readonly property var config: desk.settings
  readonly property bool automatic: kind === "source" && desk.automatic(config)
  readonly property bool compact: desk.cramped && !desk.setup
  readonly property string value: automatic ? "auto" : config[kind] || ""
  enabled: !automatic
  opacity: automatic ? 0.9 : enabled ? 1 : 0.45
  label: kind === "engine" ? (desk.receiving ? desk.receiving.label : value)
       : kind === "mode" ? desk.tr.t(value)
       : desk.setup && automatic && !desk.cramped ? desk.tr.t("detect")
       : desk.fitLanguage(value, !desk.setup && desk.tiny ? 0 : width - leftPadding - rightPadding)
  hint: desk.tr.t("choose." + kind).arg(kind === "target" || (kind === "source" && !automatic) ? desk.language(value) : label)
  Layout.fillWidth: true
  Layout.minimumWidth: 0
  Layout.preferredWidth: compact ? -1 : Style.space(kind === "engine" ? 170 : kind === "mode" ? 114 : desk.tiny ? 80 : 120)
  bordered: (desk.setup || compact) && !automatic
  fontSize: compact ? Style.font.bodySmall : desk.tiny ? Math.min(Style.font.body, Style.font.baseSize) : Style.font.body
  horizontalPadding: Style.space(compact ? 4 : desk.tiny ? 17 : 22)
  leftPadding: Style.space(desk.tiny ? 4 : 8)
  rightPadding: Style.space(20)
  leftAlign: true
  onClicked: desk.pick(button, kind)
  Label {
    Accessible.ignored: true
    anchors.right: parent.right
    anchors.rightMargin: Style.space(button.desk.tiny ? 3 : 6)
    anchors.verticalCenter: parent.verticalCenter
    visible: !button.automatic && !button.compact
    text: "󰅀"
    opacity: 0.9
  }
}

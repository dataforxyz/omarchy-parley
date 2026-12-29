import QtQuick
import qs.Commons

Tool {
  id: button
  required property var desk
  required property string kind
  property bool compact: false
  readonly property var config: desk.service.settings
  readonly property string value: config[kind] || ""
  label: kind === "engine" ? (desk.service.engine ? desk.service.engine.label : value)
       : kind === "mode" ? desk.tr.t(value)
       : kind === "layout" ? desk.tr.t("layout." + value)
       : compact && value !== "auto" ? value.toUpperCase() : desk.language(value)
  hint: desk.tr.t("choose." + kind).arg(label)
  horizontalPadding: Style.space(15)
  leftPadding: Style.space(6)
  rightPadding: Style.space(19)
  leftAlign: true
  onClicked: desk.pick(button, kind)
  Label {
    anchors.right: parent.right
    anchors.rightMargin: Style.space(4)
    anchors.verticalCenter: parent.verticalCenter
    text: "󰅀"
    opacity: 0.8
  }
}

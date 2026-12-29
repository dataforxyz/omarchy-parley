import QtQuick
import QtQuick.Controls.Basic as Controls
import qs.Commons
import qs.Commons as Commons

Controls.TextField {
  id: field
  property string hint: ""
  implicitHeight: Style.space(34)
  color: Commons.Color.foreground
  selectionColor: Style.selectionFillFor(color, Commons.Color.accent)
  selectedTextColor: color
  font.family: Style.font.family
  font.pixelSize: Style.font.subtitle
  leftPadding: Style.spacing.controlPaddingX
  rightPadding: leftPadding
  Accessible.name: hint
  maximumLength: 512
  background: Rectangle {
    color: Style.normalFillFor(Commons.Color.foreground, Commons.Color.accent)
    radius: Style.cornerRadius
    border.color: field.activeFocus ? Commons.Color.accent : Util.alpha(Commons.Color.foreground, 0.25)
    Label {
      anchors.fill: parent
      anchors.margins: field.leftPadding
      text: field.hint
      opacity: 0.65
      visible: !field.text && !field.preeditText
    }
  }
}

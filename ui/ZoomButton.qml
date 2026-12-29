import QtQuick

Tool {
  required property var desk
  required property int step
  label: step > 0 ? "A+" : "A−"
  hint: desk.tr.t(step > 0 ? "larger" : "smaller")
  enabled: step > 0 ? desk.settings.textSize < 40 : desk.settings.textSize > 10
  onClicked: desk.zoom(step)
}

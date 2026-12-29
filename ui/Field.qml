import QtQuick
import qs.Commons
import qs.Ui as Ui
import "Data.js" as Data

Ui.TextField {
  property string hint: ""
  implicitHeight: Style.space(34)
  font.pixelSize: Style.font.subtitle
  placeholderText: Data.neutral(hint)
  placeholderTextColor: Util.alpha(foreground, 0.9)
  Accessible.name: hint
  maximumLength: 512
}

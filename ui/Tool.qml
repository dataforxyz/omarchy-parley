import QtQuick
import qs.Ui as Ui
import qs.Commons
import "Data.js" as Data

Ui.Button {
  property string label: ""
  property string hint: ""
  focusable: true
  horizontalPadding: Style.space(!label && Window.width < Style.space(300) ? 3 : 7)
  verticalPadding: Style.space(4)
  implicitHeight: Style.spacing.controlHeight
  text: Data.neutral(label)
  tooltipText: Data.neutral(hint)
  opacity: enabled ? 1 : 0.45
  Accessible.role: Accessible.Button
  Accessible.name: hint || label
  Accessible.onPressAction: if (enabled) clicked()
}

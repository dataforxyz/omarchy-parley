import QtQuick
import qs.Ui as Ui
import qs.Commons
import "Data.js" as Data

Ui.Button {
  property bool checkable: false
  property string label: ""
  property string hint: ""
  focusable: true
  horizontalPadding: Style.space(7)
  verticalPadding: Style.space(4)
  implicitHeight: Style.spacing.controlHeight
  text: Data.neutral(label)
  tooltipText: Data.neutral(hint)
  opacity: enabled ? 1 : 0.45
  Accessible.role: checkable ? Accessible.CheckBox : Accessible.Button
  Accessible.checkable: checkable
  Accessible.checked: checkable && (active || selected)
  Accessible.name: hint || label
  Accessible.onPressAction: if (enabled) clicked()
}

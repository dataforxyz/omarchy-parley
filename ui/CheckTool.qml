import QtQuick

Tool {
  Accessible.role: Accessible.CheckBox
  Accessible.checkable: true
  Accessible.checked: active || selected
  Accessible.onToggleAction: Accessible.pressAction()
}

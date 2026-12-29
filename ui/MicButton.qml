import QtQuick

Tool {
  required property var desk
  iconText: active ? "󰍬" : "󰍭"
  hint: desk.micChange || desk.tr.t(active ? "micOff" : "micOn")
  foreground: active ? desk.accent : desk.ink
  checkable: true
  Accessible.name: desk.tr.t("microphone")
  active: desk.current.mic
  bordered: desk.setup
  onClicked: desk.service.change({mic: !desk.settings.mic})
}

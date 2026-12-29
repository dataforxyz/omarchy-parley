import QtQuick
import QtQuick.Layouts
import qs.Commons

RowLayout {
  id: tabs
  required property var popup
  required property var titles
  property var icons: []
  property bool second: false
  // Qt exposes the visual container as the accessible dialog.
  Component.onCompleted: popup.contentItem.parent.Accessible.name = popup.tr.t(titles[0])
  function focusTab() { choices.itemAt(second ? 1 : 0).forceActiveFocus() }
  Keys.onPressed: event => {
    const key = Util.readingKey(event)
    if (key !== Qt.Key_Left && key !== Qt.Key_Right) return
    event.accepted = true
    second = key === Qt.Key_Right
    focusTab()
  }
  Repeater {
    id: choices
    model: 2
    Tool {
      required property int index
      label: tabs.popup.tr.t(tabs.titles[index])
      iconText: tabs.icons[index] || ""
      Accessible.role: Accessible.PageTab
      Accessible.selected: selected
      selected: tabs.second === (index === 1)
      onClicked: tabs.second = index === 1
    }
  }
  Item { Layout.fillWidth: true }
  Tool { iconText: "󰅖"; hint: tabs.popup.tr.t(tabs.titles[2]); onClicked: tabs.popup.close() }
}

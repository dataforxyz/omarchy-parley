import QtQuick
import QtQuick.Layouts
import qs.Commons

Popup {
  id: popup
  required property var titles
  property var icons: []
  required property var view
  default property alias pages: body.data
  property alias tabs: tabs
  property bool secondTab: false
  readonly property bool shortForm: room < Style.space(350)
  property int gap: Style.space(shortForm ? 3 : 12)
  height: Math.min(room, contentItem.implicitHeight + 2 * padding)

  // Qt exposes the visual container as the accessible dialog.
  Component.onCompleted: contentItem.parent.Accessible.name = tr.t(titles[0])
  function focusTab() { choices.itemAt(secondTab ? 1 : 0).forceActiveFocus() }
  onOpened: view.activeFocusOnTab ? view.forceActiveFocus() : focusTab()
  onClosed: secondTab = false

  contentItem: ColumnLayout {
    id: body
    spacing: popup.gap

    // Keep paging available even when recording disables every test.
    Keys.onPressed: event => {
      // Help also accepts modified paging when its list has focus.
      if (!popup.view.activeFocus && (event.modifiers & ~Qt.KeypadModifier)) return
      if (event.key === Qt.Key_PageDown) popup.view.scrollBar.increase()
      else if (event.key === Qt.Key_PageUp) popup.view.scrollBar.decrease()
      else return
      event.accepted = true
    }
    RowLayout {
      id: tabs
      Keys.onPressed: event => {
        const key = Util.readingKey(event)
        if (key !== Qt.Key_Left && key !== Qt.Key_Right) return
        const fromList = popup.view.activeFocus
        popup.secondTab = key === Qt.Key_Right
        if (!fromList) popup.focusTab()
        event.accepted = true
      }
      Repeater {
        id: choices
        model: 2
        Tool {
          required property int index
          label: popup.tr.t(popup.titles[index])
          iconText: popup.icons[index] || ""
          Accessible.role: Accessible.PageTab
          Accessible.selected: selected
          selected: popup.secondTab === (index === 1)
          onClicked: popup.secondTab = index === 1
        }
      }
      Item { Layout.fillWidth: true }
      Tool { iconText: "󰅖"; hint: popup.tr.t(popup.titles[2]); onClicked: popup.close() }
    }
    Rule { Layout.fillWidth: true }
  }
}

import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui

Popup {
  id: help
  property bool shortcuts: false
  preferredWidth: 530
  height: Math.min(room, contentItem.implicitHeight + 2 * padding)
  onOpened: list.forceActiveFocus()
  onShortcutsChanged: {
    list.positionViewAtBeginning()
    if (opened) list.forceActiveFocus()
  }
  onClosed: shortcuts = false

  contentItem: ColumnLayout {
    spacing: Style.space(10)
    LayoutMirroring.enabled: Commons.I18n.rightToLeft
    LayoutMirroring.childrenInherit: true
    RowLayout {
      Tool {
        label: help.tr.t("guide")
        selected: !help.shortcuts
        onClicked: help.shortcuts = false
      }
      Tool {
        label: help.tr.t("shortcuts")
        selected: help.shortcuts
        onClicked: help.shortcuts = true
      }
      Item { Layout.fillWidth: true }
      Tool { iconText: "󰅖"; hint: help.tr.t("closeHelp"); onClicked: help.close() }
    }
    Rule { Layout.fillWidth: true }
    ListView {
      id: list
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.preferredHeight: contentHeight
      Layout.minimumHeight: 0
      activeFocusOnTab: true
      clip: true
      spacing: Style.space(help.shortcuts ? 8 : 14)
      boundsBehavior: Flickable.StopAtBounds
      Ui.WheelScroll { flickable: list }
      Controls.ScrollBar.vertical: ScrollHandle { id: bar }
      Keys.onPressed: event => {
        const key = Util.readingKey(event)
        event.accepted = true
        if (key === Qt.Key_Left || key === Qt.Key_Right) help.shortcuts = key === Qt.Key_Right
        else if (key === Qt.Key_PageDown) bar.increase()
        else if (key === Qt.Key_PageUp) bar.decrease()
        else if (key === Qt.Key_Home) list.positionViewAtBeginning()
        else if (key === Qt.Key_End) list.positionViewAtEnd()
        else event.accepted = false
      }
      model: help.shortcuts ? [
        ["Ctrl+Space", "record"], ["Ctrl+M", "mic"], ["Ctrl+H", "history"], ["Ctrl+I", "insights"],
        ["Ctrl++ / −", "zoom"], ["Ctrl+0", "reset"], ["Tab / Shift+Tab", "focus"],
        ["← ↑ → ↓ / Enter", "resize"], ["PgUp / PgDn", "scroll"], ["Home / End", "jump"],
        ["Ctrl+A / Ctrl+C", "copy"], ["Esc", "escape"], ["Ctrl+W", "close"]
      ] : [["setup", "guide.engine"], ["startListening", "guide.listen"], ["guide.silence", "guide.audio"],
           ["history", "guide.save"], ["insights", "guide.agent"]]
      delegate: GridLayout {
        required property var modelData
        width: list.width - (bar.visible ? bar.width : 0)
        columns: help.shortcuts ? 2 : 1
        rowSpacing: Style.space(3)
        Label {
          Layout.preferredWidth: help.shortcuts ? Style.space(146) : implicitWidth
          text: help.shortcuts ? parent.modelData[0] : help.tr.t(parent.modelData[0])
          color: help.desk.accent
          font.bold: !help.shortcuts
        }
        Label {
          Layout.fillWidth: true
          text: help.tr.t(parent.modelData[1])
          wrapMode: Text.Wrap
        }
      }
    }
  }
}

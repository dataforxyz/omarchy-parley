import QtQuick
import QtQuick.Layouts
import qs.Commons

TabbedPopup {
  id: help
  titles: ["guide", "shortcuts", "closeHelp"]
  preferredWidth: 530
  padding: Style.space(shortForm ? 8 : 14)
  gap: Style.space(10)
  view: list
  onSecondTabChanged: {
    list.positionViewAtBeginning()
    if (opened) list.forceActiveFocus()
  }

  ScrollList {
    id: list
    Accessible.name: help.tr.t(help.titles[help.secondTab ? 1 : 0])
    Layout.fillWidth: true
    Layout.fillHeight: true
    Layout.preferredHeight: contentHeight
    Layout.minimumHeight: 0
    cacheBuffer: model.length * Style.space(256)  // Measure the short guide's wrapped rows before End.
    spacing: Style.space(help.secondTab ? 8 : 14)
    Keys.forwardTo: [help.tabs]
    Keys.onPressed: event => {
      if (event.key === Qt.Key_Home) positionViewAtBeginning()
      else if (event.key === Qt.Key_End) positionViewAtEnd()
      else return
      event.accepted = true
    }
    model: help.secondTab ? [
      ["Ctrl+Space", "record"], ["Ctrl+,", "settings"], ["Ctrl+M", "mic"], ["Ctrl+H", "history"], ["Ctrl+I", "insights"],
      ["Ctrl++ / −", "zoom"], ["Ctrl+0", "reset"], ["Tab / Shift+Tab", "focus"],
      ["← ↑ → ↓ / Enter", "resize"], ["PgUp / PgDn", "scroll"], ["Home / End", "jump"],
      ["Ctrl+A / Ctrl+C", "copy"], ["Esc", "escape"], ["Ctrl+W", "close"]
    ] : [["setup", "guide.engine"], ["startListening", "guide.listen"], ["guide.silence", "guide.audio"],
         ["history", "guide.save"], ["support.report", "guide.support"], ["insights", "guide.agent"]]
    delegate: GridLayout {
      required property var modelData
      width: list.width - (list.scrollBar.visible ? list.scrollBar.width : 0)
      anchors.left: parent ? parent.left : undefined
      columns: help.secondTab && width >= Style.space(330) ? 2 : 1
      rowSpacing: Style.space(3)
      Label {
        Layout.preferredWidth: parent.columns === 2 ? Style.space(146) : implicitWidth
        text: help.secondTab ? parent.modelData[0] : help.tr.t(parent.modelData[0])
        color: help.desk.accent
        font.bold: !help.secondTab
      }
      Paragraph { text: help.tr.t(parent.modelData[1]) }
    }
  }
}

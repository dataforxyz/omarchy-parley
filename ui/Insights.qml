import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui

Item {
  id: insights
  required property var service
  required property var book
  readonly property var tr: service.strings
  property int index: 0
  readonly property int count: book.notes.count
  readonly property bool compact: width < Style.space(610)
  onCountChanged: index = Math.max(0, count - 1)

  Rule { width: parent.width }
  RowLayout {
    anchors.fill: parent
    anchors.leftMargin: Style.space(12)
    anchors.rightMargin: Style.space(12)
    spacing: Style.spacing.lg
    Label {
      visible: !insights.compact
      text: insights.tr.t("insights")
      font.bold: true
      color: Commons.Color.accent
    }
    Tool {
      iconText: Commons.I18n.rightToLeft ? "󰅂" : "󰅁"
      hint: insights.tr.t("previous")
      visible: insights.count > 1
      enabled: insights.index > 0
      onClicked: insights.index--
    }
    Flickable {
      id: view
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.topMargin: Style.space(insights.height < Style.space(52) ? 2 : 8)
      Layout.bottomMargin: Layout.topMargin
      activeFocusOnTab: true
      clip: true
      contentHeight: line.implicitHeight
      boundsBehavior: Flickable.StopAtBounds
      Ui.WheelScroll { flickable: view }
      Controls.ScrollBar.vertical: ScrollHandle {}
      Keys.onUpPressed: contentY = Math.max(0, contentY - Style.space(20))
      Keys.onDownPressed: contentY = Math.max(0, Math.min(contentHeight - height, contentY + Style.space(20)))
      Label {
        id: line
        width: parent.width - Style.space(10)
        text: insights.index < insights.count ? insights.book.notes.get(insights.index).words : insights.tr.t("waitingInsight")
        y: Math.max(0, (view.height - implicitHeight) / 2)
        font.pixelSize: Style.font.subtitle
        wrapMode: Text.Wrap
        opacity: insights.count ? 1 : 0.9
        onTextChanged: view.contentY = 0
      }
      Rectangle {
        width: parent.width
        height: view.height
        y: view.contentY
        visible: view.activeFocus
        color: "transparent"
        border.color: Commons.Color.accent
      }
    }
    Tool {
      iconText: Commons.I18n.rightToLeft ? "󰅁" : "󰅂"
      hint: insights.tr.t("next")
      visible: insights.count > 1
      enabled: insights.index < insights.count - 1
      onClicked: insights.index++
    }
    Tool {
      iconText: "󰆏"
      visible: insights.count > 0
      hint: insights.tr.t("copyInsight")
      onClicked: insights.service.copy(line.text)
    }
  }
}

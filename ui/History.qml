import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui

ColumnLayout {
  id: history
  required property var desk
  readonly property var service: desk.service
  readonly property var tr: service.strings
  property string removing: ""
  spacing: Style.spacing.lg
  readonly property var current: service.sessions[list.currentIndex]
  onVisibleChanged: if (!visible) delay.stop()
  function open(row) {
    if (row && row.id !== removing && !delay.running && !service.fetching) service.readSession(row.id)
  }
  function refresh() {
    removing = ""
    query.forceActiveFocus()
    service.search(query.text)
  }

  RowLayout {
    Layout.fillWidth: true
    Tool {
      iconText: Commons.I18n.rightToLeft ? "󰁔" : "󰁍"
      label: history.desk.tiny ? "" : history.tr.t("back")
      hint: history.tr.t("back")
      onClicked: history.desk.goLive()
    }
    Field {
      id: query
      Layout.fillWidth: true
      hint: history.tr.t("searchHistory")
      onTextEdited: {
        history.removing = ""
        delay.restart()
      }
      onAccepted: history.open(history.current)
      Keys.onDownPressed: list.incrementCurrentIndex()
      Keys.onUpPressed: list.decrementCurrentIndex()
      Timer {
        id: delay
        interval: 250
        onTriggered: history.service.search(query.text)
      }
    }
  }
  ListView {
    id: list
    Layout.fillWidth: true
    Layout.fillHeight: true
    model: history.service.sessions
    clip: true
    activeFocusOnTab: true
    keyNavigationEnabled: true
    highlightMoveDuration: 0
    Keys.onReturnPressed: history.open(history.current)
    Keys.onDeletePressed: if (currentItem && currentItem.canDelete) history.removing = currentItem.modelData.id
    Ui.WheelScroll { flickable: list; stepHeight: Style.space(58) }
    Controls.ScrollBar.vertical: ScrollHandle {}
    Label {
      anchors.centerIn: parent
      visible: !list.count
      text: history.tr.t(history.service.fetching ? "loading" : query.text ? "noMatches" : "noHistory")
    }
    delegate: Rectangle {
      id: entry
      required property var modelData
      required property int index
      readonly property bool confirm: history.removing === modelData.id
      readonly property bool canDelete: !modelData.live && !(history.service.active && history.service.sessionId === modelData.id)
      Accessible.role: Accessible.ListItem
      readonly property string preview: modelData.preview.slice(0, 300).replace(/\s+/g, " ")
      Accessible.name: history.desk.date(modelData.t) + " · " + preview
      Accessible.onPressAction: history.open(modelData)
      width: list.width
      height: Style.space(64)
      color: area.containsMouse || entry.ListView.isCurrentItem ? Style.hoverFillFor(Commons.Color.foreground, Commons.Color.accent) : "transparent"
      border.color: entry.ListView.isCurrentItem && list.activeFocus ? Commons.Color.accent : "transparent"

      MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        enabled: !entry.confirm
        cursorShape: Qt.PointingHandCursor
        onClicked: history.open(entry.modelData)
      }
      RowLayout {
        anchors.fill: parent
        anchors.margins: Style.spacing.lg
        Column {
          Layout.fillWidth: true
          spacing: Style.spacing.sm
          Label {
            width: parent.width
            text: entry.confirm ? history.tr.t("confirmDelete") : history.desk.date(entry.modelData.t)
            font.bold: true
            color: entry.confirm ? history.desk.urgent : history.desk.accent
          }
          Label {
            width: parent.width
            text: entry.preview
            font.pixelSize: Style.font.subtitle
          }
        }
        Label {
          visible: !entry.confirm && (!entry.canDelete || history.width > Style.space(560))
          text: entry.canDelete ? history.desk.duration(Number.isFinite(entry.modelData.duration) ? entry.modelData.duration : entry.modelData.seconds) : history.tr.t("state.listening")
          opacity: 0.88
        }
        Tool {
          visible: entry.canDelete
          label: entry.confirm ? history.tr.t("delete") : ""
          iconText: "󰆴"
          hint: history.tr.t("delete")
          foreground: entry.confirm ? history.desk.urgent : history.desk.ink
          onClicked: {
            if (entry.confirm) {
              history.service.removeSession(entry.modelData.id, query.text)
              history.removing = ""
            } else history.removing = entry.modelData.id
          }
        }
        Tool {
          visible: entry.confirm
          label: history.tr.t("cancel")
          onClicked: history.removing = ""
        }
      }
    }
  }
}

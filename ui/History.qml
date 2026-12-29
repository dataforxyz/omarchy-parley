import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

ColumnLayout {
  id: history
  required property var desk
  readonly property var service: desk.service
  readonly property var tr: service.strings
  property string removing: ""
  spacing: Style.spacing.lg
  readonly property var current: service.sessions[list.currentIndex]
  readonly property bool ready: !delay.running && !service.fetching
  onVisibleChanged: if (!visible) delay.stop()
  function open(row) {
    if (row && !removing && ready) service.readSession(row.id)
  }
  function cancelDelete() {
    removing = ""
    // The list is a focus scope and would restore the last button.
    if (list.currentItem) list.currentItem.forceActiveFocus()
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
  ScrollList {
    id: list
    Layout.fillWidth: true
    Layout.fillHeight: true
    model: history.service.sessions
    Accessible.name: history.tr.t("history")
    onModelChanged: history.removing = ""
    keyNavigationEnabled: !history.removing
    stepHeight: Style.space(64)
    Keys.onReturnPressed: history.open(history.current)
    Keys.onEnterPressed: history.open(history.current)
    Keys.onDeletePressed: if (history.ready && !history.removing && currentItem && currentItem.canDelete) history.removing = currentItem.modelData.id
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
      Accessible.selected: ListView.isCurrentItem
      readonly property string preview: modelData.preview.slice(0, 300).replace(/\s+/g, " ")
      readonly property string date: history.desk.date(modelData.t)
      Accessible.name: date + " · " + preview
      Accessible.onPressAction: history.open(modelData)
      width: list.width
      height: Style.space(64)
      color: area.containsMouse || entry.ListView.isCurrentItem ? Style.hoverFillFor(Commons.Color.foreground, Commons.Color.accent) : "transparent"
      border.color: entry.ListView.isCurrentItem && list.activeFocus ? Commons.Color.accent : "transparent"

      MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        enabled: !history.removing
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
            text: entry.date
            Accessible.ignored: true
            font.bold: true
            color: entry.confirm ? history.desk.urgent : history.desk.accent
          }
          Label {
            width: parent.width
            text: entry.confirm ? history.tr.t("confirmDelete") : entry.preview
            Accessible.ignored: !entry.confirm
            font.pixelSize: Style.font.subtitle
          }
        }
        Label {
          visible: !entry.confirm && (!entry.canDelete || history.width > Style.space(560))
          text: entry.canDelete ? history.desk.duration(Number.isFinite(entry.modelData.duration) ? entry.modelData.duration : entry.modelData.seconds) : history.tr.t("state.listening")
          opacity: 0.88
        }
        Tool {
          id: remove
          enabled: history.ready
          visible: entry.canDelete && (!history.removing || entry.confirm)
          activeFocusOnTab: entry.ListView.isCurrentItem
          Accessible.name: hint + " · " + entry.date
          KeyNavigation.tab: entry.confirm ? cancel : null
          label: entry.confirm ? history.tr.t("delete") : ""
          iconText: "󰆴"
          hint: history.tr.t("delete")
          foreground: entry.confirm ? history.desk.urgent : history.desk.ink
          onClicked: {
            if (entry.confirm) {
              history.service.removeSession(entry.modelData.id, query.text)
              history.cancelDelete()
            } else {
              list.currentIndex = entry.index
              history.removing = entry.modelData.id
            }
          }
        }
        Tool {
          id: cancel
          visible: entry.confirm
          onVisibleChanged: if (visible) forceActiveFocus()
          KeyNavigation.tab: remove
          label: history.tr.t("cancel")
          onClicked: history.cancelDelete()
        }
      }
    }
  }
}

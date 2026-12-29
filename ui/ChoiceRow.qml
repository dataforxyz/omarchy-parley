import QtQuick
import qs.Commons
import qs.Commons as Commons

Rectangle {
  id: row
  required property var modelData
  required property int index
  property alias selectable: hit.enabled
  signal activated()
  width: ListView.view.width
  color: ListView.isCurrentItem || hit.containsMouse
      ? Style.hoverFillFor(Commons.Color.foreground, Commons.Color.accent) : "transparent"
  Accessible.role: Accessible.ListItem
  Accessible.selected: ListView.isCurrentItem
  Accessible.onPressAction: if (selectable) activated()

  MouseArea {
    id: hit
    anchors.fill: parent
    hoverEnabled: true
    cursorShape: Qt.PointingHandCursor
    onClicked: row.activated()
  }
}

import QtQuick
import QtQuick.Controls.Basic as Controls
import qs.Ui as Ui

ListView {
  id: list
  property alias scrollBar: bar
  property alias stepHeight: wheel.stepHeight
  clip: true
  activeFocusOnTab: true
  Accessible.role: Accessible.List
  boundsBehavior: Flickable.StopAtBounds
  highlightMoveDuration: 0
  Ui.WheelScroll { id: wheel; flickable: list }
  Controls.ScrollBar.vertical: ScrollHandle { id: bar }
}

import QtQuick
import QtQuick.Controls.Basic as Controls
import qs.Commons
import qs.Commons as Commons

Controls.ScrollBar {
  id: bar
  visible: size < 1
  padding: 0
  stepSize: size * 0.9
  minimumSize: Math.min(1, Style.space(20) / Math.max(1, height))
  implicitWidth: Style.space(10)
  background: null
  contentItem: Item {
    Rectangle {
      anchors.horizontalCenter: parent.horizontalCenter
      height: parent.height
      width: Style.space(bar.hovered || bar.pressed ? 6 : 3)
      color: bar.hovered || bar.pressed ? Commons.Color.accent : Util.alpha(Commons.Color.foreground, 0.42)
      radius: Style.cornerRadius
    }
  }
}

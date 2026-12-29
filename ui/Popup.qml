import QtQuick
import QtQuick.Controls.Basic as Controls
import qs.Commons
import qs.Commons as Commons

Controls.Popup {
  required property var desk
  readonly property var service: desk.service
  readonly property var tr: service.strings
  property int preferredWidth: 440
  readonly property int room: Math.max(0, desk.height - desk.popupInset - Style.space(16))
  modal: true
  focus: true
  Component.onCompleted: {
    contentItem.LayoutMirroring.enabled = Qt.binding(() => Commons.I18n.rightToLeft)
    contentItem.LayoutMirroring.childrenInherit = true
  }
  padding: Style.space(14)
  width: Math.min(desk.width - Style.space(16), Style.space(preferredWidth))
  x: Math.round((desk.width - width) / 2)
  y: Math.max(desk.popupInset, Math.round((desk.height - height) / 2))
  background: Rectangle {
    color: Commons.Color.background
    border.color: Commons.Color.popups.border
    radius: Style.cornerRadius
  }
  Controls.Overlay.modal: Rectangle { color: Util.alpha(Commons.Color.background, 0.38) }
}

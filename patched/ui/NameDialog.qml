import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Controls
import qs.Commons
import qs.Commons as Commons

Controls.Popup {
  id: dialog
  required property var desk
  readonly property var service: desk.service
  readonly property var tr: service.strings
  property int number: 0
  modal: true
  focus: true
  width: Math.min(desk.width - Style.space(20), Style.space(360))
  padding: Style.space(8)
  background: Rectangle {
    color: Commons.Color.background
    border.color: Commons.Color.popups.border
    radius: Style.cornerRadius
  }
  function edit(button, n) {
    number = n
    const at = button.mapToItem(desk, 0, 0)
    x = Math.max(6, Math.min(desk.width - width - 6, at.x + (Commons.I18n.rightToLeft ? button.width - width : 0)))
    y = Math.max(6, Math.min(desk.height - height - 6, at.y - padding))
    name.text = service.archive.name(n)
    open()
    name.forceActiveFocus()
    name.selectAll()
  }
  function save() {
    service.speakers.rename(number, name.text.trim())
    close()
  }
  contentItem: RowLayout {
    LayoutMirroring.enabled: Commons.I18n.rightToLeft
    LayoutMirroring.childrenInherit: true
    Field {
      id: name
      Layout.fillWidth: true
      hint: dialog.tr.t("speaker").arg(Commons.I18n.formatNumber(dialog.number))
      maximumLength: 128
      onAccepted: dialog.save()
    }
    Tool {
      label: dialog.tr.t("save")
      active: true
      foreground: dialog.desk.accent
      onClicked: dialog.save()
    }
    Tool {
      iconText: "󰅖"
      hint: dialog.tr.t("cancel")
      onClicked: dialog.close()
    }
  }
}

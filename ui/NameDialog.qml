import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

Popup {
  id: dialog
  property int number: 0
  preferredWidth: 360
  padding: Style.space(8)
  function edit(n) {
    number = n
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
      maximumLength: 100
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

import QtQuick
import QtQuick.Layouts
import qs.Commons as Commons

RowLayout {
  id: controls
  required property var models
  required property bool missing
  readonly property var tr: models.service.strings
  property bool confirmRemove: false
  onVisibleChanged: confirmRemove = false

  Label {
    Layout.fillWidth: true
    text: controls.models.running && controls.models.removing ? controls.tr.t("removing")
      : controls.models.running
      ? controls.tr.t("downloading").arg(Commons.I18n.formatNumber(controls.models.downloaded / 1e6, 0)).arg(Commons.I18n.formatNumber(controls.models.bytes / 1e6, 0))
      : controls.models.failed ? controls.tr.t("error.local")
      : controls.missing ? (controls.models.bytes > 0 ? controls.tr.t("downloadSize").arg(Commons.I18n.formatNumber(controls.models.bytes / 1e6, 0)) : controls.tr.t("loading"))
      : controls.tr.t(controls.confirmRemove ? "confirmRemove" : "installed")
    wrapMode: Text.Wrap
  }
  Tool {
    visible: controls.confirmRemove && !controls.models.running
    label: controls.tr.t("cancel")
    onClicked: controls.confirmRemove = false
  }
  Tool {
    label: controls.tr.t(controls.models.running ? "cancel" : controls.models.failed ? "retry" : controls.missing ? "download" : "remove")
    enabled: !controls.models.checking && (!controls.missing || controls.models.bytes > 0 || controls.models.failed)
    bordered: true
    onClicked: {
      if (controls.models.running) controls.models.cancel()
      else if (controls.models.failed) controls.models.check()
      else if (controls.missing || controls.confirmRemove) {
        controls.models.install(!controls.missing)
        controls.confirmRemove = false
      } else controls.confirmRemove = true
    }
  }
}

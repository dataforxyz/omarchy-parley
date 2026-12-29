import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Controls
import qs.Commons

Popup {
  id: dialog
  readonly property var models: service.speakerModels
  closePolicy: models.running ? Controls.Popup.NoAutoClose : Controls.Popup.CloseOnEscape | Controls.Popup.CloseOnPressOutside
  onOpened: {
    models.check()
    count.clear()
    count.forceActiveFocus()
  }
  onClosed: if (models.running) models.cancel()
  function submit() {
    if (!start.enabled) return
    service.speakers.identify(count.text)
    close()
  }
  contentItem: ColumnLayout {
    spacing: Style.space(dialog.desk.tiny ? 6 : 10)
    RowLayout {
      Label {
        Layout.fillWidth: true
        font.pixelSize: Style.font.title
        font.bold: true
        text: dialog.tr.t("identify")
      }
      Tool {
        iconText: "󰅖"
        visible: !dialog.models.running
        hint: dialog.tr.t("dismiss")
        onClicked: dialog.close()
      }
    }
    Paragraph {
      text: dialog.tr.t("speakerPrivacy")
      opacity: 0.85
    }
    ModelControls {
      visible: !dialog.models.ready || dialog.models.checking || dialog.models.failed
      models: dialog.models
      missing: true
      onVisibleChanged: if (!visible && dialog.opened && dialog.models.ready) count.forceActiveFocus()
    }
    RowLayout {
      Paragraph { text: dialog.tr.t("count") }
      Field {
        id: count
        hint: dialog.tr.t("auto")
        Accessible.name: dialog.tr.t("count")
        Layout.preferredWidth: Style.space(74)
        inputMethodHints: Qt.ImhDigitsOnly
        validator: RegularExpressionValidator { regularExpression: /([1-9]|[12][0-9]|3[0-2])?/ }
        onAccepted: dialog.submit()
      }
      Tool {
        id: start
        label: dialog.tr.t("identifyNow")
        foreground: dialog.desk.accent
        active: true
        enabled: dialog.models.ready && !dialog.models.checking && !dialog.models.failed &&
                 !dialog.service.speakers.running && !dialog.service.speakers.naming
        onClicked: dialog.submit()
      }
    }
  }
}

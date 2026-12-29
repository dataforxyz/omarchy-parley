import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Controls
import qs.Commons
import qs.Commons as Commons

Controls.Popup {
  id: dialog
  required property var desk
  readonly property var service: desk.service
  readonly property var models: service.speakerModels
  readonly property var tr: service.strings
  modal: true
  focus: true
  x: (desk.width - width) / 2
  y: Math.max(desk.popupInset, (desk.height - height) / 2)
  width: Math.min(desk.width - Style.space(20), Style.space(440))
  padding: Style.space(14)
  background: Rectangle {
    color: Commons.Color.background
    border.color: Commons.Color.popups.border
    radius: Style.cornerRadius
  }
  Controls.Overlay.modal: Rectangle { color: Util.alpha(Commons.Color.background, 0.38) }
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
    LayoutMirroring.enabled: Commons.I18n.rightToLeft
    LayoutMirroring.childrenInherit: true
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
    Label {
      Layout.fillWidth: true
      text: dialog.tr.t("speakerPrivacy")
      wrapMode: Text.Wrap
      opacity: 0.85
    }
    ModelControls {
      visible: !dialog.models.ready || dialog.models.checking || dialog.models.failed
      models: dialog.models
      missing: true
    }
    RowLayout {
      Label {
        Layout.fillWidth: true
        text: dialog.tr.t("count")
        wrapMode: Text.Wrap
      }
      Field {
        id: count
        hint: dialog.tr.t("auto")
        Accessible.name: dialog.tr.t("count")
        Layout.preferredWidth: Style.space(74)
        inputMethodHints: Qt.ImhDigitsOnly
        validator: RegularExpressionValidator { regularExpression: /[1-9][0-9]*/ }
        onAccepted: dialog.submit()
        Keys.onReturnPressed: dialog.submit()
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

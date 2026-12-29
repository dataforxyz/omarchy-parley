import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui

Flickable {
  id: setup
  required property var desk
  readonly property var service: desk.service
  readonly property var tr: service.strings
  readonly property var engine: service.engine
  readonly property bool local: !!engine && engine.id === "local"
  readonly property bool shortForm: height < Style.space(370)
  readonly property bool missing: local && engine.available === "not-set-up"
  readonly property bool requireKey: service.needsKey || ["bad-key", "no-key"].includes(service.problem)
  property bool replaceKey: false
  property bool confirmRemove: false
  readonly property bool keyVisible: !!engine && !!engine.provider && (requireKey || replaceKey)

  contentHeight: column.implicitHeight + Style.space(shortForm ? 12 : 32)
  clip: true
  boundsBehavior: Flickable.StopAtBounds
  Ui.WheelScroll { flickable: setup }
  function reset() {
    secret.clear()
    replaceKey = false
    confirmRemove = false
  }
  onVisibleChanged: {
    reset()
    if (visible && missing) service.checkLocal()
  }
  onMissingChanged: if (visible && missing) service.checkLocal()
  onEngineChanged: reset()
  function finish() {
    if (!visible) return
    if (service.problem === "bad-key" || service.problem === "no-key") service.problem = ""
    service.change({setupDone: true})
    desk.setup = false
    service.begin()
  }
  function submit() {
    if (!start.enabled) return
    if (keyVisible) {
      service.saveKey(secret.text.trim(), setup.finish)
      secret.clear()
    } else finish()
  }

  // Keep the focused field reachable even in a short tiled window.
  Connections {
    target: setup.Window.window
    function onActiveFocusItemChanged() {
      const item = setup.Window.window && setup.Window.window.activeFocusItem
      if (!setup.visible || !item || !setup.contentItem.children.length) return
      let ancestor = item
      while (ancestor && ancestor !== column) ancestor = ancestor.parent
      if (!ancestor) return
      const y = item.mapToItem(setup.contentItem, 0, 0).y
      if (y < setup.contentY) setup.contentY = y
      else if (y + item.height > setup.contentY + setup.height) setup.contentY = y + item.height - setup.height
    }
  }

  ColumnLayout {
    id: column
    width: Math.min(setup.width - Style.space(40), Style.space(460))
    x: Math.round((setup.width - width) / 2)
    y: Math.max(Style.space(setup.shortForm ? 6 : 16), Math.round((setup.height - implicitHeight) / 2))
    spacing: Style.space(setup.shortForm ? 5 : 12)
    RowLayout {
      Label {
        text: "󰨖"
        font.pixelSize: setup.shortForm ? Style.font.heading : Style.font.displayLarge
        color: Commons.Color.accent
      }
      Label {
        text: "Parley"
        font.bold: true
        font.pixelSize: setup.shortForm ? Style.font.heading : Style.font.display
        Layout.fillWidth: true
      }
      Tool {
        visible: setup.service.settings.setupDone
        label: setup.tr.t("back")
        onClicked: setup.desk.setup = false
      }
    }
    Label {
      Layout.fillWidth: true
      visible: !setup.shortForm
      text: setup.tr.t("intro")
      wrapMode: Text.Wrap
      font.pixelSize: Style.font.subtitle
    }
    RowLayout {
      Layout.topMargin: setup.shortForm ? 0 : Style.spacing.lg
      enabled: !setup.service.installing && !setup.service.savingKey
      Chooser {
        desk: setup.desk
        kind: "engine"
        bordered: true
        Layout.fillWidth: true
        Layout.preferredWidth: 2
      }
      Chooser {
        desk: setup.desk
        kind: "mode"
        bordered: true
        Layout.fillWidth: true
        Layout.preferredWidth: 1.2
      }
    }
    Label {
      Layout.fillWidth: true
      text: setup.engine ? setup.desk.engineSummary(setup.engine) : ""
      wrapMode: Text.Wrap
      opacity: 0.88
    }
    RowLayout {
      visible: !!setup.engine && !!setup.engine.provider && !setup.keyVisible
      Label {
        Layout.fillWidth: true
        text: setup.tr.t("keyStored")
      }
      Tool { label: setup.tr.t("replace"); onClicked: setup.replaceKey = true }
    }
    Field {
      id: secret
      visible: setup.keyVisible
      enabled: !setup.service.savingKey
      Layout.fillWidth: true
      echoMode: TextInput.Password
      maximumLength: 16384
      inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
      hint: setup.tr.t("keyHint").arg(setup.desk.provider(setup.engine))
      onAccepted: setup.submit()
    }
    Label {
      visible: setup.keyVisible
      text: setup.tr.t(setup.engine && setup.engine.key === "unavailable" ? "error.keyring" : "keyring")
      Layout.fillWidth: true
      wrapMode: Text.Wrap
      opacity: 0.76
    }
    RowLayout {
      visible: setup.local
      Label {
        Layout.fillWidth: true
        text: setup.service.installing
          ? setup.tr.t("downloading").arg(Commons.I18n.formatNumber(setup.service.downloaded / 1e6, 0)).arg(Commons.I18n.formatNumber(setup.service.bytes / 1e6, 0))
          : setup.missing ? (setup.service.bytes > 0 ? setup.tr.t("downloadSize").arg(Commons.I18n.formatNumber(setup.service.bytes / 1e6, 0)) : setup.tr.t("loading"))
          : setup.tr.t(setup.confirmRemove ? "confirmRemove" : "installed")
        wrapMode: Text.Wrap
      }
      Tool {
        visible: setup.confirmRemove && !setup.service.installing
        label: setup.tr.t("cancel")
        onClicked: setup.confirmRemove = false
      }
      Tool {
        label: setup.tr.t(setup.service.installing ? "cancel" : setup.missing ? "download" : "remove")
        enabled: !setup.missing || setup.service.bytes > 0
        bordered: true
        onClicked: {
          if (setup.service.installing) setup.service.cancelInstall()
          else if (setup.missing || setup.confirmRemove) setup.service.install(!setup.missing)
          else setup.confirmRemove = true
        }
      }
    }
    RowLayout {
      Chooser {
        desk: setup.desk
        kind: "source"
        bordered: true
        Layout.fillWidth: true
        Layout.preferredWidth: 1
      }
      Label {
        visible: setup.service.settings.mode === "translate"
        text: Commons.I18n.rightToLeft ? "←" : "→"
      }
      Chooser {
        desk: setup.desk
        kind: "target"
        visible: setup.service.settings.mode === "translate"
        bordered: true
        Layout.fillWidth: true
        Layout.preferredWidth: 1
      }
    }
    Tool {
      id: start
      label: setup.tr.t("startListening")
      iconText: "󰐊"
      foreground: Commons.Color.accent
      active: true
      Layout.fillWidth: true
      Layout.topMargin: setup.shortForm ? 0 : Style.spacing.lg
      Layout.preferredHeight: Style.space(setup.shortForm ? 30 : 36)
      enabled: !!setup.engine && setup.service.ready && !setup.missing && !setup.service.installing && !setup.service.savingKey &&
               (!setup.keyVisible || secret.text.trim().length > 0)
      onClicked: setup.submit()
    }
  }
}

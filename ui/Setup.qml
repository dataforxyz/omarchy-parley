import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui
import "Data.js" as Data

Form {
  id: setup
  required property var desk
  readonly property var service: desk.service
  readonly property var tr: service.strings
  readonly property var engine: service.engine
  readonly property bool local: !!engine && engine.id === "local"
  readonly property string keyPage: !engine ? "" : engine.provider === "openai" ? Data.openaiKeys :
      engine.provider === "google" ? "https://aistudio.google.com/apikey" : ""
  readonly property bool shortForm: height < Style.space(430)
  readonly property bool missing: local && engine.available === "not-set-up"
  readonly property bool requireKey: service.needsKey || ["bad-key", "no-key"].includes(service.problem)
  property bool replaceKey: false
  readonly property bool keyVisible: !!engine && !!engine.provider && (requireKey || replaceKey)

  contentHeight: column.implicitHeight + Style.space(shortForm ? 12 : 32)
  function reset() {
    secret.clear()
    replaceKey = false
  }
  onVisibleChanged: {
    reset()
    contentY = 0
    if (visible && missing) service.localModels.check()
    if (visible && keyVisible) secret.forceActiveFocus()
  }
  onMissingChanged: if (visible && missing) service.localModels.check()
  onEngineChanged: reset()
  function finish() {
    if (!visible) return
    if (service.problem === "bad-key" || service.problem === "no-key") service.problem = ""
    service.confirmSetup()
    desk.setup = false
    service.begin()
  }
  function submit(listen = true) {
    if (!start.enabled) {
      if (keyVisible) secret.forceActiveFocus()
      return
    }
    if (keyVisible) {
      service.saveKey(secret.text.trim(), listen ? setup.finish : savedKey.focusCheck)
      secret.clear()
    } else finish()
  }

  ColumnLayout {
    id: column
    width: Math.min(setup.width - Style.space(32), Style.space(500))
    x: Math.round((setup.width - width) / 2)
    y: Math.max(Style.space(setup.shortForm ? 6 : 16), Math.round((setup.height - implicitHeight) / 2))
    spacing: Style.space(setup.shortForm ? 3 : 12)
    RowLayout {
      Label {
        text: "󰨖"
        Accessible.ignored: true
        font.pixelSize: setup.shortForm ? Style.font.heading : Style.font.displayLarge
        color: Commons.Color.accent
      }
      Label {
        text: "Parley"
        horizontalAlignment: Text.AlignLeft
        font.bold: true
        font.pixelSize: setup.shortForm ? Style.font.heading : Style.font.display
        Layout.fillWidth: true
      }
      Tool {
        iconText: "󰒓"
        label: column.width < Style.space(setup.service.settings.setupDone ? 420 : 380) ? "" : setup.tr.t("settings")
        hint: label ? "" : setup.tr.t("settings")
        onClicked: setup.desk.showSettings()
      }
      Tool {
        iconText: "󰋗"
        label: setup.desk.cramped ? "" : setup.tr.t("help")
        hint: label ? "" : setup.tr.t("help")
        onClicked: setup.desk.showHelp()
      }
      Tool {
        visible: setup.service.settings.setupDone
        label: setup.desk.tiny ? "" : setup.tr.t("back")
        iconText: label ? "" : Commons.I18n.rightToLeft ? "󰁔" : "󰁍"
        hint: label ? "" : setup.tr.t("back")
        onClicked: setup.desk.setup = false
      }
    }
    Paragraph {
      visible: !setup.shortForm
      text: setup.tr.t("intro")
      font.pixelSize: Style.font.subtitle
    }
    ChoicePair {
      desk: setup.desk
      enabled: !setup.service.localModels.running && !setup.service.savingKey
    }
    Paragraph {
      text: setup.engine ? setup.desk.engineSummary(setup.engine) : ""
      color: setup.desk.accent
    }
    SavedKey {
      id: savedKey
      desk: setup.desk
      visible: !!setup.engine && !!setup.engine.provider && !setup.keyVisible
      onReplace: { setup.replaceKey = true; secret.forceActiveFocus() }
    }
    GridLayout {
      id: entry
      visible: setup.keyVisible
      Layout.fillWidth: true
      Layout.minimumWidth: 0
      columns: width < Style.space(380) ? 2 : 3
      Field {
        id: secret
        enabled: !setup.service.savingKey
        Layout.columnSpan: entry.columns === 2 ? 2 : 1
        Layout.minimumWidth: 0
        Layout.fillWidth: true
        password: true
        passwordMaskDelay: 0
        font.pixelSize: setup.desk.cramped ? Style.font.bodySmall : Style.font.subtitle
        font.letterSpacing: text.length ? Math.round(Style.font.subtitle / 4) : 0
        maximumLength: 16384
        inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
        hint: setup.tr.t("keyHint").arg(setup.desk.provider(setup.engine))
        Accessible.description: hint
        onAccepted: setup.submit(false)
      }
      Tool {
        visible: !!setup.keyPage && !secret.text.trim()
        Layout.fillWidth: entry.columns === 2
        label: setup.tr.t("getKey")
        hint: setup.keyPage
        Accessible.name: label + " · " + setup.desk.provider(setup.engine)
        iconText: "󰏌"
        onClicked: Qt.openUrlExternally(setup.keyPage)
      }
      Tool {
        visible: !!secret.text.trim()
        Layout.fillWidth: entry.columns === 2
        label: setup.tr.t("saveKey")
        bordered: true
        enabled: start.enabled
        onClicked: setup.submit(false)
      }
      Tool {
        visible: setup.replaceKey && !setup.requireKey
        Layout.fillWidth: entry.columns === 2
        label: setup.tr.t("cancel")
        enabled: !setup.service.savingKey
        onClicked: { setup.reset(); savedKey.focusCheck() }
      }
    }
    Paragraph {
      visible: setup.keyVisible && (!setup.shortForm || (setup.engine && setup.engine.key === "unavailable"))
      text: setup.tr.t(setup.engine && setup.engine.key === "unavailable" ? "error.keyring" : "keyring")
      opacity: 0.9
    }
    Paragraph {
      visible: !!setup.engine && setup.engine.provider === "google"
      text: setup.tr.t("googleFree")
    }
    ModelControls {
      visible: setup.local
      models: setup.service.localModels
      missing: setup.missing
    }
    ChoicePair { desk: setup.desk; languages: true }
    GridLayout {
      columns: setup.desk.cramped ? 2 : 3
      CheckTool {
        Layout.fillWidth: setup.desk.cramped
        label: setup.tr.t("saveAudio")
        Accessible.description: setup.tr.t("consent")
        selected: setup.service.settings.saveAudio
        onClicked: setup.service.change({saveAudio: !setup.service.settings.saveAudio})
      }
      Ui.ToggleSwitch {
        checked: setup.service.settings.saveAudio
        trackHeight: Style.space(16)
        onToggled: setup.service.change({saveAudio: !checked})
      }
      Paragraph {
        Layout.columnSpan: setup.desk.cramped ? 2 : 1
        text: setup.tr.t("consent")
        font.pixelSize: Style.font.bodySmall
        opacity: 0.86
      }
    }
    RowLayout {
      Layout.topMargin: setup.shortForm ? 0 : Style.spacing.lg
      MicButton {
        desk: setup.desk
        label: setup.desk.tiny ? "" : setup.tr.t("microphone")
        Layout.fillHeight: true
      }
      Tool {
        id: start
        label: setup.tr.t(setup.missing ? "downloadFirst" : setup.keyVisible && !secret.text.trim() ? "keyFirst" :
                          setup.service.settings.mic ? "startMic" : "startListening")
        iconText: "󰐊"
        foreground: enabled ? setup.desk.accent : setup.desk.ink
        opacity: enabled ? 1 : 0.85
        active: enabled
        bordered: !enabled
        Layout.fillWidth: true
        Layout.preferredHeight: Style.space(setup.shortForm ? 30 : 36)
        enabled: !!setup.engine && setup.service.ready && !setup.missing && !setup.service.localModels.running && !setup.service.savingKey &&
                 (!setup.keyVisible || secret.text.trim().length > 0)
        onClicked: setup.submit()
      }
    }
  }
}

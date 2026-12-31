import QtQuick
import QtQuick.Layouts
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui
import "Data.js" as Data

FocusScope {
  id: workspace
  required property var service
  signal dismiss()
  readonly property var tr: service.strings
  readonly property var settings: service.settings
  readonly property var engine: service.engine
  readonly property var receiving: service.receiving
  readonly property var current: service.current
  readonly property string micChange: service.changingMic ?
      tr.t(current.mic ? "turningOff" : "turningOn") : ""
  readonly property string message: {
    if (micChange) return micChange
    const key = service.notice
    if (key && !(cramped && key === "promptCopied")) return tr.t(key)
    if (service.changingEngine) return tr.t("switching").arg(provider(engine))
    if (cramped && service.problem) return ""  // The full warning returns after dismissal.
    return (reading ? service.archive.incomplete : captioning && service.live.incomplete) ? tr.t(cramped ? "missed" : "incomplete") : ""
  }
  readonly property bool canConfigure: !service.busy || (service.active && service.confirmed && !service.stopping)
  readonly property bool recording: service.savingAudio && service.active
  readonly property bool willRecord: !service.busy && settings.saveAudio
  readonly property bool inHistory: !captioning && !service.busy
  readonly property var warningBook: service.live.storageWarning ? service.live :
      reading && service.archive.storageWarning ? service.archive : null
  readonly property string storageText: {
    if (!warningBook) return ""
    const key = warningBook.storageWarning
    const past = warningBook === service.archive || service.ended
    return tr.t((past && key !== "unsaved" ? "archive." : "error.") + key)
  }
  readonly property string errorText: {
    if (!service.problem) return ""
    const text = tr.t("error." + service.problem)
    if (service.problem !== "tooLarge") return text
    // Display a portable location. Only the CLI accesses session files.
    const base = (Quickshell.env("XDG_DATA_HOME") || "").startsWith("/") ? "$XDG_DATA_HOME" : "~/.local/share"
    return text.arg(base).arg(service.largeSession)
  }
  readonly property real popupInset: recording ? Style.space(44) : 0
  readonly property bool compact: width < Style.space(recording || willRecord ? 1040 : 920)
  readonly property bool tiny: width < Style.space(580)
  readonly property bool cramped: width < Style.space(370)
  readonly property bool showUsage: !cramped && !inHistory && !(tiny && (recording || willRecord))
  readonly property color ink: Commons.Color.foreground
  readonly property color accent: readable(Commons.Color.accent)
  readonly property color urgent: readable(Commons.Color.urgent)
  function readable(color) {
    const a = Util.luminance(color) + 0.05
    const b = Util.luminance(Commons.Color.background) + 0.05
    return Math.max(a, b) >= Math.min(a, b) * 4.5 ? color : Qt.tint(color, Util.alpha(ink, 0.7))
  }
  property bool setup: false
  Component.onCompleted: setup = service.needsSetup && !service.busy
  property string page: "live"
  readonly property bool captioning: page === "live"
  readonly property bool browsing: page === "history"
  readonly property bool reading: page === "archive"
  readonly property var archiveInfo: service.sessions.find(s => s.id === service.archivedId)
  LayoutMirroring.enabled: Commons.I18n.rightToLeft
  LayoutMirroring.childrenInherit: true
  focus: true

  function language(code) {
    if (!code) return ""
    if (code === "auto") return tr.t("auto")
    const name = Qt.locale(code).nativeLanguageName || code
    return tr.t("lang." + code, name.charAt(0).toUpperCase() + name.slice(1))
  }
  FontMetrics { id: bodyFont; font.family: Style.font.family; font.pixelSize: Style.font.body }
  function fitLanguage(code, room, optional = false) {
    // Reading a metric tracks font changes that leave the available width unchanged.
    if (room < bodyFont.averageCharacterWidth && optional) return ""
    const name = language(code)
    if (bodyFont.advanceWidth(name) <= room) return name
    const abbreviation = code && code !== "auto" ? code.toUpperCase() : name
    return optional && bodyFont.advanceWidth(abbreviation) > room ? "" : abbreviation
  }
  function automatic(config) {
    const info = service.engineFor(config.engine)
    return !!info && !info.sourceModes.includes(config.mode)
  }
  function duration(seconds) {
    const n = Math.max(0, Math.floor(seconds || 0))
    const parts = [Math.floor(n / 60) % 60, n % 60]
    if (n >= 3600) parts.unshift(Math.floor(n / 3600))
    return parts.map(v => Commons.I18n.formatNumber(v).padStart(2, Commons.I18n.zeroDigit)).join(":")
  }
  function date(timestamp) {
    return new Date(timestamp * 1000).toLocaleString(Qt.locale(Commons.I18n.formatLocale), Locale.ShortFormat)
  }
  function provider(e) {
    if (!e) return ""
    return e.provider === "openai" ? "OpenAI" : e.provider === "google" ? "Google" : e.provider || e.label || ""
  }
  function privacy(e) {
    if (!e) return tr.t("loading")
    return e.leaves ? tr.t("cloud").arg(provider(e)) : tr.t("private")
  }
  function engineSummary(e) {
    if (e.id === "local") return tr.t(e.available === "not-set-up" ? "localDownload" : "private")
    const mode = e.modes.includes(settings.mode) ? settings.mode : e.modes[0]
    const cost = e.cost[mode]
    if (!Number.isFinite(cost)) return privacy(e)
    const rate = settings.mic ? cost * 2 : cost
    return tr.t(settings.mic ? "estimateMic" : "estimate").arg(privacy(e)).arg(Commons.I18n.formatNumber(rate, 2))
  }
  readonly property real hourly: {
    const price = receiving && receiving.cost[current.mode]
    return Number.isFinite(price) ? price * (current.mic ? 2 : 1) : 0
  }
  function zoom(steps) {
    service.change({textSize: Math.min(40, Math.max(10, settings.textSize + steps))})
  }
  function pick(button, kind) { picker.show(button, kind) }
  function rename(number) { names.edit(number) }
  function showHelp() { help.open() }
  function showSettings(toggle = false) {
    if (identify.visible || names.visible) return
    picker.close()
    help.close()
    if (toggle && preferences.visible) preferences.close()
    else if (!preferences.visible) preferences.open()
  }
  function goLive() {
    identify.close()
    names.close()
    service.cancelQuery()
    page = "live"
  }
  function history() {
    page = "history"
    sessions.refresh()
  }
  function toggle() {
    if (service.busy) service.stop()
    else if (setup) wizard.submit()
    else {
      goLive()
      service.begin()
    }
  }
  function showErrorAction() {
    if (service.problem === "load") service.load()
    else if (service.problem === "save") service.flush()
    else setup = true
  }
  function back() {
    if (browsing && sessions.removing) sessions.cancelDelete()
    else if (reading) history()
    else if (browsing) goLive()
    else if (setup && settings.setupDone) setup = false
  }
  Connections {
    target: workspace.service
    function onSetupRequested() { workspace.setup = true }
    function onArchiveReady() { workspace.page = "archive" }
    function onActiveChanged() {
      if (workspace.service.active) {
        preferences.close()
        workspace.setup = false
        workspace.goLive()
      }
    }
  }
  // Keep stop and close available through modal dialogs, only in our active window.
  component WindowKey: Shortcut {
    context: Qt.ApplicationShortcut
    enabled: workspace.Window.active
    autoRepeat: false
  }
  WindowKey { sequence: "Ctrl+W"; onActivated: workspace.dismiss() }
  WindowKey { sequence: "Ctrl+,"; onActivated: workspace.showSettings(true) }
  WindowKey {
    sequence: "F1"
    onActivated: {
      if (help.opened) help.close()
      else if (!picker.visible && !identify.visible && !names.visible) {
        preferences.close()
        help.open()
      }
    }
  }
  WindowKey {
    sequence: "Ctrl+Space"
    onActivated: {
      picker.close()
      help.close()
      if (workspace.service.audioCheck.running) {
        workspace.service.audioCheck.cancel()
        return
      }
      if (preferences.visible && !workspace.service.busy) preferences.close()
      if (workspace.service.busy || !(identify.opened || names.opened)) workspace.toggle()
    }
  }
  Keys.onPressed: event => {
    const ctrl = event.modifiers & Qt.ControlModifier
    event.accepted = true
    if (event.key === Qt.Key_Escape) back()
    else if (ctrl && event.key === Qt.Key_H && !setup) browsing ? goLive() : history()
    else if (ctrl && event.key === Qt.Key_M && canConfigure && captioning) service.change({mic: !settings.mic})
    else if (ctrl && event.key === Qt.Key_I && !setup && captioning) service.change({insights: !settings.insights})
    else if (ctrl && (event.key === Qt.Key_Plus || event.key === Qt.Key_Equal)) zoom(1)
    else if (ctrl && event.key === Qt.Key_Minus) zoom(-1)
    else if (ctrl && event.key === Qt.Key_0) service.change({textSize: 16, split: 0.5})
    else event.accepted = false
  }

  component Alert: RowLayout {
    id: alert
    property bool storage: false
    readonly property string problem: workspace.service.problem
    readonly property bool retry: ["save", "load"].includes(problem)
    visible: storage ? !!workspace.warningBook : !!problem
    Layout.fillWidth: true
    Layout.margins: Style.space(workspace.tiny ? 2 : 6)
    Layout.leftMargin: Style.space(10)
    Paragraph {
      font.pixelSize: workspace.tiny ? Style.font.bodySmall : Style.font.body
      text: alert.storage ? workspace.storageText : workspace.errorText
      color: workspace.urgent
    }
    Tool {
      visible: !alert.storage && alert.problem === "translation-access"
      iconText: "󰏌"
      label: workspace.tiny ? "" : hint
      hint: workspace.tr.t("key.permissions")
      onClicked: Qt.openUrlExternally(Data.openaiKeys)
    }
    Tool {
      visible: !alert.storage && !workspace.service.busy && (alert.retry ||
               (workspace.captioning && !workspace.setup && workspace.service.setupProblem))
      label: workspace.tr.t(alert.retry ? "retry" : "setup")
      onClicked: workspace.showErrorAction()
    }
    Tool {
      iconText: "󰅖"
      hint: workspace.tr.t("dismiss")
      onClicked: {
        if (alert.storage) workspace.warningBook.dismissed = true
        else workspace.service.problem = ""
      }
    }
  }

  Picker { id: picker; desk: workspace }
  SpeakerDialog { id: identify; desk: workspace }
  NameDialog { id: names; desk: workspace }
  Help { id: help; desk: workspace }
  Preferences { id: preferences; desk: workspace }

  ColumnLayout {
    anchors.fill: parent
    spacing: 0

    Rectangle {
      visible: !workspace.setup && (!workspace.reading || workspace.service.busy)
      Layout.fillWidth: true
      implicitHeight: controls.implicitHeight + Style.space(workspace.tiny ? 8 : 16)
      color: Style.normalFillFor(workspace.ink, workspace.accent)

      GridLayout {
        id: controls
        anchors.centerIn: parent
        width: parent.width - Style.space(20)
        columnSpacing: Style.space(workspace.cramped ? 3 : 8)
        rowSpacing: Style.space(4)
        RowLayout {
          Layout.row: 0
          Layout.column: 0
          Layout.fillWidth: true
          spacing: Style.space(workspace.tiny ? 5 : 9)
          Tool {
            iconText: workspace.cramped ? "" : workspace.service.busy ? "󰓛" : "󰐊"
            label: workspace.tr.t(workspace.service.busy ? "stop" : "start")
            active: true
            foreground: workspace.service.busy ? workspace.urgent : workspace.accent
            horizontalPadding: Style.space(workspace.cramped ? 5 : 10)
            enabled: !workspace.service.stopping
            onClicked: workspace.toggle()
          }
          Label {
            visible: !workspace.cramped || !(workspace.recording || workspace.willRecord)
            Layout.fillWidth: workspace.cramped
            wrapMode: Text.Wrap
            text: workspace.tr.t(workspace.inHistory ? "history" : "state." + workspace.service.phase)
            font.bold: true
          }
          Label {
            visible: workspace.recording || workspace.willRecord
            Layout.fillWidth: workspace.cramped
            wrapMode: Text.Wrap
            color: workspace.recording ? workspace.urgent : workspace.ink
            font.bold: true
            text: workspace.recording ? "󰑊 " + workspace.tr.t(workspace.cramped ? "bar.recording" : "recording") : workspace.tr.t("willSave")
          }
          Label {
            visible: workspace.showUsage && (workspace.service.active || workspace.service.elapsed > 0)
            text: workspace.duration(workspace.service.elapsed)
          }
          Label {
            visible: workspace.showUsage && (Number.isFinite(workspace.service.cost) || workspace.hourly > 0)
            text: Number.isFinite(workspace.service.cost)
              ? workspace.tr.t("spent").arg(Commons.I18n.formatNumber(workspace.service.cost, 2))
              : workspace.tr.t("hourly").arg(Commons.I18n.formatNumber(workspace.hourly, 2))
            opacity: 0.9
          }
          Item { visible: !workspace.cramped; Layout.fillWidth: true }
        }
        RowLayout {
          enabled: workspace.canConfigure
          visible: workspace.captioning && !(workspace.compact && workspace.service.problem &&
              workspace.height < Style.space(workspace.warningBook ? 340 : 180))
          Layout.row: workspace.compact ? 1 : 0
          Layout.column: workspace.compact ? 0 : 1
          Layout.columnSpan: workspace.compact ? 2 : 1
          Layout.fillWidth: true
          Layout.maximumWidth: workspace.compact ? Infinity : implicitWidth
          spacing: Style.space(3)
          ChoicePair { desk: workspace }
          ChoicePair { desk: workspace; languages: true }
          MicButton { desk: workspace }
        }
        RowLayout {
          Layout.row: 0
          Layout.column: workspace.compact ? 1 : 2
          visible: workspace.captioning
          spacing: Style.space(4)
          Tool {
            iconText: "󰋚"
            hint: workspace.tr.t("history")
            onClicked: workspace.history()
          }
          Tool {
            iconText: "󰒓"
            hint: workspace.tr.t("settings")
            onClicked: workspace.showSettings()
          }
        }
      }
      Rule { width: parent.width; anchors.bottom: parent.bottom }
    }

    // Storage loss stays visible through retries and transient notices.
    Alert { storage: true }
    Alert { }

    Setup {
      id: wizard
      desk: workspace
      visible: workspace.setup
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.minimumHeight: 0
    }
    History {
      id: sessions
      desk: workspace
      visible: workspace.browsing && !workspace.setup
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.margins: Style.space(12)
    }

    RowLayout {
      visible: workspace.reading && !workspace.setup
      Layout.fillWidth: true
      Layout.margins: Style.space(6)
      Tool {
        label: workspace.tr.t("history")
        iconText: Commons.I18n.rightToLeft ? "󰁔" : "󰁍"
        onClicked: workspace.history()
      }
      Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        text: workspace.archiveInfo ? workspace.date(workspace.archiveInfo.t) : ""
        horizontalAlignment: Text.AlignHCenter
      }
      Tool {
        visible: workspace.service.archive.audio && !!workspace.archiveInfo && !workspace.archiveInfo.live
        enabled: !workspace.service.speakers.running || workspace.service.speakers.here
        label: workspace.service.speakers.here ? workspace.tr.t("progress").arg(
            Commons.I18n.formatNumber(Math.round(workspace.service.speakers.fraction * 100))) : workspace.tr.t("identify")
        iconText: workspace.service.speakers.here ? "󰅖" : "󰡉"
        hint: workspace.tr.t(workspace.service.speakers.here ? "cancel" : "identify")
        onClicked: {
          if (workspace.service.speakers.here) workspace.service.speakers.cancel()
          else identify.open()
        }
      }
      Tool {
        visible: workspace.service.busy
        label: workspace.tiny ? "" : workspace.tr.t("back")
        iconText: workspace.tiny ? "󰨖" : ""
        hint: workspace.tr.t("back")
        onClicked: workspace.goLive()
      }
    }

    component ReadingPage: Reading {
      desk: workspace
      visible: !workspace.setup && (archive ? workspace.reading : workspace.captioning)
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.minimumHeight: 0
    }
    ReadingPage { id: live; archive: false }
    ReadingPage { id: past; archive: true }

    Insights {
      service: workspace.service
      book: workspace.reading ? workspace.service.archive : workspace.service.live
      visible: !workspace.setup && (workspace.reading ? book.notes.count > 0 :
          workspace.captioning && workspace.settings.insights)
      Layout.fillWidth: true
      Layout.preferredHeight: Math.min(Style.space(90), Math.max(Style.space(workspace.cramped ? 28 : 44), workspace.height * 0.135))
    }

    Rule {
      visible: !workspace.setup
      Layout.fillWidth: true
    }
    RowLayout {
      id: footer
      visible: !workspace.setup
      Layout.fillWidth: true
      Layout.leftMargin: Style.space(10)
      Layout.rightMargin: Style.space(8)
      Layout.preferredHeight: Style.space(workspace.tiny ? 30 : 38)
      spacing: Style.space(workspace.cramped ? 1 : 4)
      Label {
        text: !workspace.inHistory && workspace.receiving && workspace.receiving.leaves ? "󰅟" : "󰌾"
        Accessible.ignored: true
        font.pixelSize: Style.font.icon
      }
      ColumnLayout {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: 0
        Paragraph {
          text: !workspace.inHistory ? workspace.privacy(workspace.receiving) : workspace.tr.t(
              workspace.reading && workspace.service.archive.audio && workspace.service.archive.saved &&
              workspace.service.problem !== "no-audio" ? "savedRecording" : "localHistory")
          font.pixelSize: Style.font.bodySmall
          maximumLineCount: 2
        }
        Paragraph {
          visible: !!workspace.message
          text: workspace.message
          font.pixelSize: Style.font.bodySmall
          color: workspace.accent
        }
      }
      Tool {
        iconText: "󰻞"
        hint: workspace.tr.t("showBoth")
        visible: !workspace.browsing && (workspace.reading ? past.translating : live.translating) &&
                 (!workspace.settings.showSource || !workspace.settings.showTarget)
        onClicked: workspace.service.change({showSource: true, showTarget: true})
      }
      Tool {
        iconText: (workspace.reading ? past.columns : live.columns) ? "󰕰" : "󰕯"
        hint: workspace.tr.t("choose.layout").arg(workspace.tr.t("layout." + workspace.settings.layout))
        visible: !workspace.browsing
        onClicked: workspace.pick(this, "layout")
      }
      RowLayout {
        visible: !workspace.browsing && !workspace.tiny
        spacing: footer.spacing
        ZoomButton { desk: workspace; step: -1 }
        ZoomButton { desk: workspace; step: 1 }
        Rule { Layout.preferredHeight: Style.space(16); Layout.margins: Style.space(4) }
      }
      Tool {
        visible: workspace.captioning
        readonly property bool copied: workspace.service.notice === "promptCopied"
        iconText: copied ? "󰄬" : "󰌷"
        onCopiedChanged: if (copied) Accessible.announce(workspace.tr.t("promptCopied"), Accessible.Polite)
        label: workspace.compact ? "" : workspace.tr.t("connect")
        hint: workspace.tr.t("connect")
        onClicked: workspace.service.connectAgent()
      }
      CheckTool {
        label: workspace.tiny ? "" : workspace.tr.t("insights")
        iconText: workspace.tiny ? "󰌵" : ""
        selected: workspace.settings.insights
        Accessible.name: workspace.tr.t("insights")
        hint: workspace.tr.t(workspace.settings.insights ? "disableInsights" : "enableInsights")
        visible: workspace.captioning
        onClicked: workspace.service.change({insights: !workspace.settings.insights})
      }
      Ui.ToggleSwitch {
        visible: workspace.captioning && !workspace.tiny
        checked: workspace.settings.insights
        trackHeight: Style.space(15)
        onToggled: workspace.service.change({insights: !workspace.settings.insights})
      }
      Tool {
        hint: workspace.tr.t("help")
        iconText: "󰋗"
        label: workspace.tiny ? "" : workspace.compact ? "F1" : workspace.tr.t("help")
        onClicked: help.open()
      }
    }
  }
}

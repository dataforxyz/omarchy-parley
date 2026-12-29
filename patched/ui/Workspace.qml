import QtQuick
import QtQuick.Layouts
import Quickshell
import QtQuick.Controls.Basic as Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui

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
    if (tiny && ["missed", "overloaded", "incomplete"].includes(key)) return tr.t("short." + key)
    if (key) return tr.t(key)
    return service.changingEngine ? tr.t("switching").arg(provider(engine)) : ""
  }
  readonly property bool canConfigure: !service.busy || (service.active && service.confirmed && !service.stopping)
  readonly property bool recording: service.savingAudio && service.active
  readonly property bool willRecord: !service.busy && settings.saveAudio
  readonly property bool savedRecording: reading && !service.busy && service.archive.audio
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
  readonly property bool compact: width < Style.space(recording || willRecord ? 980 : 880)
  readonly property bool tiny: width < Style.space(580)
  readonly property color ink: Commons.Color.foreground
  readonly property color accent: Commons.Color.accent
  readonly property color urgent: Commons.Color.urgent
  property bool setup: false
  Component.onCompleted: setup = service.needsSetup && !service.busy
  property string page: "live"
  readonly property bool browsing: page === "history"
  readonly property bool reading: page === "archive"
  readonly property var archiveInfo: service.sessions.find(s => s.id === service.archivedId)
  LayoutMirroring.enabled: Commons.I18n.rightToLeft
  LayoutMirroring.childrenInherit: true
  focus: true

  function language(code) {
    if (!code) return ""
    if (code === "auto") return tr.t("auto")
    const locale = Qt.locale(code)
    const name = locale.nativeLanguageName || code
    return tr.t("lang." + code, name.charAt(0).toUpperCase() + name.slice(1))
  }
  function automatic(config) {
    const info = service.engines.find(e => e.id === config.engine)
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
    const mode = e.modes.includes(settings.mode) ? settings.mode : e.modes[0]
    const cost = e.cost[mode]
    return Number.isFinite(cost) ? tr.t("estimate").arg(privacy(e)).arg(Commons.I18n.formatNumber(cost, 2)) : privacy(e)
  }
  readonly property real hourly: {
    const price = receiving && receiving.cost[current.mode]
    return Number.isFinite(price) ? price * (current.mic ? 2 : 1) : 0
  }
  function pick(button, kind) { picker.show(button, kind) }
  function rename(control, number) { names.edit(control, number) }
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
    else if (!service.busy) {
      goLive()
      setup = true
    }
  }
  function back() {
    if (browsing && sessions.removing) sessions.removing = ""
    else if (reading) history()
    else if (browsing) goLive()
    else if (setup && settings.setupDone) setup = false
    else dismiss()
  }
  Connections {
    target: workspace.service
    function onSetupRequested() { workspace.setup = true }
    function onArchiveReady() { workspace.page = "archive" }
    function onActiveChanged() {
      if (workspace.service.active) {
        workspace.setup = false
        workspace.goLive()
      }
    }
  }
  // Not in the handler below: a focused button or an open list would take the
  // Space first, and could change the microphone or engine instead of stopping.
  // Popups block shortcuts of the window, so this one belongs to the whole
  // shell, and works only while this window is the active one.
  Shortcut {
    sequence: "Ctrl+Space"
    context: Qt.ApplicationShortcut
    enabled: workspace.Window.active
    autoRepeat: false
    onActivated: {
      picker.close()
      help.close()
      workspace.toggle()
    }
  }
  Keys.onPressed: event => {
    const ctrl = event.modifiers & Qt.ControlModifier
    event.accepted = true
    if (event.key === Qt.Key_Escape) back()
    else if (event.key === Qt.Key_F1) help.open()
    else if (ctrl && event.key === Qt.Key_H && !setup) history()
    else if (ctrl && event.key === Qt.Key_W) dismiss()
    else if (ctrl && event.key === Qt.Key_M && canConfigure && !setup && page === "live") service.change({mic: !settings.mic})
    else if (ctrl && event.key === Qt.Key_I && !setup && page === "live") service.change({insights: !settings.insights})
    else if (ctrl && (event.key === Qt.Key_Plus || event.key === Qt.Key_Equal)) live.zoom(1)
    else if (ctrl && event.key === Qt.Key_Minus) live.zoom(-1)
    else if (ctrl && event.key === Qt.Key_0) service.change({textSize: 16, split: 0.5})
    else event.accepted = false
  }

  Picker { id: picker; desk: workspace }
  SpeakerDialog { id: identify; desk: workspace }
  NameDialog { id: names; desk: workspace }
  Controls.Popup {
    id: help
    Shortcut {
      sequence: "Ctrl+Space"
      enabled: help.visible
      autoRepeat: false
      onActivated: { help.close(); workspace.toggle() }
    }
    modal: true
    focus: true
    x: (workspace.width - width) / 2
    y: Math.max(workspace.popupInset, (workspace.height - height) / 2)
    width: Math.min(workspace.width - Style.space(16), Style.space(440))
    height: Math.min(workspace.height - workspace.popupInset - Style.space(16), keys.implicitHeight + padding * 2)
    padding: Style.space(14)
    background: Rectangle {
      color: Commons.Color.background
      border.color: workspace.accent
      radius: Style.cornerRadius
    }
    contentItem: Flickable {
      id: shortcuts
      clip: true
      focus: true
      contentHeight: keys.implicitHeight
      boundsBehavior: Flickable.StopAtBounds
      Ui.WheelScroll { flickable: shortcuts }
      Keys.onDownPressed: contentY = Math.max(0, Math.min(contentY + Style.space(24), contentHeight - height))
      Keys.onUpPressed: contentY = Math.max(0, contentY - Style.space(24))
      ColumnLayout {
        id: keys
        width: shortcuts.width
        spacing: Style.space(7)
        RowLayout {
          Label {
            text: workspace.tr.t("shortcuts")
            font.bold: true
            font.pixelSize: Style.font.title
            Layout.fillWidth: true
          }
          Tool { iconText: "󰅖"; hint: workspace.tr.t("close"); onClicked: help.close() }
        }
        Repeater {
          model: [["Ctrl+Space", "record"], ["Ctrl+M", "mic"], ["Ctrl+H", "history"],
            ["Ctrl+I", "insights"], ["Ctrl++ / −", "zoom"], ["Ctrl+0", "reset"],
            ["Tab / Shift+Tab", "focus"], ["← ↑ → ↓ / Enter", "resize"], ["PgUp / PgDn", "scroll"],
            ["Home / End", "jump"], ["Ctrl+A / C", "copy"], ["Ctrl+W", "close"]]
          delegate: RowLayout {
            required property var modelData
            Label {
              text: parent.modelData[0]
              color: workspace.accent
              Layout.preferredWidth: Style.space(138)
            }
            Label {
              Layout.fillWidth: true
              text: workspace.tr.t(parent.modelData[1])
              wrapMode: Text.Wrap
            }
          }
        }
      }
    }
  }

  ColumnLayout {
    anchors.fill: parent
    spacing: 0

    Rectangle {
      id: top
      visible: !workspace.setup
      Layout.fillWidth: true
      implicitHeight: Style.space(workspace.compact && !workspace.browsing && !workspace.reading ? (workspace.tiny ? 64 : 72) : 44)
      color: Style.normalFillFor(workspace.ink, workspace.accent)

      RowLayout {
        id: actions
        anchors.left: parent.left
        anchors.leftMargin: Style.space(10)
        anchors.right: parent.right
        anchors.rightMargin: Style.space(10)
        anchors.top: parent.top
        height: Style.space(workspace.tiny && !workspace.browsing && !workspace.reading ? 34 : 44)
        spacing: Style.space(6)
        Tool {
          id: record
          iconText: workspace.service.busy ? "󰓛" : "󰐊"
          label: workspace.tr.t(workspace.service.busy ? "stop" : "start")
          active: true
          foreground: workspace.service.busy ? workspace.urgent : workspace.accent
          horizontalPadding: Style.space(10)
          enabled: !workspace.service.stopping
          onClicked: workspace.toggle()
        }
        Label {
          text: workspace.tr.t("state." + workspace.service.phase)
          font.bold: true
          leftPadding: Style.space(3)
          Layout.maximumWidth: workspace.tiny ? Style.space(90) : Style.space(125)
          Layout.minimumWidth: 0
        }
        Label {
          visible: workspace.recording || workspace.willRecord
          color: workspace.recording ? workspace.urgent : workspace.ink
          font.bold: true
          text: workspace.recording ? "󰑊 " + workspace.tr.t("recording") : "· " + workspace.tr.t("willSave")
        }
        Label {
          visible: workspace.service.active || workspace.service.elapsed > 0
          text: workspace.duration(workspace.service.elapsed)
          opacity: 0.8
        }
        Label {
          visible: !((workspace.recording || workspace.willRecord) && workspace.width < Style.space(500)) && (Number.isFinite(workspace.service.cost) || workspace.hourly > 0)
          text: Number.isFinite(workspace.service.cost)
            ? workspace.tr.t("spent").arg(Commons.I18n.formatNumber(workspace.service.cost, 2))
            : workspace.tr.t("hourly").arg(Commons.I18n.formatNumber(workspace.hourly, 2))
          opacity: 0.8
        }
        Item {
          Layout.fillWidth: true
          Layout.minimumWidth: 0
          Layout.preferredWidth: 0
          id: slot
        }
        Tool {
          iconText: "󰋚"
          hint: workspace.tr.t("history")
          selected: workspace.browsing || workspace.reading
          onClicked: workspace.browsing || workspace.reading ? workspace.goLive() : workspace.history()
        }
        Tool {
          visible: !workspace.service.busy
          iconText: "󰒓"
          hint: workspace.tr.t("setup")
          onClicked: {
            workspace.goLive()
            workspace.setup = true
          }
        }
      }

      RowLayout {
        id: options
        enabled: workspace.canConfigure
        visible: !workspace.browsing && !workspace.reading
        anchors.left: parent.left
        anchors.leftMargin: workspace.compact ? Style.space(10) :
            (workspace.LayoutMirroring.enabled ? actions.width - slot.x - slot.width : slot.x) + Style.space(16)
        anchors.right: parent.right
        anchors.rightMargin: workspace.compact ? Style.space(10) : parent.width - anchors.leftMargin - slot.width + Style.space(14)
        y: workspace.compact ? Style.space(workspace.tiny ? 33 : 39) : Style.space(8)
        height: Style.space(28)
        spacing: Style.space(3)
        Item {
          Layout.fillWidth: true
          Layout.preferredWidth: Math.max(0, options.width - Style.space(550))
          Layout.minimumWidth: 0
          visible: !workspace.compact
        }
        Chooser {
          desk: workspace
          kind: "engine"
          Layout.fillWidth: true
          Layout.preferredWidth: Style.space(workspace.tiny ? 116 : 171)
          Layout.maximumWidth: workspace.compact ? options.width : Style.space(172)
          Layout.minimumWidth: 0
        }
        Chooser {
          desk: workspace
          kind: "mode"
          Layout.fillWidth: true
          Layout.preferredWidth: Style.space(112)
          Layout.maximumWidth: workspace.compact ? options.width : Style.space(112)
          Layout.minimumWidth: 0
        }
        Chooser {
          desk: workspace
          kind: "source"
          compact: workspace.tiny
          Layout.fillWidth: true
          Layout.preferredWidth: Style.space(workspace.tiny ? 64 : 118)
          Layout.maximumWidth: workspace.compact ? options.width : Style.space(120)
          Layout.minimumWidth: 0
        }
        Label {
          visible: workspace.settings.mode === "translate"
          text: Commons.I18n.rightToLeft ? "←" : "→"
          opacity: 0.7
        }
        Chooser {
          desk: workspace
          kind: "target"
          visible: workspace.settings.mode === "translate"
          compact: workspace.tiny
          Layout.fillWidth: true
          Layout.preferredWidth: Style.space(workspace.tiny ? 64 : 118)
          Layout.maximumWidth: workspace.compact ? options.width : Style.space(120)
          Layout.minimumWidth: 0
        }
        Tool {
          iconText: workspace.current.mic ? "󰍬" : "󰍭"
          hint: workspace.micChange || workspace.tr.t(workspace.current.mic ? "micOff" : "micOn")
          foreground: workspace.current.mic ? workspace.accent : workspace.ink
          active: workspace.current.mic
          onClicked: workspace.service.change({mic: !workspace.settings.mic})
        }
      }
      Rule { width: parent.width; anchors.bottom: parent.bottom }
    }

    // Storage loss stays visible through retries and transient notices.
    RowLayout {
      visible: !!workspace.warningBook
      Layout.fillWidth: true
      Layout.leftMargin: Style.space(12)
      Layout.rightMargin: Style.space(8)
      Layout.topMargin: Style.space(3)
      Layout.bottomMargin: Style.space(3)
      Label {
        Layout.fillWidth: true
        text: workspace.storageText
        color: workspace.urgent
        wrapMode: Text.Wrap
      }
      Tool {
        iconText: "󰅖"
        hint: workspace.tr.t("dismiss")
        onClicked: workspace.warningBook.dismissed = true
      }
    }
    RowLayout {
      Layout.fillWidth: true
      Layout.margins: Style.space(8)
      visible: !!workspace.service.problem
      Label {
        Layout.fillWidth: true
        text: workspace.errorText
        wrapMode: Text.Wrap
        color: workspace.service.problem ? workspace.urgent : workspace.accent
      }
      Tool {
        visible: !!workspace.service.problem && workspace.service.problem !== "tooLarge" &&
                 !workspace.service.busy && !workspace.reading && (!workspace.setup || ["save", "load"].includes(workspace.service.problem))
        label: workspace.tr.t(["save", "load"].includes(workspace.service.problem) ? "retry" : "setup")
        onClicked: workspace.showErrorAction()
      }
      Tool {
        iconText: "󰅖"
        hint: workspace.tr.t("dismiss")
        onClicked: {
          workspace.service.notice = ""
          workspace.service.problem = ""
        }
      }
    }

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
        text: workspace.tiny && speakerAction.visible ? "" : workspace.archiveInfo ? workspace.date(workspace.archiveInfo.t) : ""
        horizontalAlignment: Text.AlignHCenter
      }
      Tool {
        id: speakerAction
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
        label: workspace.tiny ? "" : workspace.tr.t("back")
        iconText: workspace.tiny ? "󰨖" : ""
        hint: workspace.tr.t("back")
        onClicked: workspace.goLive()
      }
    }

    Reading {
      id: live
      desk: workspace
      visible: !workspace.setup && workspace.page === "live"
      archive: false
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.minimumHeight: 0
    }
    Reading {
      id: past
      desk: workspace
      visible: !workspace.setup && workspace.reading
      archive: true
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.minimumHeight: 0
    }

    Insights {
      service: workspace.service
      book: workspace.reading ? workspace.service.archive : workspace.service.live
      visible: !workspace.setup && (workspace.reading ? book.notes.count > 0 :
          workspace.page === "live" && workspace.settings.insights)
      Layout.fillWidth: true
      Layout.preferredHeight: Math.min(Style.space(90), Math.max(Style.space(44), workspace.height * 0.135))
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
      spacing: Style.space(4)
      Label {
        text: !workspace.savedRecording && workspace.receiving && workspace.receiving.leaves ? "󰅟" : "󰌾"
        opacity: 0.78
        font.pixelSize: Style.font.icon
      }
      Label {
        text: workspace.savedRecording ? workspace.tr.t(!workspace.service.archive.saved || workspace.service.problem === "no-audio" ?
            "private" : "savedRecording") : workspace.privacy(workspace.receiving)
        Layout.fillWidth: !workspace.message
        Layout.preferredWidth: workspace.message ? implicitWidth : 0
        Layout.minimumWidth: 0
        font.pixelSize: Style.font.bodySmall
        opacity: 0.85
      }
      RowLayout {
        visible: !workspace.message
        spacing: footer.spacing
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
        Tool {
          visible: !workspace.browsing && !workspace.tiny
          hint: workspace.tr.t("smaller")
          label: "A−"
          onClicked: live.zoom(-1)
        }
        Tool {
          visible: !workspace.browsing && !workspace.tiny
          hint: workspace.tr.t("larger")
          label: "A+"
          onClicked: live.zoom(1)
        }
        Rule { visible: !workspace.tiny; Layout.preferredHeight: Style.space(16); Layout.margins: Style.space(4) }
        Tool {
          iconText: "󰌷"
          label: workspace.compact ? "" : workspace.tr.t("connect")
          hint: workspace.tr.t("connect")
          onClicked: workspace.service.connectAgent()
        }
        Tool {
          label: workspace.tiny ? "" : workspace.tr.t("insights")
          iconText: workspace.tiny ? "󰌵" : ""
          selected: workspace.settings.insights
          hint: workspace.tr.t(workspace.settings.insights ? "disableInsights" : "enableInsights")
          visible: workspace.page === "live"
          onClicked: workspace.service.change({insights: !workspace.settings.insights})
        }
        Ui.ToggleSwitch {
          visible: workspace.page === "live" && !workspace.tiny
          checked: workspace.settings.insights
          trackHeight: Style.space(15)
          onToggled: workspace.service.change({insights: !workspace.settings.insights})
        }
        Tool {
          hint: workspace.tr.t("shortcuts")
          iconText: "󰌌"
          label: workspace.tiny ? "" : "F1"
          onClicked: help.open()
        }
      }
      Label {
        visible: !!workspace.message
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        text: workspace.message
        horizontalAlignment: Text.AlignHCenter
        font.pixelSize: Style.font.bodySmall
        wrapMode: Text.Wrap
        maximumLineCount: 2
        color: workspace.accent
      }
      Tool {
        visible: !!workspace.service.notice && !workspace.micChange
        iconText: "󰅖"
        hint: workspace.tr.t("dismiss")
        onClicked: workspace.service.notice = ""
      }
    }
  }
}

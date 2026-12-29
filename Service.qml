import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons
import "ui"
import "ui/Data.js" as Data

Item {
  id: service

  readonly property string executable: decodeURIComponent(String(Qt.resolvedUrl("bin/parley")).replace(/^file:\/\//, ""))
  readonly property alias strings: strings
  readonly property Transcript live: Transcript {}
  readonly property Transcript archive: Transcript {}
  property var settings: Data.settings({})
  property var engines: []
  readonly property var engine: engines.find(item => item.id === settings.engine) || null
  // A request can wait behind a slow stream handover. Keep it separate
  // from the device and provider that are actually handling audio.
  property bool confirmed: false
  property bool savingAudio: false
  property var pending: ({})  // for each setting, choices the engine has not answered
  property int requests: 0
  readonly property var current: confirmed && active ? live.config : settings
  readonly property var receiving: engines.find(item => item.id === current.engine) || null
  readonly property bool changingMic: active && current.mic !== settings.mic
  readonly property bool changingEngine: active && current.engine !== settings.engine
  property bool loaded: false
  property bool loading: false
  property bool ready: false
  property bool starting: false
  property bool active: false
  property bool stopping: false
  property bool ended: false
  property string phase: "idle"
  property string problem: ""
  property string notice: ""
  property string sessionId: ""
  property double began: 0
  property int elapsed: 0
  property var cost: null
  property var dirty: ({})
  // `settings` is what the window shows, which during a call is what the engine
  // uses. `saved` is what the person chose. An agent or a script can change the
  // first for one call, and only the person's own choices reach the second.
  property var saved: Data.defaults
  property var before: ({})  // saved values a pending choice would replace
  property bool writing: false
  property bool savingKey: false
  readonly property bool busy: starting || active
  readonly property bool needsKey: !!engine && !!engine.provider && engine.key !== "set"
  readonly property bool needsSetup: !settings.setupDone || !engine || needsKey || engine.available === "not-set-up"
  signal setupRequested()

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }
  Component { id: command; Command {} }

  function run(args, callback, input = "", json = true, limit = 1048576) {
    const argv = args.slice()
    if (json) argv.push("--json")
    command.createObject(service, {
      argv: [executable].concat(argv),
      done: callback, input, sendInput: !!input || args.includes("--name"), json, limit,
      searching: args[0] === "sessions" && args[1] === "search"
    })
  }

  function load() {
    if (loading) return
    loading = true
    problem = ""
    run(["settings", "get"], (ok, values) => {
      ready = ok && !!values && typeof values === "object" && !Array.isArray(values)
      if (ready) saved = settings = Data.settings(Object.assign({}, values, dirty))
      refreshEngines(() => {
        loading = false
        loaded = true
        if (!ready || !engines.length) problem = "load"
        if (starting) {
          if (!ready || needsSetup) {
            starting = false
            setupRequested()
          } else if (Object.keys(dirty).length) flush()
          else launch()
        } else if (ready && Object.keys(dirty).length) flush()
      })
    })
  }

  function refreshEngines(callback) {
    run(["engines"], (ok, values) => {
      engines = Data.engines(values)
      if (!ok || !engines.length) problem = "load"
      if (callback) callback()
    })
  }

  function report(message) {
    notice = message
    dismiss.interval = message === "copied" ? 1600 : 4200
    dismiss.restart()
  }

  Timer { id: dismiss; interval: 4200; onTriggered: service.notice = "" }

  function copy(text) {
    if (!text) return
    Quickshell.clipboardText = text
    report("copied")
  }

  function connectAgent() {
    run(settings.insights ? ["prompt", "--proactive"] : ["prompt"], (ok, text) => {
      if (ok && text) {
        Quickshell.clipboardText = text
        report("promptCopied")
      } else problem = "prompt"
    }, "", false)
  }

  function choose(id) {
    const next = engines.find(item => item.id === id)
    if (!next) return
    if (!busy && id !== settings.engine && ["bad-key", "no-key", "no-credit", "not-set-up", "unsupported-language"].includes(problem)) problem = ""
    // Only touch the languages and mode this engine cannot use.
    const values = {engine: id}
    const allowed = {mode: next.modes, source: next.sources, target: next.targets}
    for (const name of Object.keys(allowed)) {
      const list = allowed[name]
      if (!list.length || (list.includes(settings[name]) && list.includes(saved[name]))) continue
      values[name] = [saved[name], settings[name]].find(value => list.includes(value)) || list[0]
    }
    change(values)
  }

  function change(values) {
    const next = Data.settings(Object.assign({}, settings, values))
    const wanted = Object.assign({}, saved)
    const patch = {}
    for (let name of Object.keys(next)) {
      const changed = next[name] !== settings[name]
      if (!changed && !(name in values && next[name] !== saved[name])) continue
      dirty[name] = wanted[name] = next[name]
      if (changed && ["engine", "mode", "source", "target", "mic", "insights"].includes(name)) patch[name] = next[name]
    }
    if (active && !stopping && Object.keys(patch).length) {
      for (const key of Object.keys(patch)) {
        if (key === "insights") continue
        pending[key] = (pending[key] || []).concat({value: patch[key], request: requests + 1})
        if (!(key in before)) before[key] = saved[key]
      }
      engineProcess.write(JSON.stringify(Object.assign({cmd: "configure", request: ++requests}, patch)) + "\n")
    }
    saved = wanted
    settings = next
    saveTimer.restart()
  }

  // Confirming Setup always writes the engine on screen, which also repairs
  // a settings file that can no longer say which one was chosen.
  function confirmSetup() {
    dirty.engine = settings.engine
    dirty.setupDone = true
    saved = Object.assign({}, saved, {engine: settings.engine, setupDone: true})
    settings = Object.assign({}, settings, {setupDone: true})
    saveTimer.restart()
  }

  Timer { id: saveTimer; interval: 180; onTriggered: service.flush() }

  // Serialize saves, including the final divider position, before an engine
  // reads its initial configuration. Never overwrite a newer local change.
  function flush() {
    if (writing || !ready || loading) return
    saveTimer.stop()
    const names = Object.keys(dirty)
    if (!names.length) {
      if (starting) load()
      return
    }
    const patch = dirty
    dirty = {}
    writing = true
    run(["settings", "set"].concat(names.map(k => k + "=" + patch[k])), ok => {
      writing = false
      if (!ok) {
        dirty = Object.assign({}, patch, dirty)
        starting = false
        problem = "save"
        run(["settings", "get"], (ok, values) => {
          if (active || !ok || !values || values.setupDone !== false || !saved.setupDone) return
          saved = Object.assign({}, saved, {setupDone: false})
          settings = Object.assign({}, settings, {setupDone: false})
          setupRequested()
        })
        return
      }
      if (problem === "save") problem = ""
      flush()
    })
  }

  function saveKey(secret, callback) {
    if (!engine || !engine.provider || savingKey || !secret || /[\r\n]/.test(secret)) return
    savingKey = true
    run(["key", "set", engine.provider], (ok, result) => {
      if (!ok || !result || result.key !== "set") {
        savingKey = false
        problem = "keyring"
        return
      }
      problem = ""
      refreshEngines(() => {
        savingKey = false
        if (!needsKey) callback()
      })
    }, secret)
  }

  function begin() {
    if (active || starting) return
    starting = true
    if (!loaded || loading) return
    // The CLI or another window may have changed settings since we closed.
    // Flush our own edits first, then read the complete settings just once.
    if (!ready) load()
    else flush()
  }

  function launch() {
    if (!starting || active || engineProcess.running) return
    confirmed = false
    savingAudio = false
    pending = ({})
    before = ({})
    requests = 0
    active = true
    starting = false
    ended = false
    stopping = false
    phase = "starting"
    problem = ""
    notice = ""
    startedTimeout.start()
    engineProcess.running = true
  }

  function stop() {
    starting = false
    if (!active || stopping) return
    stopping = true
    phase = "stopping"
    if (engineProcess.processId) sendStop()
    stopTimeout.restart()
  }

  function sendStop() {
    engineProcess.write('{"cmd":"stop"}\n')
  }

  function finished(failed) {
    startedTimeout.stop()
    stopTimeout.stop()
    killTimeout.stop()
    active = false
    savingAudio = false
    settings = saved
    stopping = false
    if (failed && !problem) problem = "crashed"
    phase = failed || (problem && ended) ? "error" : "idle"
  }

  Timer {
    id: startedTimeout
    interval: 4000
    onTriggered: if (!engineProcess.processId) service.finished(true)
  }
  Timer {
    id: stopTimeout
    interval: 12000
    onTriggered: {
      if (engineProcess.running) engineProcess.signal(15)
      killTimeout.start()
    }
  }
  Timer { id: killTimeout; interval: 4000; onTriggered: if (engineProcess.running) engineProcess.signal(9) }
  Timer {
    running: service.active && service.began > 0
    repeat: true
    interval: 1000
    // Count here and let the engine correct it, so a changed system clock cannot.
    onTriggered: ++service.elapsed
  }

  Process {
    id: engineProcess
    command: [service.executable, "engine"]
    stdinEnabled: true
    onStarted: {
      startedTimeout.stop()
      if (service.stopping) service.sendStop()
    }
    stdout: SplitParser { onRead: line => service.receive(line) }
    onExited: (code, status) => service.finished(code !== 0 || status !== 0 || !service.ended)
  }

  function configuration(e) {
    if (!Data.validId(e.id) || !Data.code(e.engine) || !["transcribe", "translate"].includes(e.mode) ||
        !Data.code(e.source) || !Data.code(e.target) || typeof e.mic !== "boolean") return
    if (e.type === "session.started") {
      live.reset()
      // A terminal edit may have landed during startup. Reflect the new
      // default in Setup without writing it back over newer preferences.
      if (typeof e.saveAudio === "boolean" && e.saveAudio !== settings.saveAudio) {
        settings = Object.assign({}, settings, {saveAudio: e.saveAudio})
        saved = Object.assign({}, saved, {saveAudio: e.saveAudio})
      }
      sessionId = e.id
      began = e.t
      elapsed = 0
      cost = null
    } else if (e.id !== sessionId || !confirmed) return
    live.accept(e)
    confirmed = true
    // A mic-only acknowledgement may arrive while the provider change is
    // still pending (or vice versa). Each reply names the request it answers.
    const current = {}
    const wanted = Object.assign({}, saved)
    for (const k of ["engine", "mode", "source", "target", "mic"]) {
      const asked = pending[k] || []
      const last = asked[asked.length - 1]
      if (last && last.value !== e[k]) {
        const answered = asked.filter(ask => ask.request <= e.request)
        const latest = answered[answered.length - 1]
        // What the engine accepted is what a later refusal goes back to.
        if (latest && latest.value === e[k]) before[k] = e[k]
        if (answered.length < asked.length) {
          pending[k] = asked.slice(answered.length)
          continue
        }
        if (wanted[k] !== before[k]) dirty[k] = wanted[k] = before[k]
      }
      delete pending[k]
      delete before[k]
      current[k] = e[k]
    }
    saved = wanted
    settings = Data.settings(Object.assign({}, settings, current))
    if (Object.keys(dirty).length) saveTimer.restart()
  }

  function receive(line) {
    if (!line || line.length > 65536) return
    let e
    try { e = JSON.parse(line) } catch (err) { return }
    if (!Data.validEvent(e)) return
    switch (e.type) {
    case "session.started":
    case "config":
      configuration(e)
      break
    case "recording":
      // An audio event describes a file, even if writing it later failed.
      if (confirmed && !ended && typeof e.on === "boolean") savingAudio = e.on
      break
    case "partial":
    case "segment":
      live.accept(e)
      break
    case "insight":
      if (settings.insights) live.accept(e)
      break
    case "state":
      if (!stopping && ["starting", "listening", "paused", "reconnecting", "stopping"].includes(e.state)) {
        phase = e.state
        if (["listening", "paused"].includes(phase) && ["network", "rate-limited", "engine-refused", "no-audio-device"].includes(problem)) problem = ""
        if (phase === "reconnecting" && e.code) problem = Data.errorCode(e.code)
      }
      break
    case "error":
      if (e.code === "audio-not-saved" || e.code === "transcript-not-saved") {
        live.accept(e)
        break
      }
      if (["overloaded", "missed"].includes(e.code) && !e.fatal) report(e.code)
      else problem = Data.errorCode(e.code)
      if (e.fatal) phase = "error"
      break
    case "session.ended":
      ended = true
      savingAudio = false
      live.accept(e)
      if (e.complete === false) report("incomplete")
      if (e.reason === "error" && !problem) problem = "internal"
      began = 0
      // Final usage supersedes any earlier estimate.
      // fallthrough
    case "usage":
      if (Number.isFinite(e.duration) && e.duration >= 0) elapsed = Math.floor(e.duration)
      if (e.cost === null || (Number.isFinite(e.cost) && e.cost >= 0 && e.cost < 1000000)) cost = e.cost
      break
    }
  }

  property var sessions: []
  property int queryId: 0
  property bool fetching: false
  property string archivedId: ""
  property string largeSession: ""
  property var events: []
  property int cursor: 0
  signal archiveReady()

  function cancelQuery() {
    ++queryId
    batches.stop()
    events = []
    fetching = false
  }

  function search(query) {
    cancelQuery()
    const token = queryId
    fetching = true
    run(query ? ["sessions", "search", "-"] : ["sessions", "list"], (ok, rows) => {
      if (token !== queryId) return
      fetching = false
      if (!ok || !Array.isArray(rows)) {
        problem = "history"
        return
      }
      sessions = rows.slice(0, 10000).filter(row => row && Data.validId(row.id) &&
          Number.isFinite(row.t) && row.t > 0 && row.t < 32503680000 && typeof row.preview === "string")
    }, query, true, 8388608)
  }

  function historyError(id, tooLarge) {
    largeSession = tooLarge ? id : ""
    problem = tooLarge ? "tooLarge" : "history"
  }

  function sessionRows(id, callback) {
    const limit = 32 * 1024 * 1024
    run(["sessions", "show", id, "--max-bytes", String(limit)], callback, "", true, limit)
  }

  function readSession(id) {
    if (!Data.validId(id)) return
    cancelQuery()
    const token = queryId
    fetching = true
    sessionRows(id, (ok, rows, status, tooLarge) => {
      if (token !== queryId) return
      if (!ok || !Array.isArray(rows)) {
        fetching = false
        historyError(id, tooLarge)
        return
      }
      if (problem === "tooLarge" || problem === "history") problem = ""
      archivedId = id
      archive.reset()
      events = rows
      cursor = 0
      batches.start()
    })
  }

  Timer {
    id: batches
    repeat: true
    interval: 1
    onTriggered: {
      const end = Math.min(service.events.length, service.cursor + 400)
      for (let i = service.cursor; i < end; ++i) {
        const e = service.events[i]
        if (Data.validEvent(e)) service.archive.accept(e)
      }
      service.cursor = end
      if (end === service.events.length) {
        // Only a crash or a full disk leaves a finished call without its ending.
        const last = service.events[end - 1]
        if ((!last || last.type !== "session.ended") &&
            !(service.active && service.archivedId === service.sessionId) &&
            !service.sessions.some(row => row.id === service.archivedId && row.live === true)) service.archive.incomplete = true
        service.cancelQuery()
        if (service.archive.incomplete) service.report("incomplete")
        if (service.archive.audio) service.speakers.load(service.archivedId)
        service.archiveReady()
      }
    }
  }

  // A capped pane can still copy every saved word. Only re-read the
  // archive on explicit request, and discard the extra text after copying.
  property bool copying: false
  function copySession(side, withSpeakers) {
    const id = archivedId
    if (!Data.validId(id) || copying) return
    copying = true
    sessionRows(id, (ok, rows, status, tooLarge) => {
      copying = false
      if (archivedId !== id) return
      if (!ok || !Array.isArray(rows)) {
        historyError(id, tooLarge)
        return
      }
      const lines = rows.filter(e => Data.validEvent(e) && e.type === "segment" &&
          e.side === side && Data.segment(e)).sort(Data.compare)
      copy(lines.map(e => withSpeakers && archive.labels ?
          archive.line(e.track, e.seg, e.text, strings) : e.text).join("\n\n"))
    })
  }

  function removeSession(id, query) {
    if (!Data.validId(id) || (active && sessionId === id)) return
    if (speakers.running && speakers.session === id) speakers.cancel()
    run(["sessions", "delete", id], ok => {
      if (!ok) {
        problem = "history"
        return
      }
      if (id === archivedId) {
        archivedId = ""
        archive.reset()
      }
      if (!active && id === sessionId) {
        sessionId = ""
        elapsed = 0
        cost = null
        live.reset()
      }
      search(query)
    }, "", false)
  }

  readonly property ModelSetup localModels: ModelSetup { service: service; kind: "local" }
  readonly property ModelSetup speakerModels: ModelSetup { service: service; kind: "speakers" }
  readonly property Speakers speakers: Speakers { service: service }
}

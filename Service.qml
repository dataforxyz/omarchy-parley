import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons
import "ui"
import "ui/Data.js" as Data

Item {
  id: service
  property var shell: null
  readonly property BarSettings barSettings: BarSettings { shell: service.shell }
  readonly property AudioCheck audioCheck: AudioCheck { service: service }

  readonly property string executable: decodeURIComponent(String(Qt.resolvedUrl("bin/parley")).replace(/^file:\/\//, ""))
  readonly property alias strings: strings
  readonly property Transcript live: Transcript {}
  readonly property Transcript archive: Transcript {}
  property var settings: Data.settings({})
  property var engines: []
  function engineFor(id) { return engines.find(item => item.id === id) || null }
  readonly property var engine: engineFor(settings.engine)
  // A request can wait behind a slow stream handover. Keep it separate
  // from the device and provider that are actually handling audio.
  property bool confirmed: false
  property bool savingAudio: false
  property var pending: []  // configuration requests awaiting a reply
  property int requests: 0
  readonly property var current: confirmed && active ? live.config : settings
  readonly property var receiving: engineFor(current.engine)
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
  onProblemChanged: if (!problem && !busy && phase === "error") phase = "idle"
  property string notice: ""
  property string sessionId: ""
  property int elapsed: 0
  property var cost: null
  property var dirty: ({})
  // `settings` is what the window shows, which during a call is what the engine
  // uses. `saved` is what the person chose. An agent or a script can change the
  // first for one call, and only the person's own choices reach the second.
  property var saved: Data.defaults
  property bool writing: false
  property bool savingKey: false
  readonly property bool busy: starting || active
  readonly property bool needsKey: !!engine && !!engine.provider && engine.key !== "set"
  readonly property bool needsSetup: !settings.setupDone || !engine || needsKey || engine.available === "not-set-up"
  readonly property bool setupProblem: ["bad-key", "no-key", "no-credit", "not-set-up", "unsupported-language"].includes(problem)
  readonly property bool translationProblem: problem === "translation-refused" || problem === "translation-access"
  signal setupRequested()

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }
  Component { id: command; Command {} }

  function run(args, callback, input = "", json = true, limit = 1048576) {
    command.createObject(service, {
      command: [executable].concat(args, json ? ["--json"] : []),
      done: callback, input, stdinEnabled: !!input || args.includes("--name"), json, limit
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
        if (starting && (!ready || needsSetup)) {
          starting = false
          setupRequested()
        } else if (ready && Object.keys(dirty).length) flush()
        else if (starting) launch()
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

  function copy(text, message = "copied") {
    if (!text) return
    Quickshell.clipboardText = text
    report(message)
  }

  function connectAgent() {
    const args = ["prompt", "--language", strings.language]
    if (settings.insights) args.push("--proactive")
    run(args, (ok, text) => {
      if (ok && text) copy(text, "promptCopied")
      else problem = "prompt"
    }, "", false)
  }

  function choose(id) {
    const next = engineFor(id)
    if (!next) return
    if (!busy && id !== settings.engine && setupProblem) problem = ""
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

  function remember(values) {
    if (!Object.keys(values).length) return
    Object.assign(dirty, values)
    saved = Object.assign({}, saved, values)
    saveTimer.restart()
  }

  function change(values) {
    const next = Data.settings(Object.assign({}, settings, values))
    if (!busy && translationProblem && (next.engine !== settings.engine || next.mode !== settings.mode)) problem = ""
    const edits = {}, patch = {}
    for (const k of Object.keys(next)) {
      if (next[k] === settings[k] && (!(k in values) || next[k] === saved[k] || pending.some(p => k in p))) continue
      if (active && !stopping && ["engine", "mode", "source", "target", "mic", "insights"].includes(k)) {
        patch[k] = next[k]
        // Muting and Insights take effect immediately. Other choices can be refused.
        if (k !== "insights" && !(k === "mic" && !next.mic)) continue
      }
      edits[k] = next[k]
    }
    if (Object.keys(patch).length) {
      const command = Object.assign({cmd: "configure", request: ++requests}, patch)
      pending.push(command)
      engineProcess.write(JSON.stringify(command) + "\n")
    }
    remember(edits)
    settings = next
  }

  // Writing the selected engine also repairs unreadable settings.
  function confirmSetup() {
    remember({engine: settings.engine, setupDone: true})
    settings = Object.assign({}, settings, {setupDone: true})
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
    if (busy) return
    if (audioCheck.running) return report("audio.stopFirst")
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
    pending = []
    settings = saved
    stopping = false
    if (failed && confirmed && !ended) live.incomplete = true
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
    running: service.active && service.confirmed && !service.ended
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
      elapsed = 0
      cost = null
    } else if (e.id !== sessionId || !confirmed) return
    live.accept(e)
    confirmed = true
    // Coalesced replies confirm only the last choice for each field. Never
    // persist a refused provider, a temporary CLI edit, or an obsolete unmute.
    const answered = {}, accepted = {}, current = {}
    while (pending.length && pending[0].request <= e.request) Object.assign(answered, pending.shift())
    const engineAccepted = !answered.engine || answered.engine === e.engine
    for (const k of ["engine", "mode", "source", "target", "mic"]) {
      if (engineAccepted && answered[k] === e[k] && saved[k] !== e[k] && (k !== "mic" || settings.mic === e.mic))
        accepted[k] = e[k]
      if (!pending.some(p => k in p)) current[k] = e[k]
    }
    remember(accepted)
    settings = Data.settings(Object.assign({}, settings, current))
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
        if (["listening", "paused"].includes(phase) &&
            (translationProblem || ["network", "rate-limited", "engine-refused", "no-audio-device"].includes(problem))) problem = ""
        if (phase === "reconnecting" && e.code) problem = Data.errorCode(e.code)
      }
      break
    case "error":
      live.accept(e)
      if (e.code === "audio-not-saved" || e.code === "transcript-not-saved") break
      if (["overloaded", "missed"].includes(e.code) && !e.fatal) report(e.code)
      else problem = Data.errorCode(e.code)
      if (e.fatal) phase = "error"
      break
    case "session.ended":
      ended = true
      savingAudio = false
      if (notice === "missed" || notice === "overloaded") notice = ""
      live.accept(e)
      if (e.reason === "error" && !problem) problem = "internal"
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

  function historyError(id, tooLarge) {
    largeSession = tooLarge ? id : ""
    problem = tooLarge ? "tooLarge" : "history"
  }

  function sessionRows(id, callback) {
    const limit = 32 * 1024 * 1024
    run(["sessions", "show", id, "--max-bytes", String(limit)], callback, "", true, limit)
  }

  // Opening a result supersedes the search, and a new search supersedes an open.
  function loadHistory({query = "", id = ""}) {
    if (id && !Data.validId(id)) return
    cancelQuery()
    const token = queryId
    fetching = true
    const receive = (ok, rows, status, tooLarge) => {
      if (token !== queryId) return
      if (!ok || !Array.isArray(rows)) {
        fetching = false
        return historyError(id, id && tooLarge)
      }
      if (!id) {
        fetching = false
        sessions = rows.slice(0, 10000).filter(row => row && Data.validId(row.id) &&
            Number.isFinite(row.t) && row.t > 0 && row.t < 32503680000 && typeof row.preview === "string")
        return
      }
      if (problem === "tooLarge" || problem === "history") problem = ""
      archivedId = id
      archive.reset()
      events = rows
      cursor = 0
      batches.start()
    }
    if (id) sessionRows(id, receive)
    else run(query ? ["sessions", "search", "-"] : ["sessions", "list"], receive, query, true, 8388608)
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
    if (fetching || !Data.validId(id) || (active && sessionId === id)) return
    fetching = true
    if (speakers.running && speakers.session === id) speakers.cancel()
    run(["sessions", "delete", id], ok => {
      if (!ok) {
        fetching = false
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
      loadHistory({query})
    }, "", false)
  }

  readonly property ModelSetup localModels: ModelSetup { service: service; kind: "local" }
  readonly property ModelSetup speakerModels: ModelSetup { service: service; kind: "speakers" }
  readonly property Speakers speakers: Speakers { service: service }
}

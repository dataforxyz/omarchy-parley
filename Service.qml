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
    // The search term can start with '-' and must stay after the option separator.
    if (json) argv.splice(argv.includes("--") ? argv.indexOf("--") : argv.length, 0, "--json")
    command.createObject(service, {
      argv: [executable].concat(argv),
      done: callback, input, json, limit, searching: args[0] === "sessions" && args[1] === "search"
    })
  }

  function load() {
    if (loading) return
    loading = true
    problem = ""
    run(["settings", "get"], (ok, values) => {
      ready = ok && !!values && typeof values === "object" && !Array.isArray(values)
      if (ready) settings = Data.settings(values)
      refreshEngines(() => {
        loading = false
        loaded = true
        if (!ready || !engines.length) problem = "load"
        if (starting) begin()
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
    change({engine: id,
            mode: next.modes.includes(settings.mode) ? settings.mode : next.modes[0],
            source: next.sources.includes(settings.source) ? settings.source : next.sources[0],
            target: next.targets.includes(settings.target) ? settings.target : (next.targets[0] || settings.target)})
  }

  function change(values, configure = true) {
    const next = Data.settings(Object.assign({}, settings, values))
    const patch = {}
    for (let name of Object.keys(next)) {
      if (next[name] === settings[name]) continue
      dirty[name] = next[name]
      if (["engine", "mode", "source", "target", "mic", "insights"].includes(name)) patch[name] = next[name]
    }
    settings = next
    if (configure && active && !stopping && Object.keys(patch).length) {
      engineProcess.write(JSON.stringify(Object.assign({cmd: "configure"}, patch)) + "\n")
    }
    saveTimer.restart()
  }

  Timer { id: saveTimer; interval: 180; onTriggered: service.flush() }

  // Serialize saves, including the final divider position, before an engine
  // reads its initial configuration. Never overwrite a newer local change.
  function flush() {
    if (writing || !ready) return
    saveTimer.stop()
    const names = Object.keys(dirty)
    if (!names.length) {
      if (starting) launch()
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
    if (active) return
    starting = true
    if (!loaded) return
    if (!ready || needsSetup) {
      starting = false
      setupRequested()
      return
    }
    flush()
  }

  function launch() {
    if (!starting || active || engineProcess.running) return
    starting = false
    active = true
    ended = false
    stopping = false
    phase = "starting"
    problem = ""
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
    onTriggered: service.elapsed = Math.max(0, Math.floor(Date.now() / 1000 - service.began))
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

  function receive(line) {
    if (!line || line.length > 65536) return
    let e
    try { e = JSON.parse(line) } catch (err) { return }
    if (!Data.validEvent(e)) return
    switch (e.type) {
    case "session.started":
      if (!Data.validId(e.id)) return
      live.reset()
      sessionId = e.id
      began = e.t
      elapsed = Math.max(0, Math.floor(Date.now() / 1000 - began))
      cost = null
      live.accept(e)
      break
    case "config":
      // A refused change returns the configuration still in use. Restore
      // the controls and the saved defaults without echoing a new command.
      if (e.id !== sessionId || !engines.some(info => info.id === e.engine) ||
          !["transcribe", "translate"].includes(e.mode) || !Data.code(e.source) ||
          !Data.code(e.target) || typeof e.mic !== "boolean") return
      live.accept(e)
      if (["engine", "mode", "source", "target", "mic"].some(k => e[k] !== settings[k]))
        change({engine: e.engine, mode: e.mode, source: e.source, target: e.target, mic: e.mic}, false)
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
        if (phase === "listening" && ["network", "rate-limited", "engine-refused"].includes(problem)) problem = ""
        if (phase === "reconnecting" && e.code) problem = Data.errorCode(e.code)
      }
      break
    case "error":
      if (e.code === "overloaded" && !e.fatal) report("overloaded")
      else problem = Data.errorCode(e.code)
      if (e.fatal) phase = "error"
      break
    case "session.ended":
      ended = true
      if (e.reason === "error" && !problem) problem = "internal"
      if (began) elapsed = Math.max(0, Math.floor(e.t - began))
      began = 0
      // Final usage supersedes any earlier estimate.
      // fallthrough
    case "usage":
      if (e.cost === null || (Number.isFinite(e.cost) && e.cost >= 0 && e.cost < 1000000)) cost = e.cost
      break
    }
  }

  property var sessions: []
  property int queryId: 0
  property bool fetching: false
  property string archivedId: ""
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
    run(query ? ["sessions", "search", "--", query] : ["sessions", "list"], (ok, rows) => {
      if (token !== queryId) return
      fetching = false
      if (!ok || !Array.isArray(rows)) {
        problem = "history"
        return
      }
      sessions = rows.slice(0, 10000).filter(row => row && Data.validId(row.id) &&
          Number.isFinite(row.t) && row.t > 0 && row.t < 32503680000 && typeof row.preview === "string")
    }, "", true, 8388608)
  }

  function readSession(id) {
    if (!Data.validId(id)) return
    cancelQuery()
    const token = queryId
    fetching = true
    run(["sessions", "show", id], (ok, rows) => {
      if (token !== queryId) return
      if (!ok || !Array.isArray(rows) || rows.length > 100000) {
        fetching = false
        problem = "history"
        return
      }
      archivedId = id
      archive.reset()
      events = rows
      cursor = 0
      batches.start()
    }, "", true, 33554432)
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
        service.cancelQuery()
        service.archiveReady()
      }
    }
  }

  function removeSession(id, query) {
    if (!Data.validId(id) || (active && sessionId === id)) return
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

  property double bytes: 0
  property double downloaded: 0
  property bool installing: false
  property bool cancelled: false
  property bool completed: false

  function checkLocal() {
    run(["setup", "local", "--status"], (ok, value) => {
      if (ok && value && Number.isFinite(value.bytes) && value.bytes > 0) bytes = value.bytes
      else problem = "local"
    })
  }

  function install(remove) {
    if (installing || active || (!remove && !bytes)) return
    installing = true
    cancelled = false
    completed = false
    downloaded = 0
    problem = ""
    localProcess.command = [executable, "setup", "local"].concat(remove ? ["--remove"] : [], ["--yes", "--json"])
    localProcess.running = true
  }
  function cancelInstall() {
    cancelled = true
    localProcess.signal(15)
  }
  Process {
    id: localProcess
    stdout: SplitParser {
      onRead: line => {
        if (line.length > 16384) return
        let e
        try { e = JSON.parse(line) } catch (err) { return }
        if (e && e.type === "progress" && Number.isFinite(e.downloaded) && e.downloaded >= 0)
          service.downloaded = e.downloaded
        if (e && e.type === "done") service.completed = true
      }
    }
    onExited: (code, status) => {
      service.installing = false
      if (!service.cancelled && (code || status || !service.completed)) service.problem = "local"
      service.refreshEngines()
    }
  }
}

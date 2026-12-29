import QtQuick
import Quickshell.Io

// Local jobs report progress and one terminal result as JSON lines.
Item {
  id: job
  required property var service
  readonly property bool running: process.running
  property bool cancelled: false
  property var completed: null
  property string error: ""
  signal progress(var event)
  signal finished(bool success)

  function start(args) {
    if (running) return
    cancelled = false
    completed = null
    error = ""
    process.command = [service.executable].concat(args, ["--json"])
    process.running = true
  }
  function cancel() {
    if (!running || cancelled) return
    cancelled = true
    if (process.processId) process.signal(15)
  }
  Process {
    id: process
    onStarted: if (job.cancelled) process.signal(15)
    stdout: SplitParser {
      onRead: line => {
        if (line.length > 16384) return
        let e
        try { e = JSON.parse(line) } catch (err) { return }
        if (!e) return
        if (e.type === "progress") job.progress(e)
        if (e.type === "done") job.completed = e
        if (e.type === "error") job.error = typeof e.code === "string" ? e.code : "internal"
      }
    }
    onExited: (code, status) => job.finished(!job.cancelled && !code && !status && job.completed && !job.error)
  }
}

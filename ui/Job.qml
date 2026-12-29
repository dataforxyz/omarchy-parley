import QtQuick
import Quickshell.Io

// Both local model installation and speaker identification report progress
// as JSON lines. A cancelled run leaves the previous result intact.
Item {
  id: job
  required property var service
  readonly property bool running: process.running
  property bool cancelled: false
  property bool completed: false
  property string error: ""
  signal progress(var event)
  signal finished(bool success)

  function start(args) {
    if (running) return
    cancelled = false
    completed = false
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
        if (e.type === "done") job.completed = true
        if (e.type === "error") job.error = typeof e.code === "string" ? e.code : "internal"
      }
    }
    onExited: (code, status) => job.finished(!job.cancelled && !code && !status && job.completed && !job.error)
  }
}

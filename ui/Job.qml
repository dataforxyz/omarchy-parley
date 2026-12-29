import QtQuick
import Quickshell.Io

// Local jobs report progress and one terminal result as JSON lines.
Process {
  id: job
  required property var service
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
    exec([service.executable].concat(args, ["--json"]))
  }
  function cancel() {
    if (!running || cancelled) return
    cancelled = true
    if (processId) job.signal(15)
  }
  onStarted: if (cancelled) job.signal(15)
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
  onExited: (code, status) => finished(!cancelled && !code && !status && completed && !error)
}

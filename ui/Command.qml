import QtQuick
import Quickshell.Io

// One short-lived CLI request. Nothing passed on stdin becomes an argument.
Process {
  id: request
  required property var done
  property string input: ""
  property bool json: true
  property int limit: 1048576
  stdout: StdioCollector { id: result }
  onStarted: {
    if (stdinEnabled) {
      write(input + "\n")
      stdinEnabled = false
      input = ""
    }
  }
  onExited: (code, status) => {
    // Only a search can report an empty result as status 3.
    const search = command[1] === "sessions" && command[2] === "search"
    const success = code === 0 || (search && code === 3 && result.text.trim() === "[]")
    const tooLarge = code === 4 || result.data.byteLength > limit
    finish(success && status === 0 && !tooLarge, code, tooLarge)
  }

  function finish(ok, status, tooLarge = false) {
    const callback = done
    if (!callback) return
    done = null
    input = ""
    timeout.stop()
    let output = ok ? result.text : null
    if (ok && json) {
      try { output = JSON.parse(output) }
      catch (err) { ok = false }
    }
    destroy()
    callback(ok, ok ? output : null, status, tooLarge)
  }

  // A failed start may never emit exited.
  readonly property Timer timeout: Timer {
    interval: 15000
    running: true
    onTriggered: {
      if (request.running) request.signal(15)
      request.finish(false)
    }
  }
  Component.onCompleted: running = true
}

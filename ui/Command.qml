import QtQuick
import Quickshell.Io

// One short-lived CLI request. Nothing passed on stdin becomes an argument.
// Guard failed starts too (there may be no exited signal in that case).
Item {
  id: request
  required property var argv
  required property var done
  property string input: ""
  property bool json: true
  property bool sendInput: false
  property bool searching: false
  property int limit: 1048576

  function finish(ok, output, status, tooLarge = false) {
    const callback = done
    if (!callback) return
    done = null
    input = ""
    timeout.stop()
    destroy()
    if (ok && json) {
      try { output = JSON.parse(output) }
      catch (err) { ok = false }
    }
    callback(ok, ok ? output : null, status, tooLarge)
  }

  Process {
    id: child
    command: request.argv
    stdinEnabled: request.sendInput
    stdout: StdioCollector { id: result }
    onStarted: {
      if (request.sendInput) {
        child.write(request.input + "\n")
        child.stdinEnabled = false
        request.input = ""
      }
    }
    onExited: (code, status) => {
      // The CLI returns [] and status 3 for a valid search with no matches.
      const success = code === 0 || (request.searching && code === 3 && result.text.trim() === "[]")
      // sessions show refuses an oversized journal before it reaches the shell.
      const tooLarge = code === 4 || result.data.byteLength > request.limit
      request.finish(success && status === 0 && !tooLarge, tooLarge ? "" : result.text, code, tooLarge)
    }
  }
  Timer {
    id: timeout
    interval: 15000
    onTriggered: {
      if (child.running) child.signal(15)
      request.finish(false, "")
    }
  }
  Component.onCompleted: {
    timeout.start()
    child.running = true
  }
}

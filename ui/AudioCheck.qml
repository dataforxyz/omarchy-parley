import QtQuick

Job {
  property string kind: ""
  property real level: 0
  property bool playing: false
  property var results: ({})

  function test(source, replay) {
    if (running || service.busy) return
    kind = source
    level = 0
    playing = false
    start(["test-audio", source].concat(replay ? ["--playback"] : []))
  }
  onProgress: e => {
    if (Number.isFinite(e.level) && e.level >= 0 && e.level <= 1)
      level = Math.max(0, 1 + Math.log10(e.level) / 3)
    if (e.playing === true) playing = true
  }
  onFinished: success => {
    if (service.notice === "audio.stopFirst") service.notice = ""
    const result = success ? completed.result : error
    const allowed = success ? ["detected", "quiet", "played"] : ["busy", "monitor", "playback-failed"]
    const code = allowed.includes(result) ? result : "unavailable"
    results = Object.assign({}, results, {[kind]: cancelled ? "" : code})
  }
}

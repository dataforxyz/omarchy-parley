import QtQuick
import "Data.js" as Data

Job {
  id: job
  property string session: ""
  property real fraction: 0
  property bool naming: false
  property int request: 0
  readonly property bool here: running && session === service.archivedId

  function load(id) {
    if (!Data.validId(id)) return
    const token = ++request
    service.run(["speakers", id, "--show"], (ok, value, status) => {
      if (token !== request || id !== service.archivedId) return
      if (ok) service.archive.applyNames(value)
      else if (status !== 3) service.problem = "speakers"
    }, "", true, 16777216)
  }
  function identify(count) {
    if (running || naming || !Data.validId(service.archivedId) || !service.archive.audio) return
    session = service.archivedId
    service.problem = ""
    fraction = 0
    const args = ["speakers", session]
    if (count) args.push("--count", count)
    start(args)
  }
  function rename(number, name) {
    const id = service.archivedId
    if (!Data.validId(id) || !Number.isSafeInteger(number) || number < 1 || naming || here) return
    const token = ++request
    naming = true
    service.run(["speakers", id, "--name", String(number)], (ok, value) => {
      naming = false
      if (token !== request || id !== service.archivedId) return
      if (ok) {
        service.archive.applyNames(value)
        service.problem = ""
      } else service.problem = "rename"
    }, name, true, 16777216)
  }
  onProgress: e => {
    if (Number.isFinite(e.done) && Number.isFinite(e.total) && e.total > 0)
      fraction = Math.min(1, Math.max(0, e.done / e.total))
  }
  onFinished: success => {
    if (session !== service.archivedId || cancelled) return
    if (success) load(session)
    else if (error === "not-set-up") {
      service.speakerModels.ready = false
      service.problem = "speakerSetup"
    } else service.problem = ["live", "no-audio"].includes(error) ? error : "speakers"
  }
}

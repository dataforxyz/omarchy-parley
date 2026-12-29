import QtQuick

Job {
  id: models
  required property string kind
  property double bytes: 0
  property double downloaded: 0
  property bool ready: false
  property bool checking: false
  property bool removing: false
  property bool failed: false

  function check() {
    if (checking || running) return
    checking = true
    failed = false
    bytes = 0
    service.run(["setup", kind, "--status"], (ok, value) => {
      checking = false
      if (ok && value && Number.isFinite(value.bytes) && (value.bytes > 0 || value.ready === true)) {
        ready = value.ready === true
        bytes = value.bytes
      } else failed = true
    })
  }
  function install(remove) {
    if (running || checking || (!remove && !bytes)) return
    removing = remove
    failed = false
    downloaded = 0
    start(["setup", kind].concat(remove ? ["--remove"] : [], ["--yes"]))
  }
  onProgress: e => {
    if (Number.isFinite(e.downloaded) && e.downloaded >= 0) downloaded = e.downloaded
  }
  onFinished: success => {
    if (success) ready = !removing
    failed = !success && !cancelled
    if (kind === "local") service.refreshEngines()
  }
}

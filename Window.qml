import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons as Commons
import "ui"

Item {
  id: panel
  property var shell: null
  property var service: null
  property bool opened: false
  property string request: ""

  function open(payloadJson) {
    let payload
    try { payload = JSON.parse(payloadJson || "{}") } catch (err) { payload = {} }
    opened = true
    window.visible = true
    request = payload && typeof payload.action === "string" ? payload.action : ""
    if (service) activate()
  }

  function activate() {
    // Keep an idle bar completely passive, including at shell startup.
    if (!service.loaded) service.load()
    if (request === "start") {
      request = ""
      service.begin()
    } else if (body.item) showRequestedPage()
    if (window.minimized) window.minimized = false
    // A plain requestActivate() cannot switch workspaces on some compositors.
    const surface = ToplevelManager.toplevels.values.find(item =>
      item.title === window.title && item.appId === Quickshell.appId)
    if (surface) surface.activate()
    else Qt.callLater(() => { if (body.Window.window) body.Window.window.requestActivate() })
  }

  function showRequestedPage() {
    if (request === "settings") body.item.showSettings()
    request = ""
  }

  onServiceChanged: if (opened && service) activate()

  function close() {
    request = ""
    opened = false
    if (service) {
      service.stop()
      service.audioCheck.cancel()
      service.cancelQuery()
      service.speakers.cancel()
      service.speakerModels.cancel()
      service.localModels.cancel()
    }
    window.visible = false
  }

  function dismiss() {
    if (shell) shell.hide("dataforxyz.parley")
    else close()
  }

  FloatingWindow {
    id: window
    visible: false
    title: "Parley"
    implicitWidth: 980
    implicitHeight: 620
    minimumSize: Qt.size(420, 260)
    color: Commons.Color.background
    onVisibleChanged: if (!visible && panel.opened) panel.dismiss()

    Label {
      anchors.centerIn: parent
      visible: !body.active
      text: panel.service ? panel.service.strings.t("loading") : "Parley"
    }

    Loader {
      id: body
      anchors.fill: parent
      onLoaded: {
        forceActiveFocus()
        panel.showRequestedPage()
      }
      active: panel.opened && !!panel.service && panel.service.loaded
      sourceComponent: Workspace {
        service: panel.service
        onDismiss: panel.dismiss()
      }
    }
  }
}

import QtQuick
import qs.Ui
import qs.Commons as Commons
import "ui/Data.js" as Data

BarWidget {
  id: root
  moduleName: "dataforxyz.parley"
  visible: setting("showIcon", true) !== false && (setting("onlyWhileActive", false) !== true || inUse)
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  readonly property var host: root.bar ? root.bar.shell : null
  readonly property var service: host ? host.serviceFor(root.moduleName) : null
  property var registered: null
  function register(target) {
    if (registered) registered.widgets = registered.widgets.filter(item => item && item !== root)
    registered = target
    if (target) target.widgets = target.widgets.concat([root])
  }
  onServiceChanged: register(service && service.barSettings)
  Component.onDestruction: register(null)
  readonly property bool saving: !!service && service.savingAudio
  readonly property bool testing: !!service && service.audioCheck.running
  readonly property bool inUse: testing || (!!service && service.busy)
  readonly property bool mic: !!service && (testing ? service.audioCheck.kind === "mic" && !service.audioCheck.playing :
      service.active && service.confirmed && service.current.mic)
  readonly property string phase: !service ? "idle" : service.starting ? "starting" : service.phase
  readonly property string status: testing ? "idle" : saving ? "recording" : phase

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    centerFigures: false
    foreground: root.service && bar ? root.service.barSettings.colorFor(root.status, bar.barForeground, bar.background, bar.transparent)
        : Commons.Color.accent
    // Glass uses a fixed tint, even over a wallpaper opposite to the theme.
    Rectangle {
      z: -1
      anchors.fill: parent
      anchors.margins: Commons.Style.space(4)
      visible: !!root.service && root.service.barSettings.colored &&
          !!root.host.barConfig && root.host.barConfig.background === "glassy"
      color: root.bar ? root.bar.background : "transparent"
      radius: Commons.Style.cornerRadius
    }
    text: {
      const icons = [root.testing ? "󰕾" : Data.icons[root.status] || "󰔛"]
      if (root.saving && root.phase !== "listening") icons.push(Data.icons[root.phase] || "󰔛")
      if (root.mic) icons.push("󰍬")
      return icons.join(root.vertical ? "\n" : "  ")
    }
    tooltipText: Data.neutral(strings.t(root.inUse ? "bar.stop" : "bar.start")
        .arg(strings.t(root.testing ? "testAudio" : "state." + root.phase)) +
        (root.mic ? "\n" + strings.t("bar.mic") : "") + (root.saving ? "\n" + strings.t("recording") : "") +
        "\n" + strings.t("bar.settings"))
    onPressed: mouseButton => {
      if (mouseButton === Qt.RightButton && root.testing) root.service.audioCheck.cancel()
      else if (mouseButton === Qt.RightButton && root.service && root.service.busy) root.service.stop()
      else if (root.host) root.host.summon(root.moduleName, JSON.stringify({
        action: mouseButton === Qt.MiddleButton ? "settings" : mouseButton === Qt.RightButton ? "start" : "open"
      }))
    }
  }
}

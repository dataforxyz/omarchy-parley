import QtQuick
import qs.Ui
import qs.Commons
import "ui/Data.js" as Data

BarWidget {
  id: root
  moduleName: "dataforxyz.parley"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  readonly property var host: root.bar ? root.bar.shell : null
  readonly property var service: host ? host.serviceFor(root.moduleName) : null
  readonly property bool saving: !!service && service.savingAudio
  readonly property bool mic: !!service && service.active && service.confirmed && service.current.mic
  readonly property string phase: service ? service.phase : "idle"

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    active: (root.service && root.service.busy) || root.phase === "error"
    readonly property string statusIcon: root.phase === "idle" ? "󰨖"
        : root.phase === "paused" ? "󰏤"
        : root.phase === "error" ? "󰀪"
        : root.phase === "reconnecting" ? "󰑓"
        : root.phase === "listening" ? "󰑊" : "󰔛"
    text: root.vertical ? (root.saving ? "󰆓" : root.mic && root.phase === "listening" ? "󰍬" : statusIcon)
        : statusIcon + (root.saving ? "  󰆓" : root.phase === "listening" ? "  󰨖" : "") + (root.mic ? "  󰍬" : "")
    tooltipText: Data.neutral(strings.t(root.service && root.service.busy ? "bar.stop" : "bar.start").arg(strings.t("state." + root.phase)) +
        (root.mic ? "\n" + strings.t("bar.mic") : "") + (root.saving ? "\n" + strings.t("recording") : ""))
    onPressed: mouseButton => {
      if (mouseButton === Qt.RightButton && root.service && root.service.busy) root.service.stop()
      else if (root.host && (mouseButton === Qt.LeftButton || mouseButton === Qt.RightButton))
        root.host.summon(root.moduleName, JSON.stringify({action: mouseButton === Qt.RightButton ? "start" : "open"}))
    }
  }
}

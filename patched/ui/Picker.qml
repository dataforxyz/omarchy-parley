import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui

Controls.Popup {
  id: popup
    Shortcut {
      sequence: "Ctrl+Space"
      enabled: popup.visible
      autoRepeat: false
      onActivated: { popup.close(); desk.toggle() }
    }
  required property var desk
  property string kind: ""
  readonly property var service: desk.service
  readonly property var tr: service.strings
  readonly property var options: service.settings
  readonly property bool languages: kind === "source" || kind === "target"
  readonly property var items: choices()
  property var anchor: null
  modal: true
  focus: true
  padding: Style.space(8)
  width: Math.min(desk.width - Style.space(12), Style.space(kind === "engine" ? 480 : 304))
  height: Math.min(desk.height - desk.popupInset - Style.space(16), padding * 2 + fieldHeight + Math.min(8, Math.max(1, items.length)) * rowHeight)
  readonly property int fieldHeight: languages ? Style.space(42) : 0
  readonly property int rowHeight: Style.space(kind === "engine" ? 58 : 34)
  background: Rectangle {
    color: Commons.Color.background
    border.color: Commons.Color.popups.border
    radius: Style.cornerRadius
  }
  Controls.Overlay.modal: Rectangle { color: Util.alpha(Commons.Color.background, 0.38) }

  function choices() {
    if (kind === "engine") return service.engines.map(e => ({
      id: e.id, name: e.label, note: desk.engineSummary(e),
      disabled: service.active && (e.available === "not-set-up" || (!!e.provider && e.key !== "set"))
    }))
    if (kind === "mode" && service.engine) return service.engine.modes.map(m => ({id: m, name: tr.t(m)}))
    if (kind === "layout") return ["auto", "rows", "columns"].map(l => ({id: l, name: tr.t("layout." + l)}))
    if (languages && service.engine) {
      const codes = (kind === "source" ? service.engine.sources : service.engine.targets) || []
      const q = search.text.toLocaleLowerCase().trim()
      return codes.map(c => ({id: c, name: desk.language(c), native: c === "auto" ? "" : Qt.locale(c).nativeLanguageName}))
        .filter(v => (v.name + " " + v.id + " " + v.native).toLocaleLowerCase().includes(q))
    }
    return []
  }

  function show(control, name) {
    anchor = control
    kind = name
    search.clear()
    const point = control.mapToItem(desk, 0, 0)
    x = Math.min(desk.width - width - 6, Math.max(6, point.x + (Commons.I18n.rightToLeft ? control.width - width : 0)))
    y = Math.max(6 + desk.popupInset, Math.min(desk.height - height - 6, point.y + control.height + 3))
    open()
    list.currentIndex = Math.max(0, items.findIndex(item => item.id === options[name]))
    list.positionViewAtIndex(list.currentIndex, ListView.Contain)
    if (languages) search.forceActiveFocus()
    else list.forceActiveFocus()
  }

  function pick(i) {
    const option = items[i]
    if (!option || option.disabled) return
    close()
    if (kind === "engine") {
      service.choose(option.id)
      if (service.needsSetup && !service.busy) desk.setup = true
    } else {
      const patch = {}
      patch[kind] = option.id
      service.change(patch)
    }
  }

  onClosed: if (anchor) anchor.forceActiveFocus()
  contentItem: Item {
    LayoutMirroring.enabled: Commons.I18n.rightToLeft
    LayoutMirroring.childrenInherit: true
    Field {
      id: search
      visible: popup.languages
      width: parent.width
      hint: popup.tr.t(popup.kind === "source" ? "searchSource" : "searchTarget")
      onTextChanged: list.currentIndex = 0
      Keys.onDownPressed: list.incrementCurrentIndex()
      Keys.onUpPressed: list.decrementCurrentIndex()
      onAccepted: popup.pick(list.currentIndex)
    }
    Label {
      visible: !list.count
      width: parent.width
      y: popup.fieldHeight
      text: popup.tr.t("noMatches")
      horizontalAlignment: Text.AlignHCenter
    }
    ListView {
      id: list
      anchors.fill: parent
      anchors.topMargin: popup.fieldHeight
      model: popup.items
      clip: true
      activeFocusOnTab: true
      keyNavigationEnabled: true
      highlightMoveDuration: 0
      Keys.onReturnPressed: popup.pick(currentIndex)
      Keys.onEnterPressed: popup.pick(currentIndex)
      Keys.onSpacePressed: popup.pick(currentIndex)
      Ui.WheelScroll { flickable: list }
      delegate: Rectangle {
        id: row
        required property var modelData
        required property int index
        width: list.width
        height: popup.rowHeight
        radius: Style.cornerRadius
        opacity: modelData.disabled ? 0.55 : 1
        color: row.ListView.isCurrentItem || hit.containsMouse
            ? Style.hoverFillFor(Commons.Color.foreground, Commons.Color.accent) : "transparent"
        RowLayout {
          anchors.fill: parent
          anchors.leftMargin: Style.space(8)
          anchors.rightMargin: Style.space(8)
          Label {
            Layout.preferredWidth: Style.space(17)
            text: row.modelData.id === popup.options[popup.kind] ? "󰄬" : ""
            color: Commons.Color.accent
          }
          Column {
            Layout.fillWidth: true
            Label {
              width: parent.width
              text: row.modelData.name
              font.pixelSize: Style.font.subtitle
            }
            Label {
              width: parent.width
              visible: !!row.modelData.note
              text: row.modelData.disabled ? popup.tr.t("stopForSetup") : row.modelData.note || ""
              opacity: 0.78
              wrapMode: Text.Wrap
              maximumLineCount: 2
              font.pixelSize: Style.font.bodySmall
            }
          }
          Label {
            visible: popup.languages
            text: row.modelData.id
            opacity: 0.65
          }
        }
        MouseArea {
          id: hit
          anchors.fill: parent
          enabled: !row.modelData.disabled
          hoverEnabled: true
          cursorShape: Qt.PointingHandCursor
          onClicked: popup.pick(row.index)
        }
      }
    }
  }
}

import QtQuick
import qs.Commons
import qs.Commons as Commons

Item {
  id: reading
  required property var desk
  required property bool archive
  readonly property var service: desk.service
  readonly property var settings: service.settings
  readonly property var book: archive ? service.archive : service.live
  readonly property var config: archive ? book.config : service.current
  readonly property bool translating: archive ? book.target.count > 0 : config.mode === "translate"
  readonly property bool original: !translating || settings.showSource
  readonly property bool translated: translating && settings.showTarget
  readonly property bool both: original && translated
  readonly property bool columns: settings.layout === "columns" ||
      (settings.layout === "auto" && width >= Style.space(760))
  readonly property int span: Math.max(0, (columns ? width : height) - handle)
  readonly property int handle: Style.space(12)
  readonly property int minimum: Math.min(span / 2, Style.space(columns ? 140 : 62))
  readonly property int share: Math.round(Math.max(minimum, Math.min(span - minimum, settings.split * span)))
  readonly property bool rtl: Commons.I18n.rightToLeft

  function zoom(steps) {
    service.change({textSize: Math.min(40, Math.max(10, settings.textSize + steps))})
  }
  function split(value) {
    service.change({split: Math.max(0.15, Math.min(0.85, value))})
  }

  Pane {
    id: source
    service: reading.service
    archive: reading.archive
    stream: reading.book.source
    book: reading.book
    onRename: (control, number) => reading.desk.rename(control, number)
    title: service.strings.t("original")
    language: reading.desk.language(reading.desk.automatic(reading.config) ? "auto" : reading.config.source)
    waiting: service.strings.t(service.busy ? "waitingAudio" : "emptySource")
    both: reading.both
    visible: reading.original
    x: reading.columns && reading.rtl ? parent.width - width : 0
    width: both && reading.columns ? reading.share : parent.width
    height: both && !reading.columns ? reading.share : parent.height
    onHideRequested: service.change({showSource: false})
    onZoom: steps => reading.zoom(steps)
  }

  MouseArea {
    id: divider
    visible: reading.both
    activeFocusOnTab: true
    hoverEnabled: true
    preventStealing: true
    cursorShape: reading.columns ? Qt.SplitHCursor : Qt.SplitVCursor
    width: reading.columns ? reading.handle : parent.width
    height: reading.columns ? parent.height : reading.handle
    x: reading.columns ? (reading.rtl ? reading.span - reading.share : reading.share) : 0
    y: reading.columns ? 0 : reading.share
    Accessible.role: Accessible.Slider
    Accessible.name: reading.service.strings.t("resize")
    property real offset: 0
    function position(mouse) {
      const p = mapToItem(reading, mouse.x, mouse.y)
      return reading.columns ? (reading.rtl ? reading.width - p.x : p.x) : p.y
    }
    onPressed: mouse => {
      forceActiveFocus()
      offset = position(mouse) - reading.share
    }
    onPositionChanged: mouse => {
      if (pressed) reading.split((position(mouse) - offset) / Math.max(1, reading.span))
    }
    onDoubleClicked: reading.split(0.5)
    Keys.onPressed: event => {
      const key = Util.readingKey(event)
      event.accepted = true
      if (key === Qt.Key_Left || key === Qt.Key_Up) reading.split(reading.settings.split - 0.05)
      else if (key === Qt.Key_Right || key === Qt.Key_Down) reading.split(reading.settings.split + 0.05)
      else if (key === Qt.Key_Return || key === Qt.Key_Space) reading.split(0.5)
      else event.accepted = false
    }

    Rule {
      anchors.centerIn: parent
      width: reading.columns ? implicitWidth : parent.width
      height: reading.columns ? parent.height : implicitHeight
    }
    Rectangle {
      anchors.centerIn: parent
      width: Style.space(reading.columns ? 4 : 44)
      height: Style.space(reading.columns ? 44 : 4)
      color: divider.pressed || divider.containsMouse || divider.activeFocus ? Commons.Color.accent : Util.alpha(Commons.Color.foreground, 0.48)
      radius: Style.cornerRadius
    }
  }

  Pane {
    id: target
    service: reading.service
    archive: reading.archive
    stream: reading.book.target
    book: reading.book
    onRename: (control, number) => reading.desk.rename(control, number)
    title: service.strings.t("translation")
    language: reading.desk.language(reading.config.target)
    waiting: service.strings.t(service.busy ? "waitingTranslation" : "emptyTarget")
    both: reading.both
    visible: reading.translated
    x: reading.columns && !reading.rtl ? parent.width - width : 0
    y: reading.columns ? 0 : parent.height - height
    width: both && reading.columns ? reading.span - reading.share : parent.width
    height: both && !reading.columns ? reading.span - reading.share : parent.height
    onHideRequested: service.change({showTarget: false})
    onZoom: steps => reading.zoom(steps)
  }
}

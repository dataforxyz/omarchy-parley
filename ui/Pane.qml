import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "Data.js" as Data

Item {
  id: pane
  required property var service
  required property var stream
  required property string title
  required property string language
  required property var book
  readonly property bool speakers: book.labels
  signal rename(var control, int number)
  required property bool archive
  required property bool both
  required property string waiting
  signal hideRequested()
  signal zoom(int steps)

  readonly property var tr: service.strings
  readonly property int size: service.settings.textSize
  readonly property bool shortPane: height < Style.space(110)
  readonly property real margin: shortPane || width < Style.space(320) ? Style.space(10) : Style.space(20)
  readonly property bool narrow: width < Style.space(290)
  readonly property color accent: Commons.Color.accent
  readonly property color ink: Commons.Color.foreground
  property bool following: !archive

  // ListView only instantiates the visible paragraphs and a small cache.
  // Selection lives in document coordinates, independent of their lifetimes.
  property int anchorRow: -1
  property int anchorPos: 0
  property int headRow: -1
  property int headPos: 0
  readonly property bool forwards: anchorRow < headRow || (anchorRow === headRow && anchorPos <= headPos)
  readonly property int first: forwards ? anchorRow : headRow
  readonly property int last: forwards ? headRow : anchorRow
  readonly property int from: forwards ? anchorPos : headPos
  readonly property int to: forwards ? headPos : anchorPos
  readonly property bool selected: first >= 0 && (first !== last || from !== to)

  function clearSelection() {
    anchorRow = headRow = -1
    anchorPos = headPos = 0
  }

  // Keep selection endpoints on their original words when an earlier
  // partial disappears. If an endpoint itself vanished, clip it inward.
  function withdraw(row) {
    if (first < 0 || row > last) return
    if (row === first && first === last) {
      clearSelection()
      return
    }
    const forward = forwards
    const lo = row < first ? first - 1 : first
    const hi = last - 1
    const start = row === first ? 0 : from
    const end = row === last ? stream.get(hi).words.length : to
    anchorRow = forward ? lo : hi
    headRow = forward ? hi : lo
    anchorPos = forward ? start : end
    headPos = forward ? end : start
  }

  function selectAll() {
    if (!stream.count) return
    anchorRow = 0
    anchorPos = 0
    headRow = stream.count - 1
    headPos = stream.get(headRow).words.length
  }

  function copy(all) {
    if (!all && !selected) return
    const entireSelection = selected && first === 0 && from === 0 && last === stream.count - 1 &&
                            to === stream.get(last).words.length
    if ((all || entireSelection) && archive && stream.truncated) {
      service.copySession(stream === service.archive.source ? "source" : "target", all)
      return
    }
    const lines = []
    const start = all ? 0 : first
    const end = all ? stream.count - 1 : last
    for (let i = start; i <= end; ++i) {
      const entry = stream.get(i)
      const line = entry.words.slice(!all && i === start ? from : 0, !all && i === end ? to : undefined)
      lines.push(speakers && all ? book.line(entry.track, entry.seg, line, tr) : line)
    }
    service.copy(lines.join("\n\n"))
  }

  function hit(x, y, begin, word) {
    const localY = list.contentY + Math.max(0, Math.min(list.height - 1, y))
    let i = list.indexAt(1, localY)
    if (i === -1 && list.atYEnd && stream.count) i = stream.count - 1
    const item = list.itemAtIndex(i)
    if (!item) return
    const edit = item.editor
    const point = edit.mapFromItem(area, x, y)
    let pos = point.y < 0 ? 0 : (point.y >= edit.height ? edit.length : edit.positionAt(point.x, point.y))
    pos = Math.max(0, pos)
    if (word) {
      edit.cursorPosition = pos
      edit.selectWord()
      anchorRow = headRow = i
      anchorPos = edit.selectionStart
      headPos = edit.selectionEnd
      following = false
      return
    }
    if (begin) {
      anchorRow = i
      anchorPos = pos
    }
    headRow = i
    headPos = pos
  }

  function stick() {
    if (!visible || !following || !stream.count || area.pressed) return
    list.forceLayout()
    list.positionViewAtEnd()
  }

  function end() {
    following = !archive
    list.positionViewAtEnd()
  }

  function scroll(delta) {
    if (delta < 0) following = false
    const bottom = list.originY + Math.max(0, list.contentHeight - list.height)
    list.contentY = Math.max(list.originY, Math.min(bottom, list.contentY + delta))
    if (delta > 0 && list.atYEnd && !selected) end()
  }

  Connections {
    target: pane.stream
    function onRevisionChanged() {
      if (pane.following) Qt.callLater(pane.stick)
    }
    function onShifted(from, to) {
      pane.anchorRow = Data.shifted(pane.anchorRow, from, to)
      pane.headRow = Data.shifted(pane.headRow, from, to)
    }
    function onWithdrawn(row) { pane.withdraw(row) }
    function onTrimmed(amount) {
      if (pane.first < amount) pane.clearSelection()
      else {
        pane.anchorRow -= amount
        pane.headRow -= amount
      }
    }
    function onEpochChanged() {
      pane.clearSelection()
      if (!pane.stream.count) pane.following = !pane.archive
    }
  }
  onVisibleChanged: if (visible) Qt.callLater(stick)
  onSizeChanged: Qt.callLater(stick)
  Component.onCompleted: Qt.callLater(stick)

  RowLayout {
    id: caption
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.leftMargin: pane.margin
    anchors.rightMargin: Style.space(8)
    height: Math.min(Style.space(pane.shortPane ? 26 : pane.height < 175 ? 30 : 44), pane.height)
    spacing: Style.spacing.sm

    Label {
      font.pixelSize: Style.font.subtitle
      font.bold: true
      text: pane.title
      Layout.maximumWidth: Math.max(0, caption.width - buttons.width - Style.space(6))
      color: pane.accent
    }
    Label {
      text: pane.stream.truncated ? pane.tr.t("recent") : pane.language
      opacity: 0.72
      leftPadding: Style.space(4)
      Layout.fillWidth: true
      Layout.minimumWidth: 0
      Layout.preferredWidth: 0
    }
    Row {
      id: buttons
      Tool {
        visible: !pane.archive && !pane.following && pane.stream.count > 0
        label: pane.narrow ? "" : pane.tr.t("backToLive")
        hint: pane.tr.t("backToLive")
        foreground: pane.accent
        iconText: "󰁅"
        active: true
        onClicked: {
          pane.clearSelection()
          pane.end()
          area.forceActiveFocus()
        }
      }
      Tool {
        iconText: "󰆏"
        visible: pane.stream.count > 0 && (!pane.narrow || pane.following || pane.archive)
        hint: pane.tr.t(pane.stream.truncated && !pane.archive ? "copyRecent" : "copyAll")
        onClicked: pane.copy(true)
      }
      Tool {
        iconText: "󰅖"
        hint: pane.tr.t("hide").arg(pane.title)
        visible: pane.both
        onClicked: pane.hideRequested()
      }
    }
  }

  ListView {
    id: list
    // Only interactive speaker labels intercept pointer input above the
    // selection surface. Paragraphs pass it through, including double clicks.
    z: 1
    anchors.top: caption.bottom
    anchors.bottom: parent.bottom
    width: parent.width
    model: pane.stream
    clip: true
    interactive: false
    cacheBuffer: 256
    boundsBehavior: Flickable.StopAtBounds
    onWidthChanged: Qt.callLater(pane.stick)
    onHeightChanged: Qt.callLater(pane.stick)
    onContentHeightChanged: if (pane.following && !atYEnd) Qt.callLater(pane.stick)

    delegate: Item {
      id: paragraph
      required property int index
      required property string track
      required property double seg
      readonly property int number: pane.book.number(track, seg)
      readonly property string speaker: pane.book.label(track, seg, pane.tr)
      required property string words
      required property bool partial
      property alias editor: body
      width: list.width
      height: body.y + body.implicitHeight + (pane.shortPane ? Style.space(4) : Math.round(pane.size * 0.85))
      readonly property bool inlineSpeaker: width >= Style.space(290)
      readonly property int gutter: pane.speakers && inlineSpeaker ? Style.space(pane.book.identified ? 88 : pane.shortPane ? 42 : 56) : 0

      Label {
        visible: pane.speakers && !paragraph.number
        anchors.left: parent.left
        anchors.leftMargin: pane.margin
        y: paragraph.inlineSpeaker ? Math.round((pane.size - font.pixelSize) * 0.65) : 0
        text: paragraph.speaker
        font.bold: true
        font.pixelSize: Style.font.bodySmall
        color: paragraph.track === "me" ? pane.accent : pane.ink
        opacity: paragraph.track === "me" ? 1 : 0.76
      }
      Loader {
        active: paragraph.number > 0
        anchors.left: parent.left
        anchors.leftMargin: pane.margin - Style.space(3)
        y: paragraph.inlineSpeaker ? Math.round((pane.size - Style.space(16)) / 2) : -Style.space(2)
        sourceComponent: Tool {
          label: paragraph.speaker
          hint: pane.tr.t("rename").arg(label)
          width: Style.space(84)
          height: Style.space(20)
          horizontalPadding: Style.space(2)
          leftAlign: true
          fontSize: Style.font.bodySmall
          foreground: pane.accent
          activeFocusOnTab: paragraph.y + parent.y >= list.contentY &&
              paragraph.y + parent.y + height <= list.contentY + list.height
          onClicked: pane.rename(this, paragraph.number)
        }
      }
      TextEdit {
        id: body
        enabled: false
        LayoutMirroring.enabled: false
        x: pane.margin + (Commons.I18n.rightToLeft ? 0 : paragraph.gutter)
        y: pane.speakers && !paragraph.inlineSpeaker ? Style.space(18) : 0
        width: Math.max(1, parent.width - pane.margin * 2 - paragraph.gutter)
        readOnly: true
        activeFocusOnPress: false
        activeFocusOnTab: false
        selectByMouse: false
        persistentSelection: true
        textFormat: TextEdit.PlainText
        text: paragraph.words
        font.family: Style.font.family
        font.pixelSize: pane.size
        wrapMode: TextEdit.Wrap
        color: pane.ink
        selectionColor: Style.selectionFillFor(pane.ink, pane.accent)
        selectedTextColor: color
        // TextEdit's implicit alignment follows the paragraph's own direction.
        readonly property int lo: pane.selected && pane.first <= paragraph.index && paragraph.index <= pane.last
            ? (pane.first === paragraph.index ? pane.from : 0) : -1
        readonly property int hi: paragraph.index === pane.last ? pane.to : length
        function paintSelection() {
          if (lo < 0) deselect()
          else select(Math.min(length, lo), Math.min(length, hi))
        }
        onLoChanged: paintSelection()
        onHiChanged: paintSelection()
        onTextChanged: paintSelection()
        Component.onCompleted: paintSelection()

        Rectangle {
          visible: paragraph.partial && pane.following && pane.service.active
          x: body.positionToRectangle(body.length).x
          y: body.positionToRectangle(body.length).y + 2
          height: pane.size
          width: Style.space(2)
          color: pane.accent
        }
      }
    }
  }

  Label {
    anchors.centerIn: list
    width: parent.width - pane.margin * 2
    horizontalAlignment: Text.AlignHCenter
    visible: !pane.stream.count
    text: pane.waiting
    opacity: 0.67
    font.pixelSize: Style.font.subtitle
    wrapMode: Text.Wrap
    maximumLineCount: 2
  }

  MouseArea {
    id: area
    anchors.fill: list
    activeFocusOnTab: true
    cursorShape: pane.stream.count ? Qt.IBeamCursor : Qt.ArrowCursor
    Accessible.name: pane.title
    onPressed: mouse => {
      area.forceActiveFocus(Qt.MouseFocusReason)
      pane.hit(mouse.x, mouse.y, pane.anchorRow < 0 || !(mouse.modifiers & Qt.ShiftModifier), false)
    }
    onDoubleClicked: mouse => pane.hit(mouse.x, mouse.y, true, true)
    onPositionChanged: mouse => {
      if (!pressed) return
      pane.hit(mouse.x, mouse.y, false, false)
      if (pane.selected) pane.following = false
    }
    onReleased: if (!pane.selected) Qt.callLater(pane.stick)
    onWheel: event => {
      const delta = event.pixelDelta.y * Style.touchpadScrollFactor || event.angleDelta.y / 120 * pane.size * 3
      if (!delta) return
      if (event.modifiers & Qt.ControlModifier) pane.zoom(Math.sign(delta))
      else pane.scroll(-delta)
      if (pressed) pane.hit(mouseX, mouseY, false, false)
    }
    Timer {
      interval: 32
      repeat: true
      running: area.pressed && (area.mouseY < 0 || area.mouseY > area.height)
      onTriggered: {
        pane.scroll(area.mouseY < 0 ? -pane.size : pane.size)
        pane.hit(area.mouseX, area.mouseY, false, false)
      }
    }
    Keys.onPressed: event => {
      event.accepted = true
      if (event.matches(StandardKey.Copy)) pane.copy(false)
      else if (event.matches(StandardKey.SelectAll)) pane.selectAll()
      else if (event.key === Qt.Key_Escape && pane.selected) pane.clearSelection()
      else if (event.key === Qt.Key_Home) {
        pane.following = false
        list.positionViewAtBeginning()
      } else if (event.key === Qt.Key_End) pane.end()
      else if (event.key === Qt.Key_PageUp) pane.scroll(-list.height * 0.88)
      else if (event.key === Qt.Key_PageDown) pane.scroll(list.height * 0.88)
      else if (event.key === Qt.Key_Up) pane.scroll(-pane.size * 1.25)
      else if (event.key === Qt.Key_Down) pane.scroll(pane.size * 1.25)
      else event.accepted = false
    }
    Rectangle {
      anchors.fill: parent
      visible: area.activeFocus && area.focusReasonForRing
      color: "transparent"
      border.color: pane.accent
    }
    property bool focusReasonForRing: false
    onActiveFocusChanged: focusReasonForRing = activeFocus && !pressed
  }

  // Drive the scrollbar from the viewport, never the other way around when
  // rows arrive. This keeps the reading position fixed when the thumb shrinks.
  MouseArea {
    id: rail
    z: 2
    anchors.top: list.top
    anchors.bottom: list.bottom
    anchors.right: parent.right
    width: Style.space(12)
    visible: list.contentHeight > list.height
    hoverEnabled: true
    property real offset: 0
    function seek(y) {
      const fraction = Math.max(0, Math.min(1, (y - offset) / Math.max(1, height - thumb.height)))
      pane.following = false
      if (fraction === 1) pane.end()
      else if (fraction === 0) list.positionViewAtBeginning()
      else list.contentY = list.originY + fraction * (list.contentHeight - list.height)
    }
    onPressed: mouse => {
      offset = mouse.y >= thumb.y && mouse.y <= thumb.y + thumb.height ? mouse.y - thumb.y : thumb.height / 2
      seek(mouse.y)
    }
    onPositionChanged: mouse => { if (pressed) seek(mouse.y) }
    Rectangle {
      id: thumb
      anchors.horizontalCenter: parent.horizontalCenter
      width: rail.containsMouse || rail.pressed ? Style.space(6) : Style.space(3)
      height: Math.min(rail.height, Math.max(Style.space(20), list.visibleArea.heightRatio * rail.height))
      y: Math.max(0, Math.min(rail.height - height, list.visibleArea.yPosition / Math.max(0.0001, 1 - list.visibleArea.heightRatio) * (rail.height - height)))
      color: rail.containsMouse || rail.pressed ? pane.accent : Util.alpha(pane.ink, 0.36)
      radius: Style.cornerRadius
    }
  }
}

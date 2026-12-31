import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons

GridLayout {
  id: pair
  required property var desk
  property bool languages: false
  readonly property bool second: !languages || desk.settings.mode === "translate"
  readonly property bool captions: desk.setup && desk.height >= Style.space(370)
  readonly property bool arrow: languages && second && !captions
  columns: !second ? 1 : arrow ? 3 : 2
  columnSpacing: Style.space(desk.setup ? 12 : 3)
  rowSpacing: Style.space(5)
  Layout.fillWidth: true
  Layout.minimumWidth: 0
  Layout.preferredWidth: desk.cramped && !desk.setup ? -1 : Style.space(!languages ? 288 : second ? 252 : 132)
  Label {
    visible: pair.captions
    text: pair.desk.tr.t(pair.languages ? "spoken" : "engine")
    font.bold: true
  }
  Label {
    visible: pair.captions && pair.second
    text: pair.desk.tr.t(pair.languages ? "translated" : "mode")
    font.bold: true
  }
  Chooser { desk: pair.desk; kind: pair.languages ? "source" : "engine" }
  Label {
    visible: pair.arrow
    text: Commons.I18n.rightToLeft ? "←" : "→"
  }
  Chooser { desk: pair.desk; kind: pair.languages ? "target" : "mode"; visible: pair.second }
}

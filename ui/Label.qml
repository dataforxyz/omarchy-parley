import QtQuick
import qs.Commons
import qs.Commons as Commons

Text {
  textFormat: Text.PlainText
  Accessible.role: Accessible.StaticText
  Accessible.name: text
  color: Commons.Color.foreground
  font.family: Style.font.family
  font.pixelSize: Style.font.body
  verticalAlignment: Text.AlignVCenter
  elide: Text.ElideRight
}

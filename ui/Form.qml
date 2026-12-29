import QtQuick
import QtQuick.Controls.Basic as Controls
import qs.Ui as Ui

Flickable {
  id: form
  property alias scrollBar: bar
  clip: true
  boundsBehavior: Flickable.StopAtBounds
  Ui.WheelScroll { flickable: form }
  Controls.ScrollBar.vertical: ScrollHandle { id: bar }

  // Keep the focused row and its instructions together, including when a
  // test result wraps or a new field appears in a short tiled window.
  function revealFocus() {
    const item = Window.window && Window.window.activeFocusItem
    if (!visible || !item || !contentItem) return
    let ancestor = item
    while (ancestor && ancestor !== contentItem) ancestor = ancestor.parent
    if (!ancestor) return
    const row = item.parent && item.parent.height <= height ? item.parent : item
    const y = row.mapToItem(contentItem, 0, 0).y
    if (y < contentY) contentY = y
    else if (y + row.height > contentY + height) contentY = y + row.height - height
  }
  onContentHeightChanged: Qt.callLater(revealFocus)
  Connections {
    target: form.Window.window
    function onActiveFocusItemChanged() { form.revealFocus() }
  }
}

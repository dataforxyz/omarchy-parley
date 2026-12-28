import QtQuick
import "Data.js" as Data

QtObject {
  id: book

  // At two turns per second on *each* track this still fits two hours per
  // language. Keep the two streams independent, including during reconfigure.
  component Stream: ListModel {
    property int units: 0
    property int epoch: 0
    property int revision: 0
    property var pending: new Map()

    function reset() {
      clear()
      pending.clear()
      units = 0
      epoch++
    }

    function put(e) {
      const finalText = e.type === "segment"
      const current = pending.get(e.seg)
      if (current !== undefined) {
        units -= get(current).words.length
        setProperty(current, "words", e.text)
        if (finalText) {
          setProperty(current, "partial", false)
          pending.delete(e.seg)
        }
      } else {
        if (!finalText) {
          if (pending.size >= 32) return
          pending.set(e.seg, count)
        }
        append({words: e.text, track: e.track, partial: !finalText})
      }
      units += e.text.length
      if (units > 4194304 || count > 32000) {
        let n = 0
        while (units > 4000000 || count - n > 31000) units -= get(n++).words.length
        remove(0, n)
        pending.forEach((i, seg) => {
          if (i < n) pending.delete(seg)
          else pending.set(seg, i - n)
        })
        epoch++
      }
      revision++
    }
  }

  readonly property Stream source: Stream {}
  readonly property Stream target: Stream {}
  readonly property ListModel notes: ListModel {}
  property bool speakers: false
  property var config: ({})

  function reset() {
    source.reset()
    target.reset()
    notes.clear()
    speakers = false
    config = ({})
  }

  function accept(e) {
    if (e.type === "segment" || e.type === "partial") {
      if ((e.side !== "source" && e.side !== "target") ||
          (e.track !== "me" && e.track !== "them") ||
          !Number.isSafeInteger(e.seg) || e.seg < 0 ||
          typeof e.text !== "string" || e.text.length > 8192) return
      if (e.track === "me") speakers = true
      const stream = e.side === "source" ? source : target
      stream.put(e)
    } else if (e.type === "session.started" || e.type === "config") {
      config = Data.settings(e)
      if (e.mic === true) speakers = true
    } else if (e.type === "insight" && typeof e.text === "string" && e.text.length <= 4096) {
      if (notes.count >= 200) notes.remove(0)
      notes.append({words: e.text})
    }
  }
}

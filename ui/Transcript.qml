import QtQuick
import qs.Commons as Commons
import "Data.js" as Data

QtObject {
  id: book

  // At two turns per second on *each* track this still fits two hours per
  // language. Keep the two streams independent, including during reconfigure.
  component Stream: ListModel {
    property int units: 0
    property int epoch: 0
    property bool truncated: false
    signal shifted(int from, int to)
    signal trimmed(int amount)
    signal withdrawn(int row)
    property int revision: 0
    property var pending: new Map()

    function reset() {
      clear()
      pending.clear()
      units = 0
      truncated = false
      epoch++
    }

    // Find the spoken position excluding the row being revised. Check the
    // tail first, since most turns still arrive in chronological order.
    function position(start, seg, current) {
      let lo = 0, hi = current < 0 ? count : count - 1
      let mid = hi - 1
      while (lo < hi) {
        const row = get(current >= 0 && mid >= current ? mid + 1 : mid)
        if (row.start < start || (row.start === start && row.seg < seg)) lo = mid + 1
        else hi = mid
        mid = Math.floor((lo + hi) / 2)
      }
      return lo
    }

    function put(e) {
      const finalText = e.type === "segment"
      const current = pending.has(e.seg) ? pending.get(e.seg) : -1
      if (!finalText && !e.text) {
        if (current < 0) return
        units -= get(current).words.length
        pending.delete(e.seg)
        remove(current)
        pending.forEach((i, seg) => {
          if (i > current) pending.set(seg, i - 1)
        })
        withdrawn(current)
        revision++
        return
      }
      if (current < 0 && !finalText && pending.size >= 32) return
      // A turn can arrive after its answer. Its audio time, never the
      // arrival time of a revision, determines its place in the conversation.
      const previous = current >= 0 ? get(current).start : -1
      const start = Data.startOf(e, current >= 0 ? previous : e.t)
      const index = start === previous ? current : position(start, e.seg, current)
      if (current >= 0) {
        units -= get(current).words.length
        setProperty(current, "words", e.text)
        if (finalText) {
          setProperty(current, "partial", false)
          pending.delete(e.seg)
        }
        if (start !== previous) setProperty(current, "start", start)
        if (current !== index) move(current, index, 1)
      } else {
        insert(index, {words: e.text, track: e.track, partial: !finalText, start, seg: e.seg})
      }
      if (index !== current && (current >= 0 || index < count - 1)) {
        pending.forEach((i, seg) => pending.set(seg, Data.shifted(i, current, index)))
        shifted(current, index)
      }
      if (!finalText) pending.set(e.seg, index)
      units += e.text.length
      if (units > 4194304 || count > 32000) {
        let n = 0
        while (units > 4000000 || count - n > 31000) units -= get(n++).words.length
        remove(0, n)
        pending.forEach((i, seg) => {
          if (i < n) pending.delete(seg)
          else pending.set(seg, i - n)
        })
        truncated = true
        trimmed(n)
      }
      revision++
    }
  }

  readonly property Stream source: Stream {}
  readonly property Stream target: Stream {}
  readonly property ListModel notes: ListModel {}
  property bool audio: false
  property var identities: ({})
  readonly property bool identified: !!identities.segments
  readonly property bool labels: speakers || identified
  property bool speakers: false
  property bool incomplete: false
  property bool saved: true
  property bool audioFailed: false
  property bool textFailed: false
  property bool dismissed: false
  readonly property string storageWarning: {
    if (dismissed) return ""
    if (audioFailed && textFailed) return "both-not-saved"
    if (audioFailed) return "audio-not-saved"
    if (textFailed) return "transcript-not-saved"
    return !saved && (audio || source.count || target.count) ? "unsaved" : ""
  }
  property var config: ({})

  function applyNames(value) {
    if (value && value.v === 1 && value.segments && typeof value.segments === "object" &&
        value.names && typeof value.names === "object") identities = value
  }

  function number(track, seg) {
    if (!identified || track !== "them") return 0
    const n = identities.segments[seg]
    return Number.isSafeInteger(n) && n > 0 ? n : 0
  }

  function name(n) {
    const text = identified && identities.names[n]
    return typeof text === "string" ? text.slice(0, 256) : ""
  }

  function label(track, seg, tr) {
    const n = number(track, seg)
    if (!n) return tr.t(track)
    return name(n) || tr.t("speaker").arg(Commons.I18n.formatNumber(n))
  }

  function line(track, seg, words, tr) {
    const who = label(track, seg, tr)
    return tr.t("speakerLine").replace(/%[12]/g, k => k === "%1" ? who : words)
  }

  function reset() {
    source.reset()
    target.reset()
    notes.clear()
    audio = false
    identities = ({})
    speakers = false
    incomplete = false
    saved = true
    audioFailed = false
    textFailed = false
    dismissed = false
    config = ({})
  }

  function accept(e) {
    if (e.type === "segment" || e.type === "partial") {
      if (!Data.segment(e)) return
      if (e.track === "me" && e.text) speakers = true
      const stream = e.side === "source" ? source : target
      stream.put(e)
    } else if (e.type === "session.started" || e.type === "config") {
      config = Data.settings(e)
      if (e.mic === true) speakers = true
    } else if (e.type === "audio" && e.track === "them") {
      audio = true
    } else if (e.type === "error" && (e.code === "missed" || e.code === "overloaded")) {
      incomplete = true
    } else if (e.type === "error" && (e.code === "audio-not-saved" || e.code === "transcript-not-saved")) {
      if (e.code === "audio-not-saved") audioFailed = true
      else textFailed = true
      dismissed = false
      saved = false
    } else if (e.type === "session.ended") {
      if (e.saved === false) saved = false
      if (e.complete === false) incomplete = true
    } else if (e.type === "insight" && typeof e.text === "string" && e.text.length <= 4096) {
      if (notes.count >= 200) notes.remove(0)
      notes.append({words: e.text})
    }
  }
}

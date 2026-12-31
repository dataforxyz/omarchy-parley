.pragma library

const icons = {idle: "󰨖", listening: "󰋋", recording: "󰑊", paused: "󰏤", error: "󰀪", reconnecting: "󰑓"}
const openaiKeys = "https://platform.openai.com/api-keys"

const defaults = {
  engine: "openai-live", mode: "translate", source: "auto", target: "en",
  mic: false, insights: false, textSize: 16, split: 0.5, showSource: true,
  showTarget: true, layout: "auto", saveAudio: false, setupDone: false
}

function validId(id) {
  return typeof id === "string" && id.length <= 40 && /^\d{4}-\d{2}-\d{2}_\d{6}(-\d+)?$/.test(id)
}

function code(value) {
  return typeof value === "string" && /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,48}$/.test(value)
}

function settings(values) {
  const out = Object.assign({}, defaults)
  for (let name in defaults) {
    const v = values[name]
    if (typeof v !== typeof defaults[name]) continue
    if (typeof v === "string" && !code(v)) continue
    if (name === "mode" && !["translate", "transcribe"].includes(v)) continue
    if (name === "layout" && !["auto", "rows", "columns"].includes(v)) continue
    if (name === "textSize" && !(Number.isInteger(v) && v >= 10 && v <= 40)) continue
    if (name === "split" && !(v >= 0.15 && v <= 0.85)) continue
    out[name] = v
  }
  if (!out.showSource && !out.showTarget) out.showSource = true
  return out
}

function engines(values) {
  if (!Array.isArray(values)) return []
  const out = []
  for (let item of values.slice(0, 64)) {
    if (!item || !code(item.id) || typeof item.label !== "string" ||
        !(item.provider == null || code(item.provider)) ||
        !Array.isArray(item.modes) || !Array.isArray(item.sources) || !Array.isArray(item.targets)) continue
    const sources = item.sources.slice(0, 1024).filter(code)
    const targets = item.targets.slice(0, 1024).filter(code)
    const modes = ["translate", "transcribe"].filter(m => item.modes.includes(m))
    if (!sources.length || !modes.length) continue
    out.push({id: item.id, label: item.label.slice(0, 80), provider: item.provider,
              leaves: item.leaves_computer !== false, key: item.key, cost: item.cost_per_hour || {},
              available: item.available, sources, targets, modes,
              sourceModes: Array.isArray(item.source_modes) ? modes.filter(m => item.source_modes.includes(m)) : modes})
  }
  return out
}

// Widget labels and tooltips can wind up in an AutoText surface owned by the host.
function neutral(text) {
  return String(text || "").replace(/</g, "‹").replace(/>/g, "›")
}

function validEvent(e) {
  return !!e && e.v === 1 && typeof e.type === "string" &&
      Number.isFinite(e.t) && e.t > 0 && e.t < 32503680000
}

function errorCode(value) {
  return ["no-key", "bad-key", "no-credit", "rate-limited", "network", "no-audio-device",
          "engine-refused", "translation-refused", "translation-access", "not-set-up", "unsupported-language", "already-running",
          "insights-off"].includes(value) ? value : "internal"
}

function segment(e) {
  return (e.side === "source" || e.side === "target") &&
      (e.track === "me" || e.track === "them") &&
      Number.isSafeInteger(e.seg) && e.seg >= 0 &&
      typeof e.text === "string" && e.text.length <= 8192
}

function startOf(e, fallback = e.t) {
  return Number.isFinite(e.start) && e.start >= 0 && e.start < 32503680000 ? e.start : fallback
}

function compare(a, b) {
  return startOf(a) - startOf(b) || a.seg - b.seg
}

// Map both selection endpoints and unfinished paragraphs through a row edit.
function shifted(index, from, to) {
  if (index === from && from >= 0) return to
  if (from >= 0 && index > from) index--
  if (index >= to) index++
  return index
}

import QtQuick
import QtQuick.Layouts
import qs.Commons

GridLayout {
  id: row
  required property var desk
  signal replace()
  readonly property var tr: desk.tr
  readonly property var settings: desk.settings
  readonly property bool narrow: width < Style.space(420)
  columns: narrow ? 2 : 3
  Layout.fillWidth: true
  Layout.minimumWidth: 0
  onVisibleChanged: check.reset()
  function focusCheck() { if (visible) button.forceActiveFocus() }

  Job {
    id: check
    service: row.desk.service
    readonly property var selection: [row.settings.engine, row.settings.mode, row.settings.source, row.settings.target]
    property string result: ""
    readonly property string choice: selection.join(" ")
    onChoiceChanged: reset()
    function reset() {
      cancel()
      result = ""
    }
    onFinished: ok => {
      if (cancelled) return
      const code = ok ? completed.result : error
      const allowed = ok ? ["accepted", "models"] : ["bad-key", "no-key", "keyring", "network",
          "no-credit", "rate-limited", "engine-refused", "unsupported-language"]
      result = allowed.includes(code) ? code : "failed"
    }
  }

  Paragraph {
    id: status
    Layout.columnSpan: row.narrow ? 2 : 1
    Layout.minimumWidth: 0
    readonly property bool success: ["accepted", "models"].includes(check.result)
    color: check.running || success ? row.desk.accent : check.result ? row.desk.urgent : row.desk.ink
    onTextChanged: if (check.result && !check.running && visible) Accessible.announce(status.text, Accessible.Polite)
    text: {
      if (check.running) return row.tr.t("key.checking").arg(row.desk.provider(row.desk.engine))
      if (!check.result) return row.tr.t("keyStored")
      if (check.result === "accepted") return row.tr.t("key." + row.settings.mode)
      if (check.result === "engine-refused" && row.settings.engine === "openai-phrases")
        return row.tr.t("key.modelAccess")
      const shared = ["no-credit", "rate-limited", "engine-refused", "unsupported-language"]
      return row.tr.t((shared.includes(check.result) ? "error." : "key.") + check.result)
    }
  }
  Tool {
    id: button
    Layout.fillWidth: row.narrow
    label: row.tr.t(check.running ? "cancel" : "key.check")
    Accessible.description: status.text
    bordered: true
    active: check.running
    enabled: !row.desk.service.busy
    onClicked: {
      if (check.running) check.reset()
      else {
        check.result = ""
        check.start(["key", "check"].concat(check.selection))
      }
    }
  }
  Tool {
    Layout.fillWidth: row.narrow
    label: row.tr.t("replace")
    onClicked: row.replace()
  }
}

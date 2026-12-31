import QtQuick
import QtQuick.Layouts
import qs.Commons
import "Data.js" as Data

ColumnLayout {
  id: row
  required property var desk
  signal replace()
  readonly property var tr: desk.tr
  readonly property var settings: desk.settings
  readonly property bool narrow: width < Style.space(420)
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
    function run(extra = []) {
      result = ""
      start(["key", "check"].concat(selection, extra))
    }
    function reset() {
      cancel()
      result = ""
    }
    onFinished: ok => {
      if (cancelled) return
      const code = ok ? completed.result : error
      const allowed = ok ? ["accepted", "models", "translated"] : ["bad-key", "no-key", "keyring", "network",
          "translation-access", "translation-refused",
          "no-credit", "rate-limited", "engine-refused", "unsupported-language"]
      result = allowed.includes(code) ? code : "failed"
      if (service.translationProblem && (result === "translated" || result.startsWith("translation-"))) service.problem = ""
    }
  }

  GridLayout {
    columns: row.narrow ? 2 : 3
    Layout.fillWidth: true
    RowLayout {
      Layout.columnSpan: row.narrow ? 2 : 1
      Layout.fillWidth: true
      Paragraph {
        id: status
        Layout.minimumWidth: 0
        readonly property bool success: ["accepted", "models", "translated"].includes(check.result)
        color: check.running || success ? row.desk.accent : check.result ? row.desk.urgent : row.desk.ink
        onTextChanged: if (check.result && !check.running && visible) Accessible.announce(status.text, Accessible.Polite)
        text: {
          if (check.running) return row.tr.t("key.checking").arg(row.desk.provider(row.desk.engine))
          if (!check.result) return row.tr.t("keyStored")
          if (check.result === "accepted") return row.tr.t("key." + row.settings.mode)
          if (check.result === "engine-refused" && row.settings.engine === "openai-phrases")
            return row.tr.t("key.modelAccess")
          const shared = ["no-credit", "rate-limited", "engine-refused", "unsupported-language", "translation-access", "translation-refused"]
          return row.tr.t((shared.includes(check.result) ? "error." : "key.") + check.result)
        }
      }
      Tool {
        visible: check.result === "translation-access"
        hint: row.tr.t("key.permissions")
        iconText: "󰏌"
        onClicked: Qt.openUrlExternally(Data.openaiKeys)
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
      onClicked: check.running ? check.reset() : check.run()
    }
    Tool {
      Layout.fillWidth: row.narrow
      label: row.tr.t("replace")
      onClicked: row.replace()
    }
  }
  GridLayout {
    visible: row.settings.engine === "openai-phrases" && row.settings.mode === "translate"
    columns: row.narrow ? 1 : 2
    Layout.fillWidth: true
    Paragraph {
      id: sample
      text: row.tr.t("key.sample")
      font.pixelSize: Style.font.bodySmall
    }
    Tool {
      Layout.fillWidth: row.narrow
      label: row.tr.t("key.try")
      Accessible.description: sample.text
      enabled: button.enabled && !check.running
      bordered: true
      onClicked: {
        row.focusCheck()
        check.run(["--test-translation"])
      }
    }
  }
}

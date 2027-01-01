import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui
import "Data.js" as Data

TabbedPopup {
  id: prefs
  readonly property var bar: service.barSettings
  readonly property var settings: service.settings
  readonly property bool narrow: width < Style.space(380)
  titles: ["settings", "testAudio", "closeSettings"]
  icons: narrow ? [] : ["󰒓", "󰕾"]
  preferredWidth: 510
  padding: Style.space(shortForm || narrow ? 6 : 16)
  view: form
  onOpened: service.audioCheck.results = {}
  onSecondTabChanged: {
    form.contentY = 0
    if (!secondTab) service.audioCheck.cancel()
  }

  component Option: Ui.Toggle {
    property bool nested: false
    readonly property string hint: label
    visible: !nested || prefs.bar.shown
    Layout.leftMargin: nested ? Style.space(16) : 0
    Layout.fillWidth: true
    implicitHeight: Style.space(prefs.shortForm ? 29 : 38)
    opacity: enabled ? 1 : 0.55
    titleSize: prefs.narrow ? Style.font.caption : Style.font.body
    Accessible.role: Accessible.CheckBox
    Accessible.name: label
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.onPressAction: if (enabled) clicked()
    Accessible.onToggleAction: Accessible.pressAction()
  }

  Form {
    id: form
    Layout.fillWidth: true
    Layout.fillHeight: true
    Layout.minimumHeight: 0
    Layout.preferredHeight: contentHeight
    contentHeight: prefs.secondTab ? tests.implicitHeight : general.implicitHeight
    // Reserve the scrollbar space even when the last line just fits. Changing
    // the width based on wrapped text can make the layout resize forever.
    readonly property real pageWidth: width - Style.space(12)
    ColumnLayout {
      id: general
      width: form.pageWidth
      x: form.scrollBar.mirrored ? form.width - width : 0
      visible: !prefs.secondTab
      spacing: prefs.gap
      Option {
        label: prefs.tr.t("bar.show")
        enabled: !!prefs.bar.entry
        checked: prefs.bar.shown
        onClicked: prefs.bar.change({showIcon: !checked})
      }
      Option {
        nested: true
        label: prefs.tr.t("bar.onlyActive")
        Accessible.description: prefs.tr.t("bar.activeHint")
        checked: prefs.bar.onlyWhileActive
        onClicked: prefs.bar.change({onlyWhileActive: !checked})
      }
      Paragraph {
        visible: prefs.bar.shown && prefs.bar.onlyWhileActive
        Layout.leftMargin: Style.space(16)
        text: prefs.tr.t("bar.activeHint")
        font.pixelSize: Style.font.bodySmall
      }
      Option {
        nested: true
        label: prefs.tr.t("bar.colors")
        checked: prefs.bar.colored
        onClicked: prefs.bar.change({statusColors: !checked})
      }
      RowLayout {
        visible: prefs.bar.shown
        Layout.fillWidth: true
        Layout.leftMargin: Style.space(8)
        Repeater {
          model: prefs.bar.onlyWhileActive ? ["listening", "recording"] : ["idle", "listening", "recording"]
          GridLayout {
            id: preview
            required property string modelData
            columns: prefs.narrow ? 1 : 2
            rowSpacing: 0
            Layout.fillWidth: true
            Label {
              Layout.alignment: Qt.AlignHCenter
              text: Data.icons[preview.modelData]
              color: prefs.bar.colorFor(preview.modelData, prefs.desk.ink, Commons.Color.background)
              Accessible.ignored: true
              font.pixelSize: Style.font.icon
            }
            Paragraph {
              text: prefs.tr.t(preview.modelData === "recording" ? "bar.recording" : "state." + preview.modelData)
              horizontalAlignment: prefs.narrow ? Text.AlignHCenter : Text.AlignLeft
              font.pixelSize: prefs.narrow ? Style.font.caption : Style.font.bodySmall
            }
          }
        }
      }
      Paragraph {
        visible: prefs.bar.failed || (!prefs.bar.shown && !prefs.bar.onlyWhileActive)
        text: prefs.tr.t(prefs.bar.failed ? "error.save" : prefs.bar.entry ? "bar.restore" : "bar.add")
      }
      Tool {
        visible: !!prefs.bar.entry && (!prefs.bar.shown || prefs.bar.onlyWhileActive)
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        iconText: prefs.service.notice === "copied" ? "󰄬" : "󰆏"
        readonly property string action: prefs.tr.t(prefs.bar.onlyWhileActive ? "bar.open" : "bar.copy")
        readonly property string command: prefs.bar.onlyWhileActive ? "omarchy-shell shell summon dataforxyz.parley '{}'" :
            "omarchy bar set dataforxyz.parley showIcon true --json"
        label: prefs.narrow || prefs.bar.onlyWhileActive ? action : command
        hint: prefs.service.notice === "copied" ? prefs.tr.t("copied") : action
        fontSize: Style.font.bodySmall
        bordered: true
        onClicked: prefs.service.copy(command)
      }
      Rule { Layout.fillWidth: true }
      RowLayout {
        Paragraph { text: prefs.tr.t("textSize") }
        ZoomButton { desk: prefs.desk; step: -1; bordered: true }
        Label {
          text: Commons.I18n.formatNumber(prefs.settings.textSize)
          horizontalAlignment: Text.AlignHCenter
          Layout.preferredWidth: Style.space(36)
        }
        ZoomButton { desk: prefs.desk; step: 1; bordered: true }
      }
      GridLayout {
        columns: prefs.narrow ? 1 : 2
        Paragraph { text: prefs.tr.t("paneLayout") }
        Tool {
          iconText: "󰅀"
          bordered: true
          Layout.fillWidth: prefs.narrow
          label: prefs.tr.t("layout." + prefs.settings.layout)
          hint: prefs.tr.t("choose.layout").arg(label)
          onClicked: prefs.desk.pick(this, "layout")
        }
      }
      RowLayout {
        visible: !prefs.desk.setup && !prefs.service.busy
        Paragraph { text: prefs.tr.t("setupOptions") }
        Tool {
          label: prefs.tr.t("setup")
          bordered: true
          onClicked: {
            prefs.close()
            prefs.desk.goLive()
            prefs.desk.setup = true
          }
        }
      }
      Rule { Layout.fillWidth: true }
      Paragraph {
        text: prefs.tr.t("support.privacy")
        font.pixelSize: Style.font.bodySmall
      }
      Flow {
        Layout.fillWidth: true
        spacing: Style.space(6)
        Repeater {
          model: [["GitHub", ""], [prefs.tr.t("support.issues"), "/issues"],
                  [prefs.tr.t("support.report"), "/issues/new"]]
          Tool {
            required property var modelData
            label: modelData[0]
            hint: "https://github.com/dataforxyz/omarchy-parley" + modelData[1]
            Accessible.name: label
            Accessible.description: hint
            iconText: "󰏌"
            bordered: true
            onClicked: Qt.openUrlExternally(hint)
          }
        }
      }
    }
    AudioTests {
      id: tests
      visible: prefs.secondTab
      width: form.pageWidth
      x: general.x
      dialog: prefs
    }
  }
}

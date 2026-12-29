import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui
import "Data.js" as Data

Popup {
  id: prefs
  readonly property var bar: service.barSettings
  readonly property var settings: service.settings
  readonly property bool shortForm: room < Style.space(350)
  readonly property bool narrow: width < Style.space(380)
  readonly property int gap: Style.space(shortForm ? 3 : 12)
  preferredWidth: 510
  padding: Style.space(shortForm || narrow ? 6 : 16)
  height: Math.min(room, contentItem.implicitHeight + 2 * padding)
  onOpened: {
    service.audioCheck.results = {}
    tabs.focusTab()
  }
  onClosed: {
    service.audioCheck.cancel()
    tabs.second = false
  }

  component Option: Ui.Toggle {
    readonly property string hint: label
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

  contentItem: ColumnLayout {
    spacing: prefs.gap
    LayoutMirroring.enabled: Commons.I18n.rightToLeft
    LayoutMirroring.childrenInherit: true
    // The tabs keep focus when recording disables all the audio tests.
    Keys.onPressed: event => {
      if (event.modifiers) return
      if (event.key === Qt.Key_PageDown) form.scrollBar.increase()
      else if (event.key === Qt.Key_PageUp) form.scrollBar.decrease()
      else return
      event.accepted = true
    }
    PopupTabs {
      id: tabs
      popup: prefs
      titles: ["settings", "testAudio", "closeSettings"]
      icons: prefs.narrow ? [] : ["󰒓", "󰕾"]
      onSecondChanged: {
        form.contentY = 0
        if (!second) prefs.service.audioCheck.cancel()
      }
    }
    Rule { Layout.fillWidth: true }
    Form {
      id: form
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.minimumHeight: 0
      Layout.preferredHeight: contentHeight
      contentHeight: tabs.second ? tests.implicitHeight : general.implicitHeight
      ColumnLayout {
        id: general
        visible: !tabs.second
        width: form.width - (form.contentHeight > form.height ? Style.space(12) : 0)
        spacing: prefs.gap
        Option {
          label: prefs.tr.t("bar.show")
          enabled: !!prefs.bar.entry
          checked: prefs.bar.shown
          onClicked: prefs.bar.change({showIcon: !checked})
        }
        Option {
          visible: prefs.bar.shown
          label: prefs.tr.t("bar.colors")
          checked: prefs.bar.colored
          onClicked: prefs.bar.change({statusColors: !checked})
        }
        RowLayout {
          visible: prefs.bar.shown
          Layout.fillWidth: true
          Layout.leftMargin: Style.space(8)
          Repeater {
            model: ["idle", "listening", "recording"]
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
              Label {
                text: prefs.tr.t(preview.modelData === "recording" ? "bar.recording" : "state." + preview.modelData)
                horizontalAlignment: prefs.narrow ? Text.AlignHCenter : Text.AlignLeft
                wrapMode: Text.Wrap
                font.pixelSize: prefs.narrow ? Style.font.caption : Style.font.bodySmall
                Layout.fillWidth: true
              }
            }
          }
        }
        Label {
          visible: !prefs.bar.shown || prefs.bar.failed
          Layout.fillWidth: true
          wrapMode: Text.Wrap
          text: prefs.tr.t(prefs.bar.failed ? "error.save" : prefs.bar.entry ? "bar.restore" : "bar.add")
        }
        Tool {
          visible: !prefs.bar.shown && !!prefs.bar.entry
          Layout.fillWidth: true
          Layout.minimumWidth: 0
          iconText: prefs.service.notice === "copied" ? "󰄬" : "󰆏"
          readonly property string command: "omarchy bar set dataforxyz.parley showIcon true --json"
          label: prefs.narrow ? prefs.tr.t("bar.copy") : command
          hint: prefs.tr.t(prefs.service.notice === "copied" ? "copied" : "bar.copy")
          fontSize: Style.font.bodySmall
          bordered: true
          onClicked: prefs.service.copy(command)
        }
        Rule { Layout.fillWidth: true }
        RowLayout {
          Label { text: prefs.tr.t("textSize"); Layout.fillWidth: true; wrapMode: Text.Wrap }
          Tool {
            label: "A−"
            hint: prefs.tr.t("smaller")
            bordered: true
            enabled: prefs.settings.textSize > 10
            onClicked: prefs.service.change({textSize: prefs.settings.textSize - 1})
          }
          Label {
            text: Commons.I18n.formatNumber(prefs.settings.textSize)
            horizontalAlignment: Text.AlignHCenter
            Layout.preferredWidth: Style.space(36)
          }
          Tool {
            label: "A+"
            hint: prefs.tr.t("larger")
            bordered: true
            enabled: prefs.settings.textSize < 40
            onClicked: prefs.service.change({textSize: prefs.settings.textSize + 1})
          }
        }
        RowLayout {
          Label { text: prefs.tr.t("paneLayout"); Layout.fillWidth: true; wrapMode: Text.Wrap }
          Tool {
            iconText: "󰅀"
            bordered: true
            Layout.maximumWidth: general.width - Style.space(72)
            label: prefs.tr.t("layout." + prefs.settings.layout)
            hint: prefs.tr.t("choose.layout").arg(label)
            onClicked: prefs.desk.pick(this, "layout")
          }
        }
        RowLayout {
          visible: !prefs.desk.setup && !prefs.service.busy
          Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: prefs.tr.t("setupOptions")
          }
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
      }
      AudioTests {
        id: tests
        visible: tabs.second
        width: general.width
        dialog: prefs
      }
    }
  }
}

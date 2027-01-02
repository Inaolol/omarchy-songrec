import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.Pipewire
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "OutputDevice.js" as OutputDevice

BarWidget {
  id: root
  moduleName: "inaolol.songrec"
  implicitWidth: root.vertical ? root.barSize : button.implicitWidth
  implicitHeight: root.vertical ? button.implicitHeight : root.barSize

  readonly property string pluginDir: decodeURIComponent(String(Qt.resolvedUrl(".")).replace(/^file:\/\//, "")).replace(/\/$/, "")
  readonly property bool isPrimary: {
    if (!root.bar || typeof root.bar.moduleWidgets !== "function") return true
    var peers = root.bar.moduleWidgets(root.moduleName)
    return !peers || peers.length === 0 || peers[0] === root
  }

  property bool popupOpen: false
  property bool listening: false
  property string listenSource: "speakers"
  property var currentTrack: null
  property var history: []
  property string errorMessage: ""
  property bool copied: false
  property bool _cancelled: false
  property string _pendingSource: ""

  readonly property var defaultSink: PulseAudio.defaultSink
  readonly property var defaultPort: PulseAudio.defaultPort
  readonly property string outputKind: {
    if (root.defaultSink && root.defaultSink.ready) {
      return OutputDevice.classifyOutput(root.defaultSink, root.defaultPort)
    }
    return OutputDevice.classifyOutput(root.defaultSink, root.defaultPort)
  }
  readonly property string outputIcon: OutputDevice.outputIconFor(root.outputKind)
  readonly property string outputLabel: root.outputKind === "bluetooth"
    ? strings.t("source.bluetooth")
    : (root.outputKind === "headphones"
      ? strings.t("source.headphones")
      : strings.t("source.speakers"))
  readonly property string outputTooltip: root.outputKind === "bluetooth"
    ? strings.t("tooltip.bluetooth")
    : (root.outputKind === "headphones"
      ? strings.t("tooltip.headphones")
      : strings.t("tooltip.speakers"))
  readonly property string outputListeningLabel: root.outputKind === "bluetooth"
    ? strings.t("status.listening.bluetooth")
    : (root.outputKind === "headphones"
      ? strings.t("status.listening.headphones")
      : strings.t("status.listening.speakers"))
  readonly property string outputListeningTooltip: root.outputKind === "bluetooth"
    ? strings.t("tooltip.listening.bluetooth")
    : (root.outputKind === "headphones"
      ? strings.t("tooltip.listening.headphones")
      : strings.t("tooltip.listening.speakers"))

  function close() {
    popupOpen = false
  }

  function toggleListen(source) {
    var targetSource = source === "mic" ? "mic" : "speakers"
    if (root.listening) {
      if (root.listenSource === targetSource) {
        cancelListening()
        return false
      }
      if (!recognizeProcess.running && !root._cancelled) {
        startListening(targetSource)
        return root.listening
      }
      root._pendingSource = targetSource
      root._cancelled = true
      root.listenSource = targetSource
      root.errorMessage = ""
      root.popupOpen = false
      if (recognizeProcess.running) recognizeProcess.running = false
      return true
    }
    if (root._cancelled) {
      if (root.pluginDir === "") return false
      root._pendingSource = targetSource
      root.listenSource = targetSource
      root.errorMessage = ""
      root.popupOpen = false
      root.listening = true
      return true
    }
    startListening(targetSource)
    return root.listening
  }

  function startListening(source) {
    if (root.pluginDir === "" || recognizeProcess.running) return
    root._cancelled = false
    root._pendingSource = ""
    root.listenSource = source === "mic" ? "mic" : "speakers"
    root.errorMessage = ""
    root.popupOpen = false
    root.listening = true
    recognizeProcess.command = [
      "python3",
      root.pluginDir + "/scripts/recognize.py",
      "--source",
      root.listenSource,
      "--timeout",
      "18"
    ]
    recognizeProcess.running = true
  }

  function cancelListening() {
    root._pendingSource = ""
    if (!recognizeProcess.running) {
      root.listening = false
      return
    }
    root._cancelled = true
    recognizeProcess.running = false
    root.listening = false
  }

  function openInYouTubeMusic(track) {
    if (!track || !track.youtubeMusicUrl) return
    var url = String(track.youtubeMusicUrl)
    if (url.indexOf("https://") !== 0) return
    Quickshell.execDetached(["omarchy-launch-webapp", url])
    root.popupOpen = false
  }

  function copyTrack(track) {
    if (!track || !track.title) return
    var text = track.artist ? (track.artist + " - " + track.title) : track.title
    Quickshell.execDetached(["wl-copy", "--", text])
    root.copied = true
    copiedTimer.restart()
  }

  function loadHistory() {
    if (root.pluginDir === "" || historyProcess.running) return
    historyProcess.command = ["python3", root.pluginDir + "/scripts/recognize.py", "--history"]
    historyProcess.running = true
  }

  Component.onCompleted: {
    if (root.isPrimary) loadHistory()
  }

  Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  PwObjectTracker {
    objects: root.defaultSink ? [root.defaultSink] : []
  }

  Timer {
    id: copiedTimer
    interval: 1500
    repeat: false
    onTriggered: root.copied = false
  }

  Process {
    id: recognizeProcess
    stdout: StdioCollector { id: recognizeStdout; waitForEnd: true }
    stderr: StdioCollector { waitForEnd: true }
    onExited: function(_exitCode) {
      var wasCancelled = root._cancelled
      var nextSource = root._pendingSource
      root._cancelled = false
      root._pendingSource = ""

      if (wasCancelled) {
        if (nextSource !== "") {
          root.startListening(nextSource)
          if (!recognizeProcess.running) root.listening = false
        } else {
          root.listening = false
        }
        return
      }

      root.listening = false

      try {
        var parsed = JSON.parse(recognizeStdout.text || "{}")
        if (parsed && parsed.ok && parsed.track) {
          root.currentTrack = parsed.track
          if (Array.isArray(parsed.history)) root.history = parsed.history
          root.errorMessage = ""
          root.popupOpen = true
          return
        }
        root.errorMessage = (parsed && parsed.error) ? String(parsed.error) : strings.t("error.no_match")
        root.popupOpen = true
      } catch (e) {
        root.errorMessage = strings.t("error.parse_output")
        root.popupOpen = true
      }
    }
  }

  Process {
    id: historyProcess
    stdout: StdioCollector { id: historyStdout; waitForEnd: true }
    stderr: StdioCollector { waitForEnd: true }
    onExited: function(_exitCode) {
      try {
        var parsed = JSON.parse(historyStdout.text || "{}")
        if (parsed && parsed.ok && Array.isArray(parsed.history)) {
          root.history = parsed.history
          if (!root.currentTrack && parsed.history.length > 0) {
            root.currentTrack = parsed.history[0]
          }
        }
      } catch (e) {}
    }
  }

  Loader {
    active: root.isPrimary
    sourceComponent: Item {
      IpcHandler {
        target: "inaolol.songrec"
        function listen(): string {
          return root.toggleListen("speakers") ? "listening" : "stopped"
        }
        function listenMic(): string {
          return root.toggleListen("mic") ? "listening" : "stopped"
        }
        function toggle(): string {
          root.popupOpen = !root.popupOpen
          return root.popupOpen ? "open" : "closed"
        }
        function state(): string {
          return root.listening ? ("listening:" + root.listenSource) : "idle"
        }
      }
    }
  }

  Loader {
    active: root.isPrimary
    sourceComponent: EdgeGlow {
      active: root.listening
      iconGlyph: root.listenSource === "mic" ? "󰍬" : root.outputIcon
      label: root.listenSource === "mic"
        ? strings.t("status.listening.mic")
        : root.outputListeningLabel
    }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.listening && root.listenSource === "mic" ? "󰍬" : "󰝚"
    active: root.listening
    tooltipText: root.listening
      ? (root.listenSource === "mic"
        ? strings.t("tooltip.listening.mic")
        : root.outputListeningTooltip)
      : strings.t("tooltip.idle")
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) {
        root.toggleListen("speakers")
      } else if (root.listening) {
        root.cancelListening()
      } else {
        root.popupOpen = !root.popupOpen
      }
    }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(332))
    contentHeight: popup.fittedContentHeight(column.implicitHeight)

    Column {
      id: column
      width: parent.width
      spacing: Style.space(10)

      // Header row with title + Speakers & Mic trigger buttons
      Row {
        id: headerRow
        width: parent.width
        spacing: Style.space(6)

        Text {
          id: titleText
          textFormat: Text.PlainText
          text: strings.t("title")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.subtitle
          font.bold: true
          anchors.verticalCenter: parent.verticalCenter
          width: Math.max(0, headerRow.width - sourceRow.implicitWidth - headerRow.spacing)
          elide: Text.ElideRight
        }

        Row {
          id: sourceRow
          spacing: Style.space(4)
          anchors.verticalCenter: parent.verticalCenter

          Button {
            iconText: root.outputIcon
            text: root.outputLabel
            tooltipText: root.outputTooltip
            bordered: true
            selected: root.listening && root.listenSource === "speakers"
            onClicked: root.toggleListen("speakers")
          }

          Button {
            iconText: "󰍬"
            tooltipText: strings.t("tooltip.mic")
            bordered: true
            selected: root.listening && root.listenSource === "mic"
            onClicked: root.toggleListen("mic")
          }
        }
      }

      // Error banner if recognition failed
      BorderSurface {
        visible: root.errorMessage !== ""
        width: parent.width
        height: errorText.implicitHeight + Style.space(12)
        radius: Style.cornerRadius
        color: Style.normalFillFor(Commons.Color.urgent, Commons.Color.urgent)
        borderSpec: Border.controlSpec("normal", Commons.Color.urgent, Commons.Color.urgent)

        Text {
          id: errorText
          textFormat: Text.PlainText
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.verticalCenter: parent.verticalCenter
          anchors.margins: Style.space(8)
          text: root.errorMessage
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
          wrapMode: Text.WordWrap
        }
      }

      // Current recognized song card
      BorderSurface {
        visible: root.currentTrack !== null
        width: parent.width
        height: trackCol.implicitHeight + Style.space(16)
        radius: Style.cornerRadius
        color: Style.normalFillFor(Commons.Color.popups.text, Commons.Color.accent)
        borderSpec: Border.controlSpec("normal", Commons.Color.popups.text, Commons.Color.accent)

        Column {
          id: trackCol
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.top: parent.top
          anchors.margins: Style.space(8)
          spacing: Style.space(8)

          Row {
            width: parent.width
            spacing: Style.space(10)

            BorderSurface {
              width: Style.space(60)
              height: Style.space(60)
              radius: Style.spacing.labelGap
              color: Style.normalFillFor(Commons.Color.popups.text, Commons.Color.accent)
              borderSpec: Border.controlSpec("normal", Commons.Color.popups.text, Commons.Color.accent)

              SizedImage {
                id: albumArt
                anchors.fill: parent
                anchors.margins: Style.space(2)
                crop: true
                cache: false
                url: popup.visible && root.currentTrack && root.currentTrack.coverUrl ? root.currentTrack.coverUrl : ""
                visible: String(url) !== ""
              }

              Text {
                textFormat: Text.PlainText
                anchors.centerIn: parent
                visible: albumArt.status !== Image.Ready
                text: "󰝚"
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.displayLarge
              }
            }

            Column {
              width: Math.max(0, parent.width - Style.space(70))
              anchors.verticalCenter: parent.verticalCenter
              spacing: Style.space(2)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.currentTrack ? (root.currentTrack.title || "") : ""
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.body
                font.bold: true
                elide: Text.ElideRight
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.currentTrack ? (root.currentTrack.artist || "") : ""
                color: Qt.darker(Commons.Color.popups.text, 1.3)
                font.family: Style.font.family
                font.pixelSize: Style.font.caption
                elide: Text.ElideRight
                visible: text !== ""
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.currentTrack ? (root.currentTrack.album || "") : ""
                color: Qt.darker(Commons.Color.popups.text, 1.55)
                font.family: Style.font.family
                font.pixelSize: Style.font.caption
                elide: Text.ElideRight
                visible: text !== ""
              }
            }
          }

          Row {
            width: parent.width
            spacing: Style.space(6)

            Button {
              iconText: "󰐊"
              text: strings.t("action.play")
              bordered: true
              selected: true
              onClicked: root.openInYouTubeMusic(root.currentTrack)
            }

            Button {
              iconText: "󰆏"
              text: root.copied ? strings.t("action.copied") : strings.t("action.copy")
              bordered: true
              onClicked: root.copyTrack(root.currentTrack)
            }
          }
        }
      }

      // Empty state when no track has been recognized yet
      Text {
        visible: root.currentTrack === null && root.errorMessage === ""
        width: parent.width
        textFormat: Text.PlainText
        text: strings.t("status.empty").arg(root.outputLabel)
        color: Qt.darker(Commons.Color.popups.text, 1.4)
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
      }

      // Recent history (skip index 0 if it's already shown as currentTrack)
      Column {
        visible: root.history.length > 1
        width: parent.width
        spacing: Style.space(4)

        Text {
          textFormat: Text.PlainText
          text: strings.t("section.recent")
          color: Qt.darker(Commons.Color.popups.text, 1.45)
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
          font.bold: true
        }

        Repeater {
          model: Math.min(4, Math.max(0, root.history.length - 1))

          delegate: Row {
            required property int index
            readonly property var item: root.history[index + 1]
            width: parent ? parent.width : 0
            spacing: Style.space(6)

            Text {
              textFormat: Text.PlainText
              text: item ? (item.title + (item.artist ? " · " + item.artist : "")) : ""
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.caption
              elide: Text.ElideRight
              anchors.verticalCenter: parent.verticalCenter
              width: Math.max(0, parent.width - playRecentBtn.implicitWidth - parent.spacing)
            }

            Button {
              id: playRecentBtn
              iconText: "󰐊"
              onClicked: root.openInYouTubeMusic(item)
            }
          }
        }
      }
    }
  }
}

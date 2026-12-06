import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

OverlayWindow {
  id: glowWindow

  property bool active: false
  property string label: ""
  property string iconGlyph: "󰝚"

  shown: active
  shownKeyboardFocus: WlrKeyboardFocus.None
  WlrLayershell.namespace: "omarchy-songrec-glow"
  // Visual-only click-through surface so the glow never blocks clicks.
  mask: Region {}

  readonly property color glowColor: Commons.Color.accent
  readonly property int edgeDepth: Style.space(42)

  Item {
    id: glowRoot
    anchors.fill: parent
    opacity: glowWindow.active ? 1 : 0

    Behavior on opacity {
      NumberAnimation {
        duration: Style.duration(glowWindow.active ? 220 : 140)
        easing.type: Easing.OutCubic
      }
    }

    property real pulse: 0.72

    SequentialAnimation on pulse {
      running: glowWindow.active && !Style.reduceMotion
      loops: Animation.Infinite
      NumberAnimation { to: 1.0; duration: 900; easing.type: Easing.InOutSine }
      NumberAnimation { to: 0.58; duration: 900; easing.type: Easing.InOutSine }
    }

    // Top edge glow
    Rectangle {
      anchors.top: parent.top
      anchors.left: parent.left
      anchors.right: parent.right
      height: glowWindow.edgeDepth
      gradient: Gradient {
        GradientStop { position: 0.0; color: Util.alpha(glowWindow.glowColor, 0.36 * glowRoot.pulse) }
        GradientStop { position: 0.45; color: Util.alpha(glowWindow.glowColor, 0.12 * glowRoot.pulse) }
        GradientStop { position: 1.0; color: "transparent" }
      }
    }

    // Bottom edge glow
    Rectangle {
      anchors.bottom: parent.bottom
      anchors.left: parent.left
      anchors.right: parent.right
      height: glowWindow.edgeDepth
      gradient: Gradient {
        GradientStop { position: 0.0; color: "transparent" }
        GradientStop { position: 0.55; color: Util.alpha(glowWindow.glowColor, 0.12 * glowRoot.pulse) }
        GradientStop { position: 1.0; color: Util.alpha(glowWindow.glowColor, 0.36 * glowRoot.pulse) }
      }
    }

    // Left edge glow
    Rectangle {
      anchors.top: parent.top
      anchors.bottom: parent.bottom
      anchors.left: parent.left
      width: glowWindow.edgeDepth
      gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0.0; color: Util.alpha(glowWindow.glowColor, 0.34 * glowRoot.pulse) }
        GradientStop { position: 0.45; color: Util.alpha(glowWindow.glowColor, 0.11 * glowRoot.pulse) }
        GradientStop { position: 1.0; color: "transparent" }
      }
    }

    // Right edge glow
    Rectangle {
      anchors.top: parent.top
      anchors.bottom: parent.bottom
      anchors.right: parent.right
      width: glowWindow.edgeDepth
      gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0.0; color: "transparent" }
        GradientStop { position: 0.55; color: Util.alpha(glowWindow.glowColor, 0.11 * glowRoot.pulse) }
        GradientStop { position: 1.0; color: Util.alpha(glowWindow.glowColor, 0.34 * glowRoot.pulse) }
      }
    }

    // Subtle crisp inner rim
    Rectangle {
      anchors.fill: parent
      color: "transparent"
      border.width: Math.max(2, Style.space(2))
      border.color: Util.alpha(glowWindow.glowColor, 0.55 * glowRoot.pulse)
    }

    // Floating listening pill near bottom center
    BorderSurface {
      id: pill
      anchors.horizontalCenter: parent.horizontalCenter
      anchors.bottom: parent.bottom
      anchors.bottomMargin: Style.space(48)
      width: pillRow.implicitWidth + Style.space(28)
      height: pillRow.implicitHeight + Style.space(16)
      radius: height / 2
      color: Util.alpha(Commons.Color.background, 0.94)
      borderSpec: Border.surfaceSpec("popups", "border", glowWindow.glowColor, Math.max(1, Style.space(2)))
      scale: glowWindow.active ? 1 : 0.96

      Behavior on scale {
        NumberAnimation {
          duration: Style.duration(180)
          easing.type: Easing.Bezier
          easing.bezierCurve: Style.easeOut
        }
      }

      Row {
        id: pillRow
        anchors.centerIn: parent
        spacing: Style.space(8)

        Rectangle {
          width: Style.space(8)
          height: Style.space(8)
          radius: width / 2
          anchors.verticalCenter: parent.verticalCenter
          color: glowWindow.glowColor
          opacity: glowRoot.pulse
        }

        Text {
          textFormat: Text.PlainText
          anchors.verticalCenter: parent.verticalCenter
          text: glowWindow.iconGlyph
          color: glowWindow.glowColor
          font.family: Style.font.family
          font.pixelSize: Style.font.body
        }

        Text {
          textFormat: Text.PlainText
          anchors.verticalCenter: parent.verticalCenter
          text: glowWindow.label
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.body
          font.bold: true
        }
      }
    }
  }
}

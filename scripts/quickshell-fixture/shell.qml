// Standalone Quickshell fixture for the desktop MCP.
//
// Run:
//   qs -p scripts/quickshell-fixture -d
//   qs ipc -p scripts/quickshell-fixture call desktoppmcp state
//
// Quickshell registers with AT-SPI but exposes no child widgets, so IPC or
// pointer/visual handling is required for its controls.

import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import QtQuick

ShellRoot {
    id: root
    property int clicks: 0
    property string status: "idle"

    PanelWindow {
        id: panel
        anchors.top: true
        anchors.left: true
        anchors.right: true
        implicitHeight: 90
        color: "#1e1e2e"
        WlrLayershell.namespace: "desktop-mcp-qs-test"
        WlrLayershell.layer: WlrLayer.Top

        Rectangle {
            id: target
            width: 180
            height: 60
            anchors.centerIn: parent
            radius: 8
            color: root.clicks % 2 === 0 ? "#4a90d9" : "#2ecc71"

            Text {
                anchors.centerIn: parent
                color: "white"
                font.bold: true
                text: "Quickshell target\n" + root.clicks
            }

            TapHandler {
                onTapped: {
                    root.clicks += 1
                    root.status = "pointer:" + root.clicks
                }
            }
        }
    }

    IpcHandler {
        target: "desktoppmcp"

        function click(): string {
            root.clicks += 1
            root.status = "ipc:" + root.clicks
            return root.status
        }

        function state(): string {
            return root.status + " clicks=" + root.clicks
        }
    }
}

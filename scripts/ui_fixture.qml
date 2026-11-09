// Qt Quick fixture for the desktop MCP.
//
// Run with accessibility forced on:
//   QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 QT_QUICK_CONTROLS_STYLE=Basic qml6 ui_fixture.qml
//
// The custom painted target is deliberately not a Qt control. It tests the
// boundary where AT-SPI has no semantic node and pointer/visual handling is
// required.

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    visible: true
    width: 700
    height: 680
    title: "desktop-mcp-qml-fixture"
    color: "#f4f4f4"

    property int canvasClicks: 0

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 10

        Text {
            text: "desktop-mcp QML fixture"
            font.pixelSize: 22
            font.bold: true
        }

        TextField {
            id: nameField
            Layout.fillWidth: true
            placeholderText: "Name"
            Accessible.name: "Name"
        }

        Button {
            text: "Submit"
            Layout.fillWidth: true
            Accessible.name: "Submit"
            onClicked: {
                status.text = "Submitted: " + nameField.text
                status.Accessible.name = status.text
            }
        }

        CheckBox {
            text: "Enable feature"
            Accessible.name: "Enable feature"
            onToggled: {
                status.text = "Check: " + checked
                status.Accessible.name = status.text
            }
        }

        ComboBox {
            id: mode
            Layout.fillWidth: true
            model: ["Alpha", "Beta", "Gamma"]
            Accessible.name: "Mode"
            onActivated: {
                status.text = "Mode: " + currentText
                status.Accessible.name = status.text
            }
        }

        Text { text: "Level" }

        Slider {
            id: level
            Layout.fillWidth: true
            from: 0
            to: 100
            stepSize: 1
            Accessible.name: "Level"
            onValueChanged: {
                levelText.text = "Level: " + Math.round(value)
                levelText.Accessible.name = levelText.text
            }
        }

        Text {
            id: levelText
            text: "Level: 0"
            Accessible.name: text
        }

        Rectangle {
            id: canvasTarget
            Layout.preferredWidth: 160
            Layout.preferredHeight: 80
            radius: 10
            color: root.canvasClicks % 2 === 0 ? "#4a90d9" : "#2ecc71"
            Accessible.name: "Canvas target"
            Accessible.role: Accessible.Button

            Text {
                anchors.centerIn: parent
                color: "white"
                font.bold: true
                text: "Click target\n" + root.canvasClicks
            }

            TapHandler {
                onTapped: {
                    root.canvasClicks += 1
                    status.text = "Canvas clicks: " + root.canvasClicks
                    status.Accessible.name = status.text
                }
            }
        }

        Text {
            id: status
            text: "Status: idle"
            Accessible.name: text
        }

        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            TextArea {
                readOnly: true
                Accessible.name: "Rows"
                text: {
                    let value = "";
                    for (let i = 0; i < 200; i++)
                        value += "row " + i + "\n";
                    return value;
                }
            }
        }

        Button {
            text: "Quit"
            Layout.fillWidth: true
            Accessible.name: "Quit"
            onClicked: Qt.quit()
        }
    }
}

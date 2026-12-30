import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import PhoneCam

Window {
    id: win
    width: 960; height: 720
    minimumWidth: 780; minimumHeight: 480
    visible: true
    title: "Phone Camera Follow"
    color: camera.colors.background

    readonly property color fg: camera.colors.foreground
    readonly property color accent: camera.colors.accent
    readonly property color muted: camera.colors.muted
    readonly property color surface: camera.colors.surface
    readonly property int corner: camera.radius

    component Chip: Rectangle {
        id: chip
        property string label
        property string key: ""
        property bool active: false
        signal clicked()
        implicitWidth: Math.max(42, row.implicitWidth + 28); implicitHeight: 42
        radius: Math.min(win.corner, height / 2)
        color: active ? win.accent : area.containsMouse ? Qt.lighter(win.surface, 1.35) : win.surface
        Row {
            id: row
            anchors.centerIn: parent; spacing: 8
            Text { text: chip.label; font.pixelSize: 13; font.weight: Font.DemiBold; color: chip.active ? win.color : win.fg }
            Text { visible: chip.key !== ""; text: chip.key; font.pixelSize: 11; color: chip.active ? win.color : win.muted; anchors.verticalCenter: parent.verticalCenter }
        }
        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: chip.clicked() }
    }

    ColumnLayout {
        anchors.fill: parent; spacing: 0
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true
            color: "black"
            Preview {
                id: preview
                anchors.fill: parent
                visible: camera.state === "live"
                Timer { interval: 33; running: true; repeat: true; onTriggered: preview.pull(camera) }
            }
            Column {
                anchors.centerIn: parent; spacing: 16
                width: Math.min(440, parent.width - 40)
                visible: camera.state !== "live"
                Text {
                    width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                    text: camera.state === "connecting" ? "Connecting to your phone…" : camera.message
                    color: "#eeeef0"; font.pixelSize: 15
                }
                Chip { anchors.horizontalCenter: parent.horizontalCenter; visible: camera.state === "error"; label: "Retry"; onClicked: camera.send("retry") }
            }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 4
            color: camera.state === "live" && camera.mode === "follow" ? win.accent : win.surface
        }
        ColumnLayout {
            Layout.fillWidth: true; Layout.margins: 16; spacing: 12
            RowLayout {
                Layout.alignment: Qt.AlignHCenter; spacing: 8
                Chip { label: "Follow me"; key: "F"; active: camera.mode === "follow"; onClicked: camera.send("follow") }
                Chip { label: "Freeze here"; key: "F"; active: camera.mode === "freeze"; onClicked: camera.send("freeze") }
                Chip { label: "Normal"; key: "N"; active: camera.mode === "normal"; onClicked: camera.send("normal") }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Chip { label: "Back camera"; active: camera.facing === "back"; onClicked: camera.send("back") }
                Chip { label: "Front camera"; key: "C"; active: camera.facing === "front"; onClicked: camera.send("front") }
                Text {
                    Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                    text: camera.state !== "live" ? "" : camera.message !== "" ? camera.message : camera.mode === "follow" && !camera.faceFound ? "Looking for you" : ""
                    color: win.muted; font.pixelSize: 12
                }
                Text { text: "Zoom"; color: win.muted; font.pixelSize: 12 }
                Chip { label: "−"; onClicked: camera.send("zoom-") }
                Text {
                    Layout.preferredWidth: 46; horizontalAlignment: Text.AlignHCenter
                    text: camera.zoom.toFixed(2) + "×"; color: win.fg; font.pixelSize: 13
                }
                Chip { label: "+"; onClicked: camera.send("zoom+") }
                Chip { label: "Auto"; key: "A"; visible: camera.mode !== "normal"; active: camera.auto; onClicked: camera.send("auto") }
                Chip { label: "Close shot"; key: "X"; active: camera.shot === "close"; onClicked: camera.send("close") }
                Chip { label: "Wide shot"; key: "W"; active: camera.shot === "wide"; onClicked: camera.send("wide") }
                Chip { label: "Comic zoom"; key: "Z"; active: camera.comic; onClicked: camera.send("comic") }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Chip { label: "1080p"; active: camera.quality === "1080p"; onClicked: camera.send("1080p") }
                Chip { label: "1080p light"; active: camera.quality === "1080p-light"; onClicked: camera.send("1080p-light") }
                Chip { label: "720p"; active: camera.quality === "720p"; onClicked: camera.send("720p") }
                Item { implicitWidth: 8 }
                Repeater {
                    model: [30, 24, 15]
                    Chip { required property int modelData; label: modelData + " fps"; active: camera.fps === modelData; onClicked: camera.send("fps:" + modelData) }
                }
                Item { Layout.fillWidth: true }
                Chip { label: "Grid"; key: "G"; active: camera.grid; onClicked: camera.send("grid") }
                Chip { label: "Phone screen"; key: "P"; active: camera.mirror; onClicked: camera.send("mirror") }
                Chip { label: "Notify on plug"; active: camera.notifyPlug; onClicked: camera.send("notify") }
            }
        }
    }

    Shortcut { sequences: ["F", "Space"]; onActivated: camera.send("toggle-freeze") }
    Shortcut { sequence: "N"; onActivated: camera.send("normal") }
    Shortcut { sequence: "P"; onActivated: camera.send("mirror") }
    Shortcut { sequence: "C"; onActivated: camera.send(camera.facing === "back" ? "front" : "back") }
    Shortcut { sequence: "A"; onActivated: camera.send("auto") }
    Shortcut { sequence: "G"; onActivated: camera.send("grid") }
    Shortcut { sequence: "X"; onActivated: camera.send("close") }
    Shortcut { sequence: "W"; onActivated: camera.send("wide") }
    Shortcut { sequence: "Z"; onActivated: camera.send("comic") }
    Shortcut { sequences: ["+", "="]; onActivated: camera.send("zoom+") }
    Shortcut { sequence: "-"; onActivated: camera.send("zoom-") }
    Shortcut { sequence: "Q"; onActivated: win.close() }
}

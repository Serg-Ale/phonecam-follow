import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import PhoneCam

Window {
    id: win
    width: 960; height: 660
    minimumWidth: 640; minimumHeight: 420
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
        property string key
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
                Timer { interval: 33; running: true; repeat: true; onTriggered: preview.pull(camera) }
            }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 4
            color: camera.following ? win.accent : win.surface
        }
        Item {
            Layout.fillWidth: true; implicitHeight: 92
            Column {
                anchors.left: parent.left; anchors.leftMargin: 22; anchors.verticalCenter: parent.verticalCenter
                spacing: 4
                Text {
                    text: !camera.following ? "Frozen" : camera.faceFound ? "Following" : "Looking for you"
                    color: win.fg; font.pixelSize: 14; font.weight: Font.DemiBold
                }
                Text { text: camera.size; color: win.muted; font.pixelSize: 12 }
            }
            Rectangle {
                id: shutter
                anchors.centerIn: parent
                width: 64; height: 64; radius: 32
                color: "transparent"; border.width: 3; border.color: win.fg
                Rectangle {
                    anchors.centerIn: parent
                    width: camera.following ? 50 : 22; height: width
                    radius: camera.following ? width / 2 : Math.min(5, win.corner)
                    color: win.accent
                    Behavior on width { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
                }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: camera.send("follow") }
            }
            Row {
                anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                Chip { label: "−"; key: ""; onClicked: camera.send("zoom-") }
                Text {
                    width: 46; horizontalAlignment: Text.AlignHCenter; anchors.verticalCenter: parent.verticalCenter
                    text: camera.zoom.toFixed(2) + "×"; color: win.fg; font.pixelSize: 13
                }
                Chip { label: "+"; key: ""; onClicked: camera.send("zoom+") }
                Chip { label: "Auto"; key: "A"; active: camera.auto; onClicked: camera.send("auto") }
            }
        }
    }

    Shortcut { sequences: ["F", "Space"]; onActivated: camera.send("follow") }
    Shortcut { sequence: "A"; onActivated: camera.send("auto") }
    Shortcut { sequences: ["+", "="]; onActivated: camera.send("zoom+") }
    Shortcut { sequence: "-"; onActivated: camera.send("zoom-") }
    Shortcut { sequence: "Q"; onActivated: win.close() }
}

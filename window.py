"""Themed control window. The camera runs in its own thread, so the UI never slows it."""

import signal
import threading
import time
from pathlib import Path

import cv2
from PySide6.QtCore import Property, QObject, QPointF, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPen
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem

import theme

PREVIEW = (960, 540)
PREVIEW_EVERY = 2  # the preview does not need every frame the camera sends


class Preview(QQuickPaintedItem):
    """Shows the latest frame, mirrored like a mirror, keeping its shape."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = QImage()
        self.grid, self.dot = False, None

    @Slot(QObject)
    def pull(self, controller):
        self.grid, self.dot = controller.camera.settings["grid"], controller.dot
        if controller.image is not None:
            self.image = controller.image
        self.update()

    def paint(self, painter):
        if self.image.isNull():
            return
        size = self.image.size().scaled(
            int(self.width()), int(self.height()), Qt.AspectRatioMode.KeepAspectRatio
        )
        x, y = (self.width() - size.width()) / 2, (self.height() - size.height()) / 2
        painter.setRenderHint(painter.RenderHint.SmoothPixmapTransform)
        painter.translate(x + size.width(), y)
        painter.scale(-1, 1)
        painter.drawImage(
            0,
            0,
            self.image.scaled(size, mode=Qt.TransformationMode.SmoothTransformation),
        )
        if self.grid:
            self.draw_grid(painter, size)

    def draw_grid(self, painter, size):
        """Thirds and a center cross, plus a dot on the face. Drawn over the image
        (painter is mirrored here), so none of it reaches the video."""
        w, h = size.width(), size.height()
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(255, 255, 255, 110), 1))
        for i in (1, 2):
            painter.drawLine(w * i // 3, 0, w * i // 3, h)
            painter.drawLine(0, h * i // 3, w, h * i // 3)
        painter.setPen(QPen(QColor(255, 255, 255, 190), 1))
        painter.drawLine(w // 2 - 8, h // 2, w // 2 + 8, h // 2)
        painter.drawLine(w // 2, h // 2 - 8, w // 2, h // 2 + 8)
        if self.dot:
            painter.setPen(QPen(QColor(0, 0, 0, 160), 2))
            painter.setBrush(QColor(255, 80, 80, 230))
            # The picture is mirrored, so the dot is too: mirrored painter, same x.
            painter.drawEllipse(QPointF(self.dot[0] * w, self.dot[1] * h), 6, 6)


class Controller(QObject):
    changed = Signal()
    themeChanged = Signal()

    def __init__(self, camera):
        super().__init__()
        self.camera = camera
        self.image = None
        self._colors = theme.load_colors()
        self._radius = theme.corner_radius()

    colors = Property("QVariantMap", lambda self: self._colors, notify=themeChanged)
    radius = Property(int, lambda self: self._radius, notify=themeChanged)
    mode = Property(str, lambda self: self.camera.mode, notify=changed)
    facing = Property(str, lambda self: self.camera.facing, notify=changed)
    state = Property(str, lambda self: self.camera.state, notify=changed)
    message = Property(str, lambda self: self.camera.message, notify=changed)
    auto = Property(bool, lambda self: self.camera.auto, notify=changed)
    comic = Property(bool, lambda self: self.camera.comic, notify=changed)
    shot = Property(str, lambda self: self.camera.shot, notify=changed)
    zoom = Property(float, lambda self: self.camera.zoom, notify=changed)
    quality = Property(
        str, lambda self: self.camera.settings["quality"], notify=changed
    )
    fps = Property(int, lambda self: self.camera.settings["fps"], notify=changed)
    mirror = Property(bool, lambda self: self.camera.settings["mirror"], notify=changed)
    notifyPlug = Property(
        bool, lambda self: self.camera.settings["notify"], notify=changed
    )
    faceFound = Property(
        bool, lambda self: self.camera.face is not None, notify=changed
    )

    @Property("QVariant", notify=changed)
    def dot(self):
        return self.camera.face_dot

    grid = Property(bool, lambda self: self.camera.settings["grid"], notify=changed)

    @Slot(str)
    def send(self, command):
        self.camera.commands.put(command)

    def reload_theme(self):
        colors, radius = theme.load_colors(), theme.corner_radius()
        if (colors, radius) != (self._colors, self._radius):
            self._colors, self._radius = colors, radius
            self.themeChanged.emit()


def run(camera, seconds=None):
    app = QGuiApplication([])
    app.setApplicationName("Phone Camera Follow")
    app.setDesktopFileName("phonecam-follow")
    qmlRegisterType(Preview, "PhoneCam", 1, 0, "Preview")
    controller = Controller(camera)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("camera", controller)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("Window.qml"))))
    if not engine.rootObjects():
        raise SystemExit("Could not open the window.")

    stop = threading.Event()

    def capture():
        shown = 0
        camera.connect()
        start = time.monotonic()
        while not stop.is_set():
            out = camera.step()
            if seconds and time.monotonic() - start >= seconds:
                stop.set()
            if out is None:
                continue
            shown += 1
            if shown % PREVIEW_EVERY:
                continue
            small = cv2.resize(out, PREVIEW, interpolation=cv2.INTER_LINEAR)
            controller.image = QImage(
                small.data,
                PREVIEW[0],
                PREVIEW[1],
                3 * PREVIEW[0],
                QImage.Format.Format_BGR888,
            ).copy()

    def refresh():
        if stop.is_set():
            app.quit()
        controller.changed.emit()

    worker = threading.Thread(target=capture)
    ui_timer, theme_timer = QTimer(), QTimer()
    ui_timer.timeout.connect(refresh)
    theme_timer.timeout.connect(controller.reload_theme)
    ui_timer.start(33)
    theme_timer.start(1000)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    worker.start()
    try:
        app.exec()
    finally:
        stop.set()
        worker.join(timeout=30)
        del engine

import cv2
import os
import uuid

from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QDialog
)
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtCore import QTimer, Qt


class CameraCaptureWindow(QDialog):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Capture Avatar Image")
        self.setFixedSize(700, 550)

        self.image_path = None

        self.video_label = QLabel("Starting Camera...")
        self.video_label.setFixedSize(640, 420)
        self.video_label.setAlignment(Qt.AlignCenter)

        cap_btn = QPushButton("Capture")
        cap_btn.clicked.connect(self.capture_image)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.close)

        row = QHBoxLayout()
        row.addWidget(cap_btn)
        row.addWidget(cancel_btn)

        layout = QVBoxLayout()
        layout.addWidget(self.video_label)
        layout.addLayout(row)
        self.setLayout(layout)

        # FIX: Fast Windows camera
        self.cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

        self.timer = QTimer()
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(30)

    def update_frame(self):
        ret, frame = self.cap.read()
        if not ret:
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        img = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)

        pix = QPixmap.fromImage(img).scaled(
            self.video_label.width(),
            self.video_label.height(),
            Qt.KeepAspectRatio
        )
        self.video_label.setPixmap(pix)

    def capture_image(self):
        ret, frame = self.cap.read()
        if not ret:
            return

        filename = f"avatar_{uuid.uuid4().hex}.png"
        path = os.path.join(os.getcwd(), filename)
        cv2.imwrite(path, frame)
        self.image_path = path

        self.close()

    def closeEvent(self, event):
        self.timer.stop()
        if self.cap.isOpened():
            self.cap.release()
        event.accept()

    def exec_and_get(self):
        self.exec()
        return self.image_path

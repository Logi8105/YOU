import sys
import threading
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QTextEdit, QLineEdit, QFileDialog,
    QListWidget, QListWidgetItem, QStackedWidget, QMessageBox,
    QSizePolicy
)
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtCore import Qt, QEvent

import you
from camera_capture import CameraCaptureWindow


# ============================================================
# Custom event for thread-safe UI updates
# ============================================================
class _LambdaEvent(QEvent):
    def __init__(self, fn):
        super().__init__(QEvent.User)
        self.fn = fn

    def execute(self):
        self.fn()


# ============================================================
# LIGHT THEME
# ============================================================
LIGHT_STYLE = """
* {
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 15px;
    color: #000000;
}
QMainWindow { background-color: #FFFFFF; }
QWidget { background-color: #FFFFFF; }
QPushButton {
    background-color: #E8E8E8;
    border: 1px solid #BFBFBF;
    padding: 10px;
    border-radius: 10px;
    font-weight: bold;
}
QPushButton:hover { background-color: #DCDCDC; }
QLineEdit, QTextEdit {
    background-color: #FFFFFF;
    border: 1px solid #BBBBBB;
    padding: 8px;
    border-radius: 8px;
}
QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #CCCCCC;
    border-radius: 8px;
}
QLabel {
    color: #000000;
    font-size: 16px;
}
"""


# ============================================================
# MAIN WINDOW
# ============================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("YOU AI — Talking Avatar Chat")
        self.setMinimumSize(900, 600)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.last_ai_message = ""
        self.ai_speaking_paused = False

        # SIDEBAR
        sidebar = QWidget()
        s_layout = QVBoxLayout()

        btn_chat_option = QPushButton("Chat Options")
        btn_history = QPushButton("History")
        btn_exit = QPushButton("Exit")

        s_layout.addWidget(btn_chat_option)
        s_layout.addWidget(btn_history)
        s_layout.addStretch()
        s_layout.addWidget(btn_exit)

        sidebar.setLayout(s_layout)
        sidebar.setFixedWidth(200)

        # MAIN STACKED PAGES
        self.pages = QStackedWidget()
        self.page_chat_option = self.build_chat_option_page()
        self.page_normal_chat = self.build_normal_chat_page()
        self.page_avatar_chat = self.build_avatar_chat_page()
        self.page_history = self.build_history_page()

        self.pages.addWidget(self.page_chat_option)
        self.pages.addWidget(self.page_normal_chat)
        self.pages.addWidget(self.page_avatar_chat)
        self.pages.addWidget(self.page_history)

        container = QWidget()
        layout = QHBoxLayout()
        layout.addWidget(sidebar)
        layout.addWidget(self.pages)
        container.setLayout(layout)
        self.setCentralWidget(container)

        btn_chat_option.clicked.connect(lambda: self.pages.setCurrentWidget(self.page_chat_option))
        btn_history.clicked.connect(lambda: self.pages.setCurrentWidget(self.page_history))
        btn_exit.clicked.connect(self.close)

    # ============================================================
    def customEvent(self, event):
        event.execute()

    # ============================================================
    # CHAT OPTION PAGE
    # ============================================================
    def build_chat_option_page(self):
        page = QWidget()
        layout = QVBoxLayout()

        normal_btn = QPushButton("Normal Chat")
        avatar_btn = QPushButton("Chat With Avatar")

        layout.addWidget(normal_btn)
        layout.addWidget(avatar_btn)
        layout.addStretch()

        normal_btn.clicked.connect(lambda: self.pages.setCurrentWidget(self.page_normal_chat))
        avatar_btn.clicked.connect(lambda: self.pages.setCurrentWidget(self.page_avatar_chat))

        page.setLayout(layout)
        return page

    # ============================================================
    # NORMAL CHAT PAGE
    # ============================================================
    def build_normal_chat_page(self):
        page = QWidget()
        layout = QVBoxLayout()

        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)

        input_row = QHBoxLayout()
        self.chat_input = QLineEdit()

        send_btn = QPushButton("Send")
        send_btn.clicked.connect(self.send_normal_chat)

        self.btn_mic = QPushButton("Mic")
        self.btn_mic.setCheckable(True)
        self.btn_mic.clicked.connect(self.toggle_mic)

        self.btn_pause = QPushButton("Pause")
        self.btn_pause.clicked.connect(self.pause_ai_audio)

        self.btn_ai_speak = QPushButton("Speak AI")
        self.btn_ai_speak.clicked.connect(self.ai_speak_last_message)

        input_row.addWidget(self.chat_input)
        input_row.addWidget(send_btn)
        input_row.addWidget(self.btn_mic)
        input_row.addWidget(self.btn_pause)
        input_row.addWidget(self.btn_ai_speak)

        layout.addWidget(self.chat_display)
        layout.addLayout(input_row)

        page.setLayout(layout)
        return page

    # ============================================================
    # NORMAL CHAT — BACKGROUND PROCESSOR
    # ============================================================
    def send_normal_chat(self):
        text = self.chat_input.text().strip()
        if not text:
            return

        self.chat_display.append(f"<b>You:</b> {text}")
        self.chat_input.clear()

        threading.Thread(
            target=self._process_normal_chat_bg, args=(text,), daemon=True
        ).start()

    def _process_normal_chat_bg(self, text):
        reply = you.ask_ai(text)

        def update():
            self.chat_display.append("<b>AI:</b>")
            for line in reply.split("\n"):
                self.chat_display.append(line)

            self.last_ai_message = reply
            you.save_chat_history(text, reply)

        QApplication.instance().postEvent(self, _LambdaEvent(update))

    # ============================================================
    # MIC FOR NORMAL CHAT
    # ============================================================
    def toggle_mic(self):
        if self.btn_mic.isChecked():
            you.mic_on()
            self.btn_mic.setText("Mic ON")
        else:
            audio = you.mic_off()
            user_text = you.stt_decode(audio)

            if user_text:
                self.chat_display.append(f"<b>You:</b> {user_text}")

            threading.Thread(
                target=self._process_normal_chat_bg,
                args=(user_text,), daemon=True
            ).start()

            self.btn_mic.setText("Mic")

    # ============================================================
    # PAUSE / RESUME AI SPEECH
    # ============================================================
    def pause_ai_audio(self):
        if not self.ai_speaking_paused:
            you.speak_pause()
            self.btn_pause.setText("Resume")
            self.ai_speaking_paused = True
        else:
            you.speak_resume()
            self.btn_pause.setText("Pause")
            self.ai_speaking_paused = False

    # ============================================================
    # SPEAK LAST MESSAGE
    # ============================================================
    def ai_speak_last_message(self):
        if self.last_ai_message:
            you.speak(self.last_ai_message)

    # ============================================================
    # AVATAR CHAT PAGE
    # ============================================================
    def build_avatar_chat_page(self):
        page = QWidget()
        layout = QVBoxLayout()

        self.avatar_label = QLabel("")
        self.avatar_label.setFixedSize(420, 380)
        self.avatar_label.setAlignment(Qt.AlignCenter)
        self.avatar_label.setStyleSheet("border: 2px solid black; background:#EEE;")
        layout.addWidget(self.avatar_label, alignment=Qt.AlignCenter)

        btn_row = QHBoxLayout()
        upload_btn = QPushButton("Upload Image")
        capture_btn = QPushButton("Capture New Image")

        upload_btn.clicked.connect(self.upload_avatar)
        capture_btn.clicked.connect(self.capture_avatar)

        btn_row.addWidget(upload_btn)
        btn_row.addWidget(capture_btn)
        layout.addLayout(btn_row)

        self.avatar_chat_display = QTextEdit()
        self.avatar_chat_display.setReadOnly(True)
        layout.addWidget(self.avatar_chat_display)

        input_row = QHBoxLayout()
        self.avatar_chat_input = QLineEdit()

        send_btn = QPushButton("Send")
        send_btn.clicked.connect(self.send_avatar_chat)

        mic_btn = QPushButton("Mic On/Off")
        mic_btn.clicked.connect(self.mic_avatar_chat)

        pause_btn = QPushButton("Pause")
        pause_btn.clicked.connect(lambda: you.mic_pause())

        input_row.addWidget(self.avatar_chat_input)
        input_row.addWidget(send_btn)
        input_row.addWidget(mic_btn)
        input_row.addWidget(pause_btn)

        layout.addLayout(input_row)

        you.connect_video_callback(self.update_avatar_frame)

        page.setLayout(layout)
        return page

    # ============================================================
    # AVATAR UPLOAD & CAPTURE FUNCTIONS (MISSING BEFORE)
    # ============================================================
    def upload_avatar(self):
        file, _ = QFileDialog.getOpenFileName(
            self,
            "Select Avatar Image",
            "",
            "Images (*.png *.jpg *.jpeg *.jfif)"
        )
        if not file:
            return

        you.did_stream.set_avatar_image(file)
        you.start_did_session_async()
        QMessageBox.information(self, "Avatar", "Avatar Updated Successfully!")

    def capture_avatar(self):
        cam = CameraCaptureWindow()
        img = cam.exec_and_get()

        if img:
            you.did_stream.set_avatar_image(img)
            you.start_did_session_async()
            QMessageBox.information(self, "Avatar", "Avatar Captured Successfully!")

    # ============================================================
    # AVATAR CHAT PROCESSOR
    # ============================================================
    def send_avatar_chat(self):
        text = self.avatar_chat_input.text().strip()
        if not text:
            return

        self.avatar_chat_input.clear()

        threading.Thread(
            target=self._process_avatar_chat_bg, args=(text,), daemon=True
        ).start()

    def _process_avatar_chat_bg(self, text):
        reply = you.ask_ai(text)

        def update():
            self.avatar_chat_display.append(f"<b>You:</b> {text}")
            self.avatar_chat_display.append("<b>AI:</b>")
            for line in reply.split("\n"):
                self.avatar_chat_display.append(line)

            you.send_text_to_did(reply)
            you.save_chat_history(text, reply)

        QApplication.instance().postEvent(self, _LambdaEvent(update))

    # ============================================================
    # MIC FOR AVATAR CHAT
    # ============================================================
    def mic_avatar_chat(self):
        audio = you.mic_off()
        user_text = you.stt_decode(audio)

        threading.Thread(
            target=self._process_avatar_chat_bg,
            args=(user_text,), daemon=True
        ).start()

    # ============================================================
    # UPDATE AVATAR VIDEO FRAME
    # ============================================================
    def update_avatar_frame(self, frame):
        try:
            h, w, _ = frame.shape
            qimg = QImage(frame.data, w, h, QImage.Format_RGB888)

            pix = QPixmap.fromImage(qimg).scaled(
                self.avatar_label.width(),
                self.avatar_label.height(),
                Qt.KeepAspectRatio
            )
            self.avatar_label.setPixmap(pix)
        except:
            pass

    # ============================================================
    # HISTORY PAGE
    # ============================================================
    def build_history_page(self):
        page = QWidget()
        layout = QVBoxLayout()

        chat_btn = QPushButton("Chat History")
        img_btn = QPushButton("Image History")

        self.history_list = QListWidget()

        chat_btn.clicked.connect(self.load_chat_history)
        img_btn.clicked.connect(self.load_image_history)

        layout.addWidget(chat_btn)
        layout.addWidget(img_btn)
        layout.addWidget(self.history_list)

        page.setLayout(layout)
        return page

    def load_chat_history(self):
        self.history_list.clear()
        rows = you.get_chat_history()
        for _, user, bot, time in rows:
            self.history_list.addItem(
                QListWidgetItem(f"[{time}]\nYou: {user}\nAI: {bot}")
            )

    def load_image_history(self):
        self.history_list.clear()
        rows = you.get_image_history()
        for _, img, time in rows:
            self.history_list.addItem(
                QListWidgetItem(f"[{time}] Avatar Image Saved")
            )


# ============================================================
# RUN APP
# ============================================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(LIGHT_STYLE)
    window = MainWindow()
    window.showMaximized()
    sys.exit(app.exec())

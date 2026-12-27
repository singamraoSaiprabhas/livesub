import sys
from collections import deque
import keyring
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QApplication, QWidget, QDialog, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QMessageBox,
    QInputDialog, QSizePolicy
)
import auth_client
from audio_worker import AudioSubtitleWorker

DEFAULT_BACKEND_URL = "https://livesub-api.onrender.com"

SOURCE_LANGUAGES = {
    "Auto Detect": "auto",
    "English": "en",
    "Hindi": "hi",
    "Japanese": "ja",
    "Spanish": "es",
    "French": "fr",
    "German": "de",
    "Korean": "ko",
    "Chinese": "zh",
}

TARGET_LANGUAGES = {k: v for k, v in SOURCE_LANGUAGES.items() if v != "auto"}

ENGINE_OPTIONS = {
    "Deepgram Fast (~1.5s)": ("deepgram", "nova-3"),
    "Groq Free (10 RPM cap)": ("groq", "whisper-large-v3-turbo"),
    "Local EN (tiny.en)": ("local", "tiny.en"),
    "Local Multi (tiny)": ("local", "tiny"),
}

FONT_SIZES = ["18px", "22px", "24px", "26px", "28px", "32px"]

POSITION_PRESETS = {
    "Fullscreen": 0.095,  # Right above YouTube's fullscreen seek bar
    "Windowed": 0.175,    # Above the seek bar in normal browser mode
}


def get_api_key(provider: str) -> str:
    return keyring.get_password(auth_client.SERVICE_NAME, f"{provider}_api_key") or ""


def save_api_key(provider: str, key: str) -> None:
    cleaned = key.strip()
    if cleaned:
        keyring.set_password(auth_client.SERVICE_NAME, f"{provider}_api_key", cleaned)
    else:
        try:
            keyring.delete_password(auth_client.SERVICE_NAME, f"{provider}_api_key")
        except Exception:
            pass


def get_auth_token(user_data: dict) -> str:
    if hasattr(auth_client, "get_token"):
        token = auth_client.get_token()
        if token:
            return token
    if user_data and user_data.get("token"):
        return user_data["token"]
    for key_name in ("auth_token", "session_token", "jwt_token", "token", "access_token", "jwt"):
        token = keyring.get_password(auth_client.SERVICE_NAME, key_name)
        if token:
            return token
    return ""


def get_backend_url() -> str:
    for attr in ("API_BASE_URL", "BACKEND_URL", "API_URL", "BASE_URL"):
        val = getattr(auth_client, attr, None)
        if isinstance(val, str) and val.startswith("http"):
            return val.rstrip("/")
    return DEFAULT_BACKEND_URL


class AuthWorker(QThread):
    finished_auth = Signal(bool, object)

    def __init__(self, endpoint: str, email: str, password: str):
        super().__init__()
        self.endpoint = endpoint
        self.email = email
        self.password = password

    def run(self):
        ok, result = auth_client.authenticate(self.endpoint, self.email, self.password)
        self.finished_auth.emit(ok, result)


class LoginDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LiveSub — Sign In")
        self.setFixedWidth(360)
        self.user_data = None
        self.auth_thread = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Sign in or create a free LiveSub account:"))

        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("Email address")
        layout.addWidget(self.email_input)

        self.pass_input = QLineEdit()
        self.pass_input.setPlaceholderText("Password (min 6 characters)")
        self.pass_input.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.pass_input)

        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: #AAAAAA; font-size: 11px;")
        layout.addWidget(self.status_lbl)

        btn_row = QHBoxLayout()
        self.login_btn = QPushButton("Sign In")
        self.reg_btn = QPushButton("Create Account")
        self.login_btn.clicked.connect(lambda: self._start_auth("/api/login"))
        self.reg_btn.clicked.connect(lambda: self._start_auth("/api/register"))
        btn_row.addWidget(self.login_btn)
        btn_row.addWidget(self.reg_btn)
        layout.addLayout(btn_row)

    def _start_auth(self, endpoint: str):
        email = self.email_input.text().strip()
        password = self.pass_input.text()
        if not email or len(password) < 6:
            QMessageBox.warning(self, "Invalid Input", "Enter a valid email and 6+ character password.")
            return

        self.login_btn.setEnabled(False)
        self.reg_btn.setEnabled(False)
        self.status_lbl.setText("Connecting to server (may take ~30s on first wake-up)...")

        self.auth_thread = AuthWorker(endpoint, email, password)
        self.auth_thread.finished_auth.connect(self._on_auth_done)
        self.auth_thread.start()

    def _on_auth_done(self, ok: bool, result):
        self.login_btn.setEnabled(True)
        self.reg_btn.setEnabled(True)
        self.status_lbl.setText("")

        if ok:
            self.user_data = result
            self.accept()
        else:
            QMessageBox.warning(self, "Account Error", str(result))


class SubtitleOverlay(QWidget):
    """YouTube-style centered 1-to-2 line subtitle strips, click-through and translucent."""
    def __init__(self, font_px: int = 26, bottom_ratio: float = 0.095):
        super().__init__()
        self.lines: deque[str] = deque(maxlen=2)
        self.live_line: str = ""
        self.font_px = font_px
        self.bottom_ratio = bottom_ratio

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.setAlignment(Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter)

        self.line_labels: list[QLabel] = []
        for _ in range(2):
            lbl = QLabel("")
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setWordWrap(False)
            lbl.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            lbl.hide()
            layout.addWidget(lbl, 0, Qt.AlignmentFlag.AlignHCenter)
            self.line_labels.append(lbl)

        self.clear_timer = QTimer(self)
        self.clear_timer.setSingleShot(True)
        self.clear_timer.timeout.connect(self.clear_text)

        self._apply_style()
        self._update_geometry()

    def _make_font(self) -> QFont:
        font = QFont("Segoe UI")
        font.setPixelSize(self.font_px)
        font.setWeight(QFont.Weight.Normal)
        return font

    def _update_geometry(self):
        # Full screen width guarantees dead-center horizontal alignment on every DPI scale
        screen = QApplication.primaryScreen().geometry()
        overlay_height = 180
        bottom_margin = int(screen.height() * self.bottom_ratio)
        self.setGeometry(
            screen.x(),
            screen.y() + screen.height() - overlay_height - bottom_margin,
            screen.width(),
            overlay_height,
        )

    def _apply_style(self):
        font = self._make_font()
        css = (
            f"font-family: 'Segoe UI', Arial, sans-serif;"
            f"font-size: {self.font_px}px;"
            f"font-weight: 400;"
            f"color: #FFFFFF;"
            f"background-color: rgba(8, 8, 8, 200);"
            f"padding: 2px 10px;"
            f"border-radius: 2px;"
        )
        for lbl in self.line_labels:
            lbl.setFont(font)
            lbl.setStyleSheet(css)

    def set_font_px(self, px: int):
        self.font_px = px
        self._apply_style()
        self._render_lines()

    def set_bottom_ratio(self, ratio: float):
        self.bottom_ratio = ratio
        self._update_geometry()

    @staticmethod
    def _wrap_to_pixel_width(text: str, fm: QFontMetrics, max_px: int) -> list[str]:
        words = text.split()
        if not words:
            return []
        wrapped = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if current and fm.horizontalAdvance(candidate) > max_px:
                wrapped.append(current)
                current = word
            else:
                current = candidate
        if current:
            wrapped.append(current)
        return wrapped

    def _render_lines(self):
        chunks = []
        if self.live_line:
            if self.lines:
                chunks.append(self.lines[-1])
            chunks.append(self.live_line)
        else:
            chunks = list(self.lines)

        fm = QFontMetrics(self._make_font())
        max_px = int(self.width() * 0.68)

        visual_lines = []
        for chunk in chunks:
            visual_lines.extend(self._wrap_to_pixel_width(chunk, fm, max_px))

        visible = visual_lines[-2:]

        if not visible:
            for lbl in self.line_labels:
                lbl.setText("")
                lbl.hide()
        elif len(visible) == 1:
            self.line_labels[0].setText("")
            self.line_labels[0].hide()
            self.line_labels[1].setText(visible[0])
            self.line_labels[1].show()
        else:
            self.line_labels[0].setText(visible[0])
            self.line_labels[0].show()
            self.line_labels[1].setText(visible[1])
            self.line_labels[1].show()

    def update_text(self, text: str, is_final: bool = True):
        cleaned = text.strip()
        if not cleaned:
            return
        if is_final:
            self.live_line = ""
            if not self.lines or self.lines[-1] != cleaned:
                self.lines.append(cleaned)
        else:
            self.live_line = cleaned
        self._render_lines()
        self.clear_timer.start(6500)

    def clear_text(self):
        self.lines.clear()
        self.live_line = ""
        for lbl in self.line_labels:
            lbl.setText("")
            lbl.hide()


class ControlBar(QWidget):
    def __init__(self, user_data: dict):
        super().__init__()
        self.user_data = user_data
        self.worker = None
        self.overlay = SubtitleOverlay(font_px=26, bottom_ratio=POSITION_PRESETS["Fullscreen"])

        self.setWindowTitle("LiveSub")
        self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedWidth(740)

        layout = QVBoxLayout(self)

        top_row = QHBoxLayout()
        self.toggle_btn = QPushButton("ON")
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setFixedWidth(56)
        self.toggle_btn.setStyleSheet(
            "background-color: #2e7d32; color: white; font-weight: bold; padding: 6px;"
        )
        self.toggle_btn.clicked.connect(self.toggle_engine)

        self.src_combo = QComboBox()
        self.src_combo.addItems(SOURCE_LANGUAGES.keys())
        self.src_combo.setCurrentText("Hindi")
        self.src_combo.currentTextChanged.connect(self.update_langs)

        self.tgt_combo = QComboBox()
        self.tgt_combo.addItems(TARGET_LANGUAGES.keys())
        self.tgt_combo.setCurrentText("English")
        self.tgt_combo.currentTextChanged.connect(self.update_langs)

        self.engine_combo = QComboBox()
        self.engine_combo.addItems(ENGINE_OPTIONS.keys())
        self.engine_combo.setCurrentText("Deepgram Fast (~1.5s)")

        top_row.addWidget(self.toggle_btn)
        top_row.addWidget(QLabel("Audio:"))
        top_row.addWidget(self.src_combo)
        top_row.addWidget(QLabel("Sub:"))
        top_row.addWidget(self.tgt_combo)
        top_row.addWidget(self.engine_combo)
        layout.addLayout(top_row)

        bottom_row = QHBoxLayout()
        plan = user_data.get("plan", "free").upper()
        email = user_data.get("email", "")
        self.status_lbl = QLabel(f"Ready | {email} ({plan})")
        self.status_lbl.setStyleSheet("color: #CCCCCC; font-size: 11px;")

        self.pos_combo = QComboBox()
        self.pos_combo.addItems(POSITION_PRESETS.keys())
        self.pos_combo.setCurrentText("Fullscreen")
        self.pos_combo.setFixedWidth(94)
        self.pos_combo.currentTextChanged.connect(
            lambda val: self.overlay.set_bottom_ratio(POSITION_PRESETS[val])
        )

        self.font_combo = QComboBox()
        self.font_combo.addItems(FONT_SIZES)
        self.font_combo.setCurrentText("26px")
        self.font_combo.setFixedWidth(74)
        self.font_combo.currentTextChanged.connect(
            lambda val: self.overlay.set_font_px(int(val.replace("px", "")))
        )

        api_btn = QPushButton("API Key")
        api_btn.setFixedWidth(64)
        api_btn.clicked.connect(self.prompt_current_key)

        logout_btn = QPushButton("Logout")
        logout_btn.setFixedWidth(64)
        logout_btn.clicked.connect(self.logout)

        bottom_row.addWidget(self.status_lbl)
        bottom_row.addStretch()
        bottom_row.addWidget(QLabel("Pos:"))
        bottom_row.addWidget(self.pos_combo)
        bottom_row.addWidget(QLabel("Font:"))
        bottom_row.addWidget(self.font_combo)
        bottom_row.addWidget(api_btn)
        bottom_row.addWidget(logout_btn)
        layout.addLayout(bottom_row)

    def _current_provider(self) -> str:
        return ENGINE_OPTIONS[self.engine_combo.currentText()][0]

    def prompt_current_key(self) -> bool:
        provider = self._current_provider()
        if provider == "local":
            QMessageBox.information(self, "Local Mode", "Local modes do not need an API key.")
            return False

        if provider == "deepgram":
            title = "Optional Deepgram API Key"
            prompt = (
                "Optional: Leave blank to use LiveSub Cloud automatically.\n"
                "Or paste your own key from console.deepgram.com for unlimited usage:"
            )
        else:
            title = "Groq API Key"
            prompt = "Paste your Groq key from console.groq.com/keys (free tier: 10 req/min):"

        key, ok = QInputDialog.getText(
            self,
            title,
            prompt,
            QLineEdit.EchoMode.Password,
            get_api_key(provider),
        )
        if ok:
            save_api_key(provider, key)
            if key.strip():
                self.status_lbl.setText(f"{provider.title()} API key saved.")
            else:
                self.status_lbl.setText(f"Cleared custom {provider.title()} key (using LiveSub Cloud).")
            return True
        return False

    def update_langs(self):
        if self.worker and self.worker.isRunning():
            self.worker.set_languages(
                SOURCE_LANGUAGES[self.src_combo.currentText()],
                TARGET_LANGUAGES[self.tgt_combo.currentText()],
            )

    def toggle_engine(self, checked: bool):
        if checked:
            engine_mode, model_size = ENGINE_OPTIONS[self.engine_combo.currentText()]
            api_key = get_api_key(engine_mode) if engine_mode in ("deepgram", "groq") else ""

            # Only Groq requires a user-supplied key; Deepgram uses LiveSub Cloud automatically
            if engine_mode == "groq" and not api_key:
                self.prompt_current_key()
                api_key = get_api_key(engine_mode)
                if not api_key:
                    self.toggle_btn.setChecked(False)
                    return

            auth_token = get_auth_token(self.user_data)
            backend_url = auth_client.API_BASE

            self.toggle_btn.setText("OFF")
            self.toggle_btn.setStyleSheet(
                "background-color: #c62828; color: white; font-weight: bold; padding: 6px;"
            )
            self.engine_combo.setEnabled(False)
            self.overlay.show()

            self.worker = AudioSubtitleWorker(
                source_lang=SOURCE_LANGUAGES[self.src_combo.currentText()],
                target_lang=TARGET_LANGUAGES[self.tgt_combo.currentText()],
                engine_mode=engine_mode,
                model_size=model_size,
                api_key=api_key,
                auth_token=auth_token,
                backend_url=backend_url,
            )
            self.worker.subtitle_ready.connect(self.overlay.update_text)
            self.worker.status_update.connect(self.status_lbl.setText)
            self.worker.finished.connect(self._on_worker_finished)
            self.worker.start()
        else:
            self.stop_worker()

    def _on_worker_finished(self):
        self.toggle_btn.setChecked(False)
        self.toggle_btn.setText("ON")
        self.toggle_btn.setStyleSheet(
            "background-color: #2e7d32; color: white; font-weight: bold; padding: 6px;"
        )
        self.engine_combo.setEnabled(True)
        self.overlay.clear_text()
        self.overlay.hide()
        self.worker = None

    def stop_worker(self):
        if self.worker:
            self.worker.stop()
            self.worker.wait()
            self.worker = None
        self._on_worker_finished()

    def logout(self):
        self.stop_worker()
        auth_client.clear_token()
        QMessageBox.information(self, "Signed Out", "Restart LiveSub to sign in with another account.")
        self.close()

    def closeEvent(self, event):
        self.stop_worker()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)

    valid, user_info = auth_client.verify_session()
    if not valid:
        dlg = LoginDialog()
        if dlg.exec() != QDialog.DialogCode.Accepted:
            sys.exit(0)
        user_info = dlg.user_data

    window = ControlBar(user_info)
    window.show()
    sys.exit(app.exec())
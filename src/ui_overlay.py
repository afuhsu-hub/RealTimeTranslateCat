from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter, QColor, QBrush
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QApplication, QInputDialog, QMessageBox, QProgressBar, QCheckBox
)


SOURCE_LANG_OPTIONS = [
    ("來源: 自動偵測", "auto"),
    ("來源: 繁體中文", "zh-TW"),
    ("來源: English", "en-US"),
    ("來源: 日本語", "ja-JP"),
]

TARGET_LANG_OPTIONS = [
    ("譯為: 繁體中文", "zh-TW"),
    ("譯為: English", "en"),
    ("譯為: 日本語", "ja"),
]


class FloatingTranslatorWindow(QWidget):
    start_requested = Signal()
    stop_requested = Signal()
    hide_to_tray_requested = Signal()
    source_lang_changed = Signal(str)
    target_lang_changed = Signal(str)
    api_key_changed = Signal(str)
    mic_toggle_changed = Signal(bool)
    spk_toggle_changed = Signal(bool)
    test_audio_requested = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("RealTimeTranslateCat")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(6)

        # 第一列：標題、API Key、隱藏
        header = QHBoxLayout()
        self.title_lbl = QLabel("RealTimeTranslateCat | 待命中")
        self.title_lbl.setStyleSheet("color: #9DD2FF; font-size: 12px; font-weight: bold;")

        self.btn_test = QPushButton("音源測試")
        self.btn_test.setStyleSheet("background: #2D2F33; color: #A8E6CF; border-radius: 4px; padding: 3px 8px;")
        self.btn_test.clicked.connect(self.test_audio_requested.emit)

        self.btn_key = QPushButton("API Key")
        self.btn_key.setStyleSheet("background: #2D2F33; color: #CCC; border-radius: 4px; padding: 3px 8px;")
        self.btn_key.clicked.connect(self._ask_api_key)

        self.btn_min = QPushButton("隱藏")
        self.btn_min.setStyleSheet("background: #2D2F33; color: #CCC; border-radius: 4px; padding: 3px 8px;")
        self.btn_min.clicked.connect(self.hide_to_tray_requested.emit)

        header.addWidget(self.title_lbl, 1)
        header.addWidget(self.btn_test)
        header.addWidget(self.btn_key)
        header.addWidget(self.btn_min)
        root.addLayout(header)

        # 第二列：輸入語言 + 翻譯語言 + 音源勾選
        lang_row = QHBoxLayout()
        self.src_combo = QComboBox()
        for label, code in SOURCE_LANG_OPTIONS:
            self.src_combo.addItem(label, code)
        self.src_combo.setStyleSheet("background: #2D2F33; color: #FFF; border-radius: 4px; padding: 2px 6px;")
        self.src_combo.currentIndexChanged.connect(
            lambda idx: self.source_lang_changed.emit(self.src_combo.itemData(idx))
        )

        self.tgt_combo = QComboBox()
        for label, code in TARGET_LANG_OPTIONS:
            self.tgt_combo.addItem(label, code)
        self.tgt_combo.setStyleSheet("background: #2D2F33; color: #FFF; border-radius: 4px; padding: 2px 6px;")
        self.tgt_combo.currentIndexChanged.connect(
            lambda idx: self.target_lang_changed.emit(self.tgt_combo.itemData(idx))
        )

        self.chk_mic = QCheckBox("麥克風")
        self.chk_mic.setChecked(True)
        self.chk_mic.setStyleSheet("color: #E0E0E0; font-size: 11px;")
        self.chk_mic.toggled.connect(self.mic_toggle_changed.emit)

        self.chk_spk = QCheckBox("系統音")
        self.chk_spk.setChecked(True)
        self.chk_spk.setStyleSheet("color: #E0E0E0; font-size: 11px;")
        self.chk_spk.toggled.connect(self.spk_toggle_changed.emit)

        lang_row.addWidget(self.src_combo)
        lang_row.addWidget(self.tgt_combo)
        lang_row.addWidget(self.chk_mic)
        lang_row.addWidget(self.chk_spk)
        root.addLayout(lang_row)

        # 第三列：即時音量錶（確認收音正常）
        meter_row = QHBoxLayout()
        lbl_m = QLabel("Mic:")
        lbl_m.setStyleSheet("color: #9AA0A6; font-size: 10px;")
        self.mic_bar = QProgressBar()
        self.mic_bar.setRange(0, 100)
        self.mic_bar.setTextVisible(False)
        self.mic_bar.setFixedHeight(6)
        self.mic_bar.setStyleSheet("QProgressBar {background:#2D2F33; border-radius:3px;} QProgressBar::chunk {background:#4CAF50; border-radius:3px;}")

        lbl_s = QLabel("Spk:")
        lbl_s.setStyleSheet("color: #9AA0A6; font-size: 10px;")
        self.spk_bar = QProgressBar()
        self.spk_bar.setRange(0, 100)
        self.spk_bar.setTextVisible(False)
        self.spk_bar.setFixedHeight(6)
        self.spk_bar.setStyleSheet("QProgressBar {background:#2D2F33; border-radius:3px;} QProgressBar::chunk {background:#42A5F5; border-radius:3px;}")

        meter_row.addWidget(lbl_m)
        meter_row.addWidget(self.mic_bar, 1)
        meter_row.addWidget(lbl_s)
        meter_row.addWidget(self.spk_bar, 1)
        root.addLayout(meter_row)

        # 第四列：雙語雙行字幕
        self.source_lbl = QLabel("可先講話或播放聲音測試上方音量條，確認正常後按開始紀錄")
        self.source_lbl.setWordWrap(True)
        self.source_lbl.setStyleSheet("color: #D0D7DE; font-size: 13px;")

        self.target_lbl = QLabel("")
        self.target_lbl.setWordWrap(True)
        self.target_lbl.setStyleSheet("color: #FFFFFF; font-size: 17px; font-weight: bold;")

        root.addWidget(self.source_lbl)
        root.addWidget(self.target_lbl)

        # 第五列：靜音倒數與開始/結束按鈕
        footer = QHBoxLayout()
        self.silence_lbl = QLabel("無音訊自動結束: 60s")
        self.silence_lbl.setStyleSheet("color: #9AA0A6; font-size: 11px;")

        self.btn_start = QPushButton("開始紀錄")
        self.btn_start.setStyleSheet("background: #1A73E8; color: #FFF; border-radius: 6px; padding: 4px 12px;")
        self.btn_start.clicked.connect(self.start_requested.emit)

        self.btn_stop = QPushButton("結束並存檔")
        self.btn_stop.setStyleSheet("background: #D93025; color: #FFF; border-radius: 6px; padding: 4px 12px;")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_requested.emit)

        footer.addWidget(self.silence_lbl, 1)
        footer.addWidget(self.btn_start)
        footer.addWidget(self.btn_stop)
        root.addLayout(footer)

        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(500, 215)
        self.move(screen.width() - 520, 20)
        self._drag_pos = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QBrush(QColor(20, 22, 27, 228)))
        painter.setPen(QColor(70, 75, 85, 180))
        painter.drawRoundedRect(self.rect(), 14, 14)

    def _ask_api_key(self):
        key, ok = QInputDialog.getText(self, "設定 Gemini API Key", "請輸入 Google AI Studio API Key:")
        if ok and key.strip():
            self.api_key_changed.emit(key.strip())
            QMessageBox.information(self, "完成", "API Key 已更新。")

    def set_status_text(self, status: str):
        self.title_lbl.setText(f"RealTimeTranslateCat | {status}")

    def set_recording_state(self, active: bool):
        self.btn_start.setEnabled(not active)
        self.btn_stop.setEnabled(active)
        self.set_status_text("紀錄翻譯中" if active else "待命中")

    def update_meters(self, source_type: str, rms: float):
        val = min(100, int(rms * 500))
        if source_type == "mic":
            self.mic_bar.setValue(val)
        else:
            self.spk_bar.setValue(val)

    def update_subtitle(self, speaker: str, source: str, target: str, is_final: bool):
        self.source_lbl.setText(f"[{speaker}] {source}")
        self.target_lbl.setText(target if is_final else f"{target} ...")

    def update_silence_countdown(self, remaining_sec: int):
        self.silence_lbl.setText(f"無音訊自動結束: {remaining_sec}s")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None

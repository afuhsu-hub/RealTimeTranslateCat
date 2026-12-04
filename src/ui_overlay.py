from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter, QColor, QBrush, QTextCursor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QApplication, QInputDialog, QMessageBox, QProgressBar,
    QCheckBox, QFrame, QTextEdit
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
    close_requested = Signal()
    source_lang_changed = Signal(str)
    target_lang_changed = Signal(str)
    api_key_changed = Signal(str)
    mic_toggle_changed = Signal(bool)
    spk_toggle_changed = Signal(bool)
    test_audio_requested = Signal()
    prompt_accepted = Signal()
    prompt_dismissed = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("RealTimeTranslateCat")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 10, 16, 12)
        root.setSpacing(6)

        # 第一列：標題 + 按鈕 + 右上角 最小化/最大化/關閉
        header = QHBoxLayout()
        self.title_lbl = QLabel("RealTimeTranslateCat | 待命中")
        self.title_lbl.setStyleSheet("color: #9DD2FF; font-size: 12px; font-weight: bold;")

        self.btn_test = QPushButton("音源測試")
        self.btn_test.setStyleSheet("background: #2D2F33; color: #A8E6CF; border-radius: 4px; padding: 3px 8px;")
        self.btn_test.clicked.connect(self.test_audio_requested.emit)

        self.btn_key = QPushButton("API Key")
        self.btn_key.setStyleSheet("background: #2D2F33; color: #CCC; border-radius: 4px; padding: 3px 8px;")
        self.btn_key.clicked.connect(self._ask_api_key)

        win_btn_style = (
            "QPushButton {background: #2D2F33; color: #E0E0E0; border-radius: 4px; padding: 2px 8px; font-weight: bold;}"
            "QPushButton:hover {background: #3E424B;}"
        )
        self.btn_min = QPushButton("－")
        self.btn_min.setStyleSheet(win_btn_style)
        self.btn_min.clicked.connect(self.hide_to_tray_requested.emit)

        self.btn_max = QPushButton("□")
        self.btn_max.setStyleSheet(win_btn_style)
        self.btn_max.clicked.connect(self._toggle_maximize)

        self.btn_close = QPushButton("✕")
        self.btn_close.setStyleSheet(
            "QPushButton {background: #2D2F33; color: #E0E0E0; border-radius: 4px; padding: 2px 8px; font-weight: bold;}"
            "QPushButton:hover {background: #D93025; color: #FFF;}"
        )
        self.btn_close.clicked.connect(self.close_requested.emit)

        header.addWidget(self.title_lbl, 1)
        header.addWidget(self.btn_test)
        header.addWidget(self.btn_key)
        header.addWidget(self.btn_min)
        header.addWidget(self.btn_max)
        header.addWidget(self.btn_close)
        root.addLayout(header)

        # 非阻塞式音訊偵測提示條
        self.prompt_bar = QFrame()
        self.prompt_bar.setStyleSheet("background: #1E3A5F; border-radius: 6px; padding: 4px;")
        p_layout = QHBoxLayout(self.prompt_bar)
        p_layout.setContentsMargins(8, 4, 8, 4)
        p_lbl = QLabel("偵測到音訊進出，是否立即開始翻譯紀錄？")
        p_lbl.setStyleSheet("color: #FFFFFF; font-size: 12px;")
        btn_yes = QPushButton("開始")
        btn_yes.setStyleSheet("background: #1A73E8; color: #FFF; border-radius: 4px; padding: 2px 10px;")
        btn_yes.clicked.connect(self._on_prompt_yes)
        btn_no = QPushButton("略過")
        btn_no.setStyleSheet("background: #3C4043; color: #DDD; border-radius: 4px; padding: 2px 10px;")
        btn_no.clicked.connect(self._on_prompt_no)
        p_layout.addWidget(p_lbl, 1)
        p_layout.addWidget(btn_yes)
        p_layout.addWidget(btn_no)
        self.prompt_bar.hide()
        root.addWidget(self.prompt_bar)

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

        # 第三列：即時音量錶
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

        # 第四列：左右雙欄逐字稿區（左：原文 / 右：翻譯文）
        cols_header = QHBoxLayout()
        h_left = QLabel("原文逐字稿")
        h_left.setStyleSheet("color: #9AA0A6; font-size: 11px; font-weight: bold;")
        h_right = QLabel("即時翻譯文")
        h_right.setStyleSheet("color: #9DD2FF; font-size: 11px; font-weight: bold;")
        cols_header.addWidget(h_left, 1)
        cols_header.addWidget(h_right, 1)
        root.addLayout(cols_header)

        cols = QHBoxLayout()
        cols.setSpacing(8)
        self.source_box = QTextEdit()
        self.source_box.setReadOnly(True)
        self.source_box.setPlaceholderText("語音轉文字原文將顯示於此...")
        self.source_box.setStyleSheet(
            "background: rgba(32, 35, 42, 210); color: #E0E0E0; border: 1px solid #3A3F4B; "
            "border-radius: 6px; padding: 6px; font-size: 13px;"
        )

        self.target_box = QTextEdit()
        self.target_box.setReadOnly(True)
        self.target_box.setPlaceholderText("即時翻譯結果將顯示於此...")
        self.target_box.setStyleSheet(
            "background: rgba(32, 35, 42, 210); color: #FFFFFF; border: 1px solid #3A3F4B; "
            "border-radius: 6px; padding: 6px; font-size: 14px; font-weight: bold;"
        )

        cols.addWidget(self.source_box, 1)
        cols.addWidget(self.target_box, 1)
        root.addLayout(cols, 1)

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
        self.resize(620, 320)
        self.move(screen.width() - 640, 20)
        self._drag_pos = None
        self._committed_src: list[str] = []
        self._committed_tgt: list[str] = []

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QBrush(QColor(20, 22, 27, 232)))
        painter.setPen(QColor(70, 75, 85, 180))
        painter.drawRoundedRect(self.rect(), 14, 14)

    def _toggle_maximize(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def show_audio_prompt(self):
        self.prompt_bar.show()

    def _on_prompt_yes(self):
        self.prompt_bar.hide()
        self.prompt_accepted.emit()

    def _on_prompt_no(self):
        self.prompt_bar.hide()
        self.prompt_dismissed.emit()

    def _ask_api_key(self):
        dlg = QInputDialog(self)
        dlg.setWindowTitle("設定 Gemini API Key")
        dlg.setLabelText("請輸入 Google AI Studio API Key:")
        dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        if dlg.exec() and dlg.textValue().strip():
            self.api_key_changed.emit(dlg.textValue().strip())
            msg = QMessageBox(self)
            msg.setWindowTitle("完成")
            msg.setText("API Key 已更新並儲存。")
            msg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            msg.exec()

    def set_status_text(self, status: str):
        self.title_lbl.setText(f"RealTimeTranslateCat | {status}")

    def clear_transcripts(self):
        self._committed_src.clear()
        self._committed_tgt.clear()
        self.source_box.clear()
        self.target_box.clear()

    def set_recording_state(self, active: bool):
        self.btn_start.setEnabled(not active)
        self.btn_stop.setEnabled(active)
        if active:
            self.prompt_bar.hide()
            self.clear_transcripts()
        self.set_status_text("紀錄翻譯中" if active else "待命中")

    def update_meters(self, source_type: str, rms: float):
        val = min(100, int(rms * 500))
        if source_type == "mic":
            self.mic_bar.setValue(val)
        else:
            self.spk_bar.setValue(val)

    def update_subtitle(self, speaker: str, source: str, target: str, is_final: bool):
        src_line = f"[{speaker}] {source}" if source else ""
        tgt_line = f"[{speaker}] {target}" if target else ""
        if is_final:
            if src_line:
                self._committed_src.append(src_line)
            if tgt_line:
                self._committed_tgt.append(tgt_line)
            src_display = "\n".join(self._committed_src)
            tgt_display = "\n".join(self._committed_tgt)
        else:
            src_display = "\n".join(self._committed_src + ([f"{src_line} ..."] if src_line else []))
            tgt_display = "\n".join(self._committed_tgt + ([f"{tgt_line} ..."] if tgt_line else []))

        self.source_box.setPlainText(src_display)
        self.target_box.setPlainText(tgt_display)
        self.source_box.moveCursor(QTextCursor.MoveOperation.End)
        self.target_box.moveCursor(QTextCursor.MoveOperation.End)

    def update_silence_countdown(self, remaining_sec: int):
        self.silence_lbl.setText(f"無音訊自動結束: {remaining_sec}s")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.isMaximized():
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and not self.isMaximized():
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None

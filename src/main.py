import asyncio
import json
import logging
import os
import sys
import time
import threading
import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal, QObject
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu, QMessageBox, QStyle

from audio_capture import WasapiAudioMonitor
from voiceprint import RealtimeVoiceprintIdentifier
from gemini_live_client import GeminiLiveTranslator, generate_meeting_summary
from ttml_exporter import get_next_save_path, export_ttml_xml
from ui_overlay import FloatingTranslatorWindow


def get_app_root() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class BridgeSignals(QObject):
    audio_detected = Signal()
    rms_updated = Signal(str, float)


class RealTimeTranslateCatApp:
    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)

        self.root_dir = get_app_root()
        self.save_dir = os.path.join(self.root_dir, "savefile")
        os.makedirs(self.save_dir, exist_ok=True)
        self.log_path = os.path.join(self.save_dir, "debug.log")

        logging.basicConfig(
            filename=self.log_path,
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(message)s",
            encoding="utf-8",
        )
        logging.info("RealTimeTranslateCat started")

        cfg_dir = os.path.join(os.environ.get("LOCALAPPDATA", self.root_dir), "RealTimeTranslateCat")
        os.makedirs(cfg_dir, exist_ok=True)
        self.config_path = os.path.join(cfg_dir, "config.json")
        self.api_key = self._load_api_key()

        self.window = FloatingTranslatorWindow()
        self.signals = BridgeSignals()
        self.monitor = WasapiAudioMonitor()
        self.voiceprint = RealtimeVoiceprintIdentifier(
            os.path.join(self.root_dir, "models", "speaker_model.onnx")
        )
        self.translator = GeminiLiveTranslator(self.api_key)

        self.utterances: list[dict] = []
        self.record_start_time = 0.0
        self.last_audio_time = 0.0
        self._prompt_dismissed_until = 0.0
        self._loop = None
        self._pcm_queue = None
        self._vp_buffer = []

        self._setup_tray()
        self._connect_signals()

        self.silence_timer = QTimer()
        self.silence_timer.timeout.connect(self._check_silence_timeout)
        self.silence_timer.start(1000)

        self.monitor.start()
        self.window.show()

    def _load_api_key(self) -> str:
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    return json.load(f).get("api_key", "")
            except Exception:
                pass
        return os.environ.get("GEMINI_API_KEY", "")

    def _save_api_key(self, key: str):
        self.api_key = key
        self.translator.api_key = key
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({"api_key": key}, f)
        logging.info("API Key updated")

    def _setup_tray(self):
        icon_path = os.path.join(self.root_dir, "assets", "cat_icon.ico")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else self.app.style().standardIcon(QStyle.StandardPixmap.SP_MediaVolume)
        self.app.setWindowIcon(icon)
        self.window.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon, self.app)
        menu = QMenu()
        act_show = QAction("顯示視窗", self.app)
        act_show.triggered.connect(self.window.showNormal)
        act_open_dir = QAction("開啟 savefile 資料夾", self.app)
        act_open_dir.triggered.connect(lambda: os.startfile(self.save_dir) if os.name == "nt" else None)
        act_open_log = QAction("開啟 debug.log 紀錄", self.app)
        act_open_log.triggered.connect(lambda: os.startfile(self.log_path) if os.name == "nt" and os.path.exists(self.log_path) else None)
        act_quit = QAction("結束程式", self.app)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_show)
        menu.addAction(act_open_dir)
        menu.addAction(act_open_log)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.window.showNormal() if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None
        )
        self.tray.show()

    def _connect_signals(self):
        self.monitor.on_audio_detected = lambda: self.signals.audio_detected.emit()
        self.monitor.on_rms_level = lambda src, r: self.signals.rms_updated.emit(src, r)
        self.signals.audio_detected.connect(self._on_audio_detected)
        self.signals.rms_updated.connect(self._on_rms_updated)

        self.window.start_requested.connect(self.start_session)
        self.window.stop_requested.connect(self.stop_session)
        self.window.hide_to_tray_requested.connect(self.window.hide)
        self.window.close_requested.connect(self._quit_app)
        self.window.prompt_accepted.connect(self.start_session)
        self.window.prompt_dismissed.connect(lambda: setattr(self, "_prompt_dismissed_until", time.time() + 30))
        self.window.api_key_changed.connect(self._save_api_key)
        self.window.source_lang_changed.connect(lambda code: setattr(self.translator, "source_lang", code))
        self.window.target_lang_changed.connect(lambda code: setattr(self.translator, "target_lang", code))
        self.window.mic_toggle_changed.connect(lambda on: setattr(self.monitor, "enable_mic", on))
        self.window.spk_toggle_changed.connect(lambda on: setattr(self.monitor, "enable_loopback", on))
        self.window.test_audio_requested.connect(self._show_audio_test_info)

        self.translator.subtitle_received.connect(self._on_subtitle)
        self.translator.status_changed.connect(self.window.set_status_text)
        self.translator.session_ended.connect(self._on_translator_ended)

    def _show_audio_test_info(self):
        msg = QMessageBox(self.window)
        msg.setWindowTitle("輸入／輸出音源偵測狀態")
        msg.setText(
            f"麥克風裝置：{self.monitor.mic_device_name}\n"
            f"系統輸出回環：{self.monitor.spk_device_name}\n\n"
            "請對麥克風說話或播放影片聲音，觀察視窗中的綠色 (Mic) 與藍色 (Spk) 音量條是否有跳動。"
        )
        msg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        msg.exec()

    def _on_audio_detected(self):
        if self.monitor.is_recording or time.time() < self._prompt_dismissed_until:
            return
        self.window.showNormal()
        self.window.show_audio_prompt()

    def _on_rms_updated(self, source_type: str, rms: float):
        self.window.update_meters(source_type, rms)
        if self.monitor.is_recording and rms >= self.monitor.rms_threshold:
            self.last_audio_time = time.time()

    def _check_silence_timeout(self):
        if not self.monitor.is_recording:
            return
        elapsed_silence = int(time.time() - self.last_audio_time)
        remaining = max(0, 60 - elapsed_silence)
        self.window.update_silence_countdown(remaining)
        if elapsed_silence >= 60:
            self.stop_session(auto_triggered=True)

    def start_session(self):
        if self.monitor.is_recording:
            return
        if not self.api_key:
            msg = QMessageBox(self.window)
            msg.setWindowTitle("缺少 API Key")
            msg.setText("請先點擊右上角「API Key」設定您的 Google AI Studio 金鑰。")
            msg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            msg.exec()
            return
        self.utterances.clear()
        self.record_start_time = time.time()
        self.last_audio_time = time.time()
        self.monitor.is_recording = True
        self.window.set_recording_state(True)

        threading.Thread(target=self._run_async_pipeline, daemon=True).start()

    def _on_translator_ended(self):
        if self.monitor.is_recording:
            self.monitor.is_recording = False
            self.window.btn_start.setEnabled(True)
            self.window.btn_stop.setEnabled(False)

    def _run_async_pipeline(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._pcm_queue = asyncio.Queue()

        async def pump_audio():
            while self.monitor.is_recording:
                try:
                    source_type, chunk = self.monitor.audio_queue.get(timeout=0.1)
                except Exception:
                    await asyncio.sleep(0.05)
                    continue

                if source_type == "mic":
                    self.translator.current_speaker = "spk_local"
                else:
                    self._vp_buffer.append(chunk)
                    if sum(len(c) for c in self._vp_buffer) >= 16000:
                        full = np.concatenate(self._vp_buffer)
                        self._vp_buffer.clear()
                        spk_id, _ = self.voiceprint.identify(full)
                        self.translator.current_speaker = spk_id

                pcm16 = (np.clip(chunk, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
                await self._pcm_queue.put(pcm16)

        async def runner():
            await asyncio.gather(pump_audio(), self.translator.run(self._pcm_queue))

        self._loop.run_until_complete(runner())

    def _on_subtitle(self, speaker_id: str, source: str, target: str, is_final: bool):
        name = "我方" if speaker_id.startswith("spk_local") else self.voiceprint.get_display_name(speaker_id)
        self.window.update_subtitle(name, source, target, is_final)
        if is_final and (source or target):
            now_offset = time.time() - self.record_start_time
            self.utterances.append({
                "speaker_id": speaker_id,
                "source": source,
                "target": target,
                "start_sec": max(0.0, now_offset - 3.0),
                "end_sec": now_offset,
            })

    def stop_session(self, auto_triggered: bool = False):
        if not self.monitor.is_recording and not self.utterances:
            return
        self.monitor.is_recording = False
        self.translator.request_stop()
        self.window.set_recording_state(False)
        self.window.update_silence_countdown(60)

        duration = time.time() - self.record_start_time
        summary = generate_meeting_summary(self.api_key, self.utterances)
        save_path = get_next_save_path(self.save_dir)
        export_ttml_xml(
            save_path=save_path,
            utterances=self.utterances,
            speaker_names=self.voiceprint.speaker_names,
            summary_text=summary,
            target_lang=self.translator.target_lang,
            duration_sec=duration,
        )
        logging.info("Saved transcript to %s (%d utterances)", save_path, len(self.utterances))
        reason = "超過 60 秒無音訊輸入，已自動結束並儲存" if auto_triggered else "已手動結束並儲存"
        self.tray.showMessage("RealTimeTranslateCat", f"{reason}：{os.path.basename(save_path)}")

    def _quit_app(self):
        self.stop_session()
        self.monitor.stop()
        self.tray.hide()
        self.app.quit()

    def run(self):
        sys.exit(self.app.exec())


if __name__ == "__main__":
    RealTimeTranslateCatApp().run()

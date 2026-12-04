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


def get_resource_path(rel_path: str) -> str:
    base = getattr(sys, "_MEIPASS", get_app_root())
    return os.path.join(base, rel_path)


class BridgeSignals(QObject):
    rms_updated = Signal(str, float)
    save_completed = Signal(str, str)


class RealTimeTranslateCatApp:
    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)

        self.root_dir = get_app_root()
        self.save_dir = os.path.join(self.root_dir, "savefile")
        os.makedirs(self.save_dir, exist_ok=True)
        self.debug_log_path = os.path.join(self.save_dir, "debug.log")
        self.activity_log_path = os.path.join(self.save_dir, "activity.log")

        logging.basicConfig(
            filename=self.debug_log_path,
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(message)s",
            encoding="utf-8",
        )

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
        self._pending_utterance: dict | None = None
        self.record_start_time = 0.0
        self.last_audio_time = 0.0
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
        self._log_activity("應用程式啟動完成，進入待命狀態")

    def _log_activity(self, message: str):
        logging.info("[ACTIVITY] %s", message)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(self.activity_log_path, "a", encoding="utf-8") as f:
                f.write(f"[{ts}] {message}\n")
        except Exception:
            pass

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
        self._log_activity("使用者更新了 Gemini API Key")

    def _setup_tray(self):
        icon_path = get_resource_path(os.path.join("assets", "cat_icon.ico"))
        icon = QIcon(icon_path) if os.path.exists(icon_path) else self.app.style().standardIcon(QStyle.StandardPixmap.SP_MediaVolume)
        self.app.setWindowIcon(icon)
        self.window.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon, self.app)
        menu = QMenu()
        act_show = QAction("顯示視窗", self.app)
        act_show.triggered.connect(self.window.showNormal)
        act_open_dir = QAction("開啟 savefile 資料夾", self.app)
        act_open_dir.triggered.connect(lambda: os.startfile(self.save_dir) if os.name == "nt" else None)
        act_open_act = QAction("開啟工作紀錄 (activity.log)", self.app)
        act_open_act.triggered.connect(lambda: os.startfile(self.activity_log_path) if os.name == "nt" and os.path.exists(self.activity_log_path) else None)
        act_open_log = QAction("開啟除錯紀錄 (debug.log)", self.app)
        act_open_log.triggered.connect(lambda: os.startfile(self.debug_log_path) if os.name == "nt" and os.path.exists(self.debug_log_path) else None)
        act_quit = QAction("結束程式", self.app)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_show)
        menu.addAction(act_open_dir)
        menu.addAction(act_open_act)
        menu.addAction(act_open_log)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.window.showNormal() if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None
        )
        self.tray.show()

    def _connect_signals(self):
        self.monitor.on_rms_level = lambda src, r: self.signals.rms_updated.emit(src, r)
        self.signals.rms_updated.connect(self._on_rms_updated)
        self.signals.save_completed.connect(self._on_save_completed)

        self.window.start_requested.connect(self.start_session)
        self.window.stop_requested.connect(lambda: self.stop_session(False))
        self.window.hide_to_tray_requested.connect(self._on_hide_to_tray)
        self.window.close_requested.connect(self._quit_app)
        self.window.api_key_changed.connect(self._save_api_key)
        self.window.source_lang_changed.connect(self._on_source_lang_changed)
        self.window.target_lang_changed.connect(self._on_target_lang_changed)
        self.window.mic_toggle_changed.connect(self._on_mic_toggled)
        self.window.spk_toggle_changed.connect(self._on_spk_toggled)
        self.window.test_audio_requested.connect(self._show_audio_test_info)

        self.translator.subtitle_received.connect(self._on_subtitle)
        self.translator.status_changed.connect(self.window.set_status_text)
        self.translator.session_ended.connect(self._on_translator_ended)

    def _on_hide_to_tray(self):
        self.window.hide()
        self._log_activity("視窗已最小化隱藏至系統工具列")

    def _on_source_lang_changed(self, code: str):
        self.translator.source_lang = code
        self._log_activity(f"切換輸入音源語言為: {code}")

    def _on_target_lang_changed(self, code: str):
        self.translator.target_lang = code
        self._log_activity(f"切換翻譯目標語言為: {code}")

    def _on_mic_toggled(self, on: bool):
        self.monitor.enable_mic = on
        self._log_activity(f"麥克風收音已{'開啟' if on else '關閉'}")

    def _on_spk_toggled(self, on: bool):
        self.monitor.enable_loopback = on
        self._log_activity(f"系統音訊收音已{'開啟' if on else '關閉'}")

    def _show_audio_test_info(self):
        self._log_activity(f"執行音源測試 (Mic={self.monitor.mic_device_name}, Spk={self.monitor.spk_device_name})")
        msg = QMessageBox(self.window)
        msg.setWindowTitle("輸入／輸出音源偵測狀態")
        msg.setText(
            f"麥克風裝置：{self.monitor.mic_device_name}\n"
            f"系統輸出回環：{self.monitor.spk_device_name}\n\n"
            "請對麥克風說話或播放影片聲音，觀察視窗中的綠色 (Mic) 與藍色 (Spk) 音量條是否有跳動。"
        )
        msg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        msg.exec()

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
        self._pending_utterance = None
        self.record_start_time = time.time()
        self.last_audio_time = time.time()
        self.monitor.is_recording = True
        self.window.set_recording_state(True)
        self._log_activity(
            f"手動開始紀錄與即時翻譯 (來源={self.translator.source_lang}, 目標={self.translator.target_lang}, "
            f"Mic={self.monitor.enable_mic}, Spk={self.monitor.enable_loopback})"
        )

        threading.Thread(target=self._run_async_pipeline, daemon=True).start()

    def _on_translator_ended(self):
        if self.monitor.is_recording:
            self.monitor.is_recording = False
            self.window.btn_start.setEnabled(True)
            self.window.btn_stop.setEnabled(False)
            self._log_activity("翻譯串流已結束或中斷，已恢復待命按鈕狀態")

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
        now_offset = time.time() - self.record_start_time
        entry = {
            "speaker_id": speaker_id,
            "source": source,
            "target": target,
            "source_lang": self.translator.source_lang,
            "start_sec": max(0.0, now_offset - 3.0),
            "end_sec": now_offset,
        }
        if is_final:
            if source or target:
                self.utterances.append(entry)
            self._pending_utterance = None
        else:
            if source or target:
                self._pending_utterance = entry

    def stop_session(self, auto_triggered: bool = False):
        if not self.monitor.is_recording and not self.utterances and not self._pending_utterance:
            return
        self.monitor.is_recording = False
        self.translator.request_stop()
        self.window.set_recording_state(False)
        self.window.update_silence_countdown(60)

        # 將尚未收到 turnComplete 的最後一段進行中逐字稿一併寫入，避免存出空檔
        if self._pending_utterance:
            self.utterances.append(self._pending_utterance)
            self._pending_utterance = None

        snapshot = list(self.utterances)
        duration = time.time() - self.record_start_time
        reason = "超過 60 秒無音訊輸入自動結束" if auto_triggered else "使用者手動結束"
        self._log_activity(f"{reason}，準備匯出逐字稿 (共 {len(snapshot)} 句，時長 {duration:.1f}s)")

        # 在背景執行摘要與存檔，避免凍結視窗按鈕
        def save_worker():
            summary = generate_meeting_summary(self.api_key, snapshot)
            save_path = get_next_save_path(self.save_dir)
            export_ttml_xml(
                save_path=save_path,
                utterances=snapshot,
                speaker_names=self.voiceprint.speaker_names,
                summary_text=summary,
                target_lang=self.translator.target_lang,
                duration_sec=duration,
            )
            self.signals.save_completed.emit(save_path, reason)

        threading.Thread(target=save_worker, daemon=True).start()

    def _on_save_completed(self, save_path: str, reason: str):
        self._log_activity(f"逐字稿存檔完成：{save_path}")
        self.tray.showMessage("RealTimeTranslateCat", f"{reason}，已存檔：{os.path.basename(save_path)}")

    def _quit_app(self):
        self._log_activity("使用者關閉應用程式")
        if self.monitor.is_recording:
            self.stop_session(auto_triggered=False)
        self.monitor.stop()
        self.tray.hide()
        self.app.quit()

    def run(self):
        sys.exit(self.app.exec())


if __name__ == "__main__":
    RealTimeTranslateCatApp().run()

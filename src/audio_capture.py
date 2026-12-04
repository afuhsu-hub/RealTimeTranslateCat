import queue
import threading
from math import gcd
import numpy as np
import pyaudiowpatch as pyaudio
from scipy.signal import resample_poly


class WasapiAudioMonitor:
    """
    使用單一 PyAudio 實例同時開啟：
    1. 系統輸出回環 (Loopback)
    2. 電腦麥克風輸入 (Mic)
    避免雙執行緒同時初始化 PortAudio 導致閃退。
    """

    def __init__(self, target_sr: int = 16000, rms_threshold: float = 0.008):
        self.target_sr = target_sr
        self.rms_threshold = rms_threshold
        self.audio_queue: queue.Queue[tuple[str, np.ndarray]] = queue.Queue()
        self.is_recording = False
        self.enable_mic = True
        self.enable_loopback = True
        self._running = False
        self._thread = None

        self.mic_device_name = "未偵測到麥克風"
        self.spk_device_name = "未偵測到系統輸出"
        self.on_audio_detected = None
        self.on_rms_level = None

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._audio_worker, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        self.is_recording = False
        if self._thread:
            self._thread.join(timeout=2)

    def _process_and_push(self, source_type: str, in_data: bytes, channels: int, src_sr: int):
        audio_np = np.frombuffer(in_data, dtype=np.float32)
        if channels > 1:
            audio_np = audio_np.reshape(-1, channels).mean(axis=1)

        rms = float(np.sqrt(np.mean(np.square(audio_np)) + 1e-12))
        if self.on_rms_level:
            self.on_rms_level(source_type, rms)

        if not self.is_recording:
            if rms >= self.rms_threshold and self.on_audio_detected:
                self.on_audio_detected()
            return

        if source_type == "mic" and not self.enable_mic:
            return
        if source_type == "spk" and not self.enable_loopback:
            return

        if src_sr != self.target_sr:
            g = gcd(self.target_sr, src_sr)
            audio_np = resample_poly(audio_np, self.target_sr // g, src_sr // g)

        self.audio_queue.put((source_type, audio_np.astype(np.float32)))

    def _audio_worker(self):
        streams = []
        with pyaudio.PyAudio() as p:
            # 1. 開啟系統輸出回環 (Loopback)
            try:
                wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
                dev = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
                if not dev["isLoopbackDevice"]:
                    for lb in p.get_loopback_device_info_generator():
                        if dev["name"] in lb["name"]:
                            dev = lb
                            break
                self.spk_device_name = dev["name"]
                spk_sr = int(dev["defaultSampleRate"])
                spk_ch = int(dev["maxInputChannels"])

                def spk_cb(in_data, frame_count, time_info, status):
                    if not self._running:
                        return (None, pyaudio.paComplete)
                    self._process_and_push("spk", in_data, spk_ch, spk_sr)
                    return (None, pyaudio.paContinue)

                s_spk = p.open(
                    format=pyaudio.paFloat32, channels=spk_ch, rate=spk_sr,
                    frames_per_buffer=int(spk_sr * 0.1), input=True,
                    input_device_index=dev["index"], stream_callback=spk_cb,
                )
                s_spk.start_stream()
                streams.append(s_spk)
            except Exception as e:
                self.spk_device_name = f"系統輸出讀取失敗: {e}"

            # 2. 開啟預設麥克風輸入 (Mic)
            try:
                mic_dev = p.get_default_input_device_info()
                self.mic_device_name = mic_dev["name"]
                mic_sr = int(mic_dev["defaultSampleRate"])
                mic_ch = min(2, int(mic_dev["maxInputChannels"])) or 1

                def mic_cb(in_data, frame_count, time_info, status):
                    if not self._running:
                        return (None, pyaudio.paComplete)
                    self._process_and_push("mic", in_data, mic_ch, mic_sr)
                    return (None, pyaudio.paContinue)

                s_mic = p.open(
                    format=pyaudio.paFloat32, channels=mic_ch, rate=mic_sr,
                    frames_per_buffer=int(mic_sr * 0.1), input=True,
                    input_device_index=mic_dev["index"], stream_callback=mic_cb,
                )
                s_mic.start_stream()
                streams.append(s_mic)
            except Exception as e:
                self.mic_device_name = f"麥克風讀取失敗: {e}"

            while self._running:
                threading.Event().wait(0.1)

            for s in streams:
                try:
                    s.stop_stream()
                    s.close()
                except Exception:
                    pass

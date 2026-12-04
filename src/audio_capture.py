import queue
import threading
from math import gcd
import numpy as np
import pyaudiowpatch as pyaudio
from scipy.signal import resample_poly


class WasapiAudioMonitor:
    """
    同時監聽與擷取 Windows WASAPI：
    1. 系統輸出回環 (Loopback)：對方/影片聲音
    2. 電腦麥克風輸入 (Mic)：使用者自己說話的聲音
    提供即時音量 (RMS) 供「輸入音源測試」使用，並在錄音時將 16kHz Mono float32 推入 queue。
    """

    def __init__(self, target_sr: int = 16000, rms_threshold: float = 0.008):
        self.target_sr = target_sr
        self.rms_threshold = rms_threshold
        self.audio_queue: queue.Queue[tuple[str, np.ndarray]] = queue.Queue()
        self.is_recording = False
        self.enable_mic = True
        self.enable_loopback = True
        self._running = False
        self._threads: list[threading.Thread] = []

        self.mic_device_name = "未偵測到麥克風"
        self.spk_device_name = "未偵測到系統輸出"
        self.on_audio_detected = None  # callback()
        self.on_rms_level = None       # callback(source_type, rms_float)

    def start(self):
        if self._running:
            return
        self._running = True
        t_spk = threading.Thread(target=self._loopback_worker, daemon=True)
        t_mic = threading.Thread(target=self._mic_worker, daemon=True)
        self._threads = [t_spk, t_mic]
        t_spk.start()
        t_mic.start()

    def stop(self):
        self._running = False
        self.is_recording = False
        for t in self._threads:
            t.join(timeout=2)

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

    def _loopback_worker(self):
        try:
            with pyaudio.PyAudio() as p:
                wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
                dev = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
                if not dev["isLoopbackDevice"]:
                    for lb in p.get_loopback_device_info_generator():
                        if dev["name"] in lb["name"]:
                            dev = lb
                            break
                self.spk_device_name = dev["name"]
                src_sr = int(dev["defaultSampleRate"])
                ch = int(dev["maxInputChannels"])
                chunk = int(src_sr * 0.1)

                def cb(in_data, frame_count, time_info, status):
                    if not self._running:
                        return (None, pyaudio.paComplete)
                    self._process_and_push("spk", in_data, ch, src_sr)
                    return (None, pyaudio.paContinue)

                stream = p.open(
                    format=pyaudio.paFloat32, channels=ch, rate=src_sr,
                    frames_per_buffer=chunk, input=True, input_device_index=dev["index"],
                    stream_callback=cb,
                )
                stream.start_stream()
                while self._running and stream.is_active():
                    threading.Event().wait(0.1)
                stream.stop_stream()
                stream.close()
        except Exception as e:
            self.spk_device_name = f"系統輸出讀取失敗: {e}"

    def _mic_worker(self):
        try:
            with pyaudio.PyAudio() as p:
                dev = p.get_default_input_device_info()
                self.mic_device_name = dev["name"]
                src_sr = int(dev["defaultSampleRate"])
                ch = min(2, int(dev["maxInputChannels"])) or 1
                chunk = int(src_sr * 0.1)

                def cb(in_data, frame_count, time_info, status):
                    if not self._running:
                        return (None, pyaudio.paComplete)
                    self._process_and_push("mic", in_data, ch, src_sr)
                    return (None, pyaudio.paContinue)

                stream = p.open(
                    format=pyaudio.paFloat32, channels=ch, rate=src_sr,
                    frames_per_buffer=chunk, input=True, input_device_index=dev["index"],
                    stream_callback=cb,
                )
                stream.start_stream()
                while self._running and stream.is_active():
                    threading.Event().wait(0.1)
                stream.stop_stream()
                stream.close()
        except Exception as e:
            self.mic_device_name = f"麥克風讀取失敗: {e}"

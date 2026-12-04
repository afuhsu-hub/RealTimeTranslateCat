import asyncio
import base64
import json
import logging
import websockets
from PySide6.QtCore import QObject, Signal

try:
    from google import genai
except ImportError:
    genai = None

logger = logging.getLogger("RealTimeTranslateCat")


def _to_text(msg) -> str:
    if isinstance(msg, (bytes, bytearray)):
        return msg.decode("utf-8", errors="replace")
    return str(msg)


class GeminiLiveTranslator(QObject):
    subtitle_received = Signal(str, str, str, bool)  # speaker_id, source, target, is_final
    status_changed = Signal(str)
    session_ended = Signal()

    def __init__(self, api_key: str, source_lang: str = "auto", target_lang: str = "zh-TW"):
        super().__init__()
        self.api_key = api_key
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.current_speaker = "spk_1"
        self._stop_event = None

    async def run(self, pcm16_async_queue: asyncio.Queue):
        if not self.api_key:
            self.status_changed.emit("錯誤：尚未設定 Gemini API Key")
            self.session_ended.emit()
            return

        ws_url = (
            "wss://generativelanguage.googleapis.com/ws/"
            "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
            f"?key={self.api_key}"
        )
        self._stop_event = asyncio.Event()
        self.status_changed.emit("正在連線 Gemini 4 Live Translate...")
        logger.info("Connecting WebSocket (source=%s, target=%s)", self.source_lang, self.target_lang)

        try:
            async with websockets.connect(ws_url, ping_interval=None, close_timeout=5) as ws:
                input_trans_cfg = {}
                if self.source_lang and self.source_lang != "auto":
                    input_trans_cfg["languageCodes"] = [self.source_lang]

                setup_msg = {
                    "setup": {
                        "model": "models/gemini-4-live-translate",
                        "inputAudioTranscription": input_trans_cfg,
                        "outputAudioTranscription": {},
                        "generationConfig": {
                            "responseModalities": ["AUDIO"],
                            "translationConfig": {
                                "targetLanguageCode": self.target_lang,
                                "echoTargetLanguage": False,
                            },
                        },
                    }
                }
                await ws.send(json.dumps(setup_msg))
                setup_resp = _to_text(await ws.recv())
                logger.info("Setup response: %s", setup_resp[:300])
                if "error" in setup_resp.lower():
                    self.status_changed.emit(f"連線設定失敗: {setup_resp[:100]}")
                    return
                self.status_changed.emit("即時翻譯中")

                async def send_audio():
                    while not self._stop_event.is_set():
                        try:
                            pcm16_bytes = await asyncio.wait_for(pcm16_async_queue.get(), timeout=0.2)
                        except asyncio.TimeoutError:
                            continue
                        payload = {
                            "realtimeInput": {
                                "mediaChunks": [{
                                    "mimeType": "audio/pcm;rate=16000",
                                    "data": base64.b64encode(pcm16_bytes).decode("ascii"),
                                }]
                            }
                        }
                        await ws.send(json.dumps(payload))

                async def recv_subtitles():
                    src_buf, tgt_buf = "", ""
                    async for raw_msg in ws:
                        if self._stop_event.is_set():
                            break
                        text_msg = _to_text(raw_msg)
                        data = json.loads(text_msg)
                        sc = data.get("serverContent", {})

                        if "inputTranscription" in sc:
                            src_buf += sc["inputTranscription"].get("text", "")
                        if "outputTranscription" in sc:
                            tgt_buf += sc["outputTranscription"].get("text", "")
                        for part in sc.get("modelTurn", {}).get("parts", []):
                            if "text" in part:
                                tgt_buf += part["text"]

                        is_final = bool(sc.get("turnComplete", False) or sc.get("generationComplete", False))
                        if src_buf or tgt_buf:
                            self.subtitle_received.emit(
                                self.current_speaker, src_buf.strip(), tgt_buf.strip(), is_final
                            )
                        if is_final:
                            src_buf, tgt_buf = "", ""

                await asyncio.gather(send_audio(), recv_subtitles())
        except Exception as e:
            logger.exception("WebSocket session error")
            self.status_changed.emit(f"連線錯誤: {e}")
        finally:
            self.session_ended.emit()

    def request_stop(self):
        if self._stop_event:
            self._stop_event.set()


def generate_meeting_summary(api_key: str, utterances: list[dict]) -> str:
    if not api_key or not genai or not utterances:
        return ""
    try:
        client = genai.Client(api_key=api_key)
        lines = [f"[{u['speaker_id']}] {u['source']} -> {u['target']}" for u in utterances]
        prompt = (
            "請根據以下雙語逐字稿，用繁體中文產出精簡的會議重點摘要與待辦事項（150字內）：\n\n"
            + "\n".join(lines[-80:])
        )
        resp = client.models.generate_content(model="gemini-4-carbon", contents=prompt)
        return resp.text.strip()
    except Exception:
        logger.exception("Summary generation error")
        return ""

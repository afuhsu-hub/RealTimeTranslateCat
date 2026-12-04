import os
import numpy as np

try:
    import sherpa_onnx
except ImportError:
    sherpa_onnx = None


class RealtimeVoiceprintIdentifier:
    """
    使用 Sherpa-ONNX 進行即時聲紋特徵比對。
    若 models/ 下尚未放置 ONNX 模型，會自動降級為單一講者標記，確保程式可正常啟動。
    """

    def __init__(self, model_path: str, similarity_threshold: float = 0.65):
        self.threshold = similarity_threshold
        self.speakers: dict[str, np.ndarray] = {}
        self.speaker_names: dict[str, str] = {}
        self._speaker_count = 0
        self.extractor = None

        if sherpa_onnx and os.path.exists(model_path):
            config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=model_path,
                num_threads=2,
                debug=False,
                provider="cpu",
            )
            self.extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)

    def rename_speaker(self, speaker_id: str, display_name: str):
        self.speaker_names[speaker_id] = display_name

    def get_display_name(self, speaker_id: str) -> str:
        return self.speaker_names.get(speaker_id, speaker_id)

    def identify(self, pcm_float32_16k: np.ndarray) -> tuple[str, float]:
        if self.extractor is None:
            return ("spk_remote_1", 1.0)

        if len(pcm_float32_16k) < 8000:  # < 0.5s
            return ("spk_remote_1", 0.0)

        stream = self.extractor.create_stream()
        stream.accept_waveform(sample_rate=16000, waveform=pcm_float32_16k.tolist())
        stream.input_finished()

        if not self.extractor.is_ready(stream):
            return ("spk_remote_1", 0.0)

        emb = np.array(self.extractor.compute(stream), dtype=np.float32)
        emb_norm = emb / (np.linalg.norm(emb) + 1e-8)

        best_id = None
        best_score = -1.0
        for spk_id, ref_emb in self.speakers.items():
            score = float(np.dot(emb_norm, ref_emb))
            if score > best_score:
                best_score = score
                best_id = spk_id

        if best_id and best_score >= self.threshold:
            updated = 0.9 * self.speakers[best_id] + 0.1 * emb_norm
            self.speakers[best_id] = updated / (np.linalg.norm(updated) + 1e-8)
            return (best_id, best_score)

        self._speaker_count += 1
        new_id = f"spk_{self._speaker_count}"
        self.speakers[new_id] = emb_norm
        self.speaker_names.setdefault(new_id, f"Speaker {self._speaker_count}")
        return (new_id, 1.0)

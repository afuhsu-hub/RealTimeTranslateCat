import os
from datetime import datetime
from xml.sax.saxutils import escape


def get_next_save_path(save_dir: str) -> str:
    """
    在 savefile 目錄下產生 YYYYMMDD01.xml (當天第幾個錄音檔，兩位數遞增)。
    """
    os.makedirs(save_dir, exist_ok=True)
    today_str = datetime.now().strftime("%Y%m%d")
    existing = [
        f for f in os.listdir(save_dir)
        if f.startswith(today_str) and f.endswith(".xml") and len(f) == 14
    ]
    max_seq = 0
    for fname in existing:
        seq_part = fname[8:10]
        if seq_part.isdigit():
            max_seq = max(max_seq, int(seq_part))
    next_seq = max_seq + 1
    return os.path.join(save_dir, f"{today_str}{next_seq:02d}.xml")


def format_ttml_time(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def export_ttml_xml(
    save_path: str,
    utterances: list[dict],
    speaker_names: dict[str, str],
    summary_text: str = "",
    target_lang: str = "zh-TW",
    duration_sec: float = 0.0,
) -> str:
    recorded_at = datetime.now().astimezone().isoformat(timespec="seconds")
    agents_xml = []
    seen_speakers = set(u.get("speaker_id", "spk_1") for u in utterances) or {"spk_1"}
    for spk_id in sorted(seen_speakers):
        name = escape(speaker_names.get(spk_id, spk_id))
        agents_xml.append(
            f'      <ttm:agent xml:id="{escape(spk_id)}" type="person">\n'
            f'        <ttm:name type="alias">{name}</ttm:name>\n'
            f'      </ttm:agent>'
        )

    body_lines = []
    for idx, u in enumerate(utterances, start=1):
        begin_t = format_ttml_time(u.get("start_sec", 0.0))
        end_t = format_ttml_time(u.get("end_sec", u.get("start_sec", 0.0) + 2.0))
        spk = escape(u.get("speaker_id", "spk_1"))
        src = escape(u.get("source", ""))
        tgt = escape(u.get("target", ""))
        src_lang = escape(u.get("source_lang", "auto"))
        body_lines.append(
            f'      <p xml:id="u{idx:03d}" begin="{begin_t}" end="{end_t}" ttm:agent="{spk}">\n'
            f'        <span g4:role="source" xml:lang="{src_lang}" style="s_source">{src}</span>\n'
            f'        <br/>\n'
            f'        <span g4:role="target" xml:lang="{escape(target_lang)}" style="s_target">{tgt}</span>\n'
            f'      </p>'
        )

    xml_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<tt xmlns="http://www.w3.org/ns/ttml"
    xmlns:ttp="http://www.w3.org/ns/ttml#parameter"
    xmlns:tts="http://www.w3.org/ns/ttml#styling"
    xmlns:ttm="http://www.w3.org/ns/ttml#metadata"
    xmlns:g4="urn:gemini4:live-meeting:1.0"
    ttp:timeBase="media"
    xml:lang="{escape(target_lang)}">
  <head>
    <metadata>
      <ttm:title>RealTimeTranslateCat 會議與音訊逐字稿</ttm:title>
{chr(10).join(agents_xml)}
      <g4:meetingInfo>
        <g4:recordedAt>{recorded_at}</g4:recordedAt>
        <g4:duration>{format_ttml_time(duration_sec)}</g4:duration>
        <g4:translationModel>gemini-4-live-translate</g4:translationModel>
      </g4:meetingInfo>
      <g4:analysis xml:lang="{escape(target_lang)}">
        <g4:summary>{escape(summary_text or "無會後摘要")}</g4:summary>
      </g4:analysis>
    </metadata>
    <styling>
      <style xml:id="s_source" tts:color="#D0D7DE" tts:fontSize="95%" />
      <style xml:id="s_target" tts:color="#FFFFFF" tts:fontSize="105%" />
    </styling>
  </head>
  <body>
    <div>
{chr(10).join(body_lines)}
    </div>
  </body>
</tt>
"""
    with open(save_path, "w", encoding="utf-8") as f:
        f.write(xml_content)
    return save_path

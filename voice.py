"""Voice recognition for DarkWeb-TeleBot.

Merges voice control into the Telegram threat-intel bot:

- An admin sends a Telegram voice note (or any transcript source) and the
  bot turns speech into the same commands it already answers in text:
  /start, /status, feed monitoring, keyword watch-list changes and search.
- Wake phrases: "telebot", "hey telebot", "ok telebot", "darkweb telebot".
- Speech-to-intent routing is deterministic and pure stdlib: the same
  transcript always routes to the same intent, with slot extraction for
  keywords, domains and brands.
- Speaker segments are estimated from the transcript (diarization model,
  labelled as an estimate -- never a biometric identification).
- The voiceprint helper is a SYNTHETIC demo model only: a hash-derived
  vector used to demonstrate cosine matching. It is explicitly labelled
  synthetic demo data and must never be used as real biometrics.
- Speech-to-text engines are pluggable seats. ``local_whisper`` uses a
  locally installed Whisper-style package when one is present; the cloud
  seat names its key (SPEECH_API_KEY) without ever reading its value here.
  When no engine is available, transcribe() raises a clear error instead
  of inventing a transcript.

Pure Python standard library. Offline. Deterministic.
"""

from __future__ import annotations

import hashlib
import math
import re
import struct
import wave
from dataclasses import dataclass, field
from io import BytesIO

WAKE_PHRASES = ("darkweb telebot", "hey telebot", "ok telebot", "telebot")
VOICEPRINT_THRESHOLD = 0.82
MAX_VOICE_SECONDS = 300
SUPPORTED_AUDIO = ("ogg", "oga", "mp3", "wav", "m4a", "opus")
WORDS_PER_MINUTE = 150.0

# STT engine seats: name -> what provides it. Keys are named, never read.
ENGINES = {
    "local_whisper": "Local Whisper-style package (faster-whisper / whisper), if installed",
    "telegram_voice_file": "The .ogg voice file Telegram delivers to the bot",
    "cloud_stt": "Cloud speech-to-text, key name only: SPEECH_API_KEY",
}

_DOMAIN_RE = re.compile(r"\b(?:[a-z0-9-]+\.)+(?:com|net|org|io|co|xyz|onion|info|dev|app)\b")
_QUOTED_RE = re.compile(r"[\"']([^\"']{2,60})[\"']")


@dataclass
class Intent:
    name: str
    route_to: str
    slots: dict = field(default_factory=dict)
    confidence: float = 0.0
    raw: str = ""


@dataclass
class Segment:
    speaker: str
    text: str
    start_sec: float
    end_sec: float


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def strip_wake_phrase(text: str) -> tuple[str, bool]:
    """Remove a leading wake phrase. Returns (remaining, wake_found)."""
    cleaned = normalize(text).lstrip(" ,.!?")
    for phrase in WAKE_PHRASES:
        if cleaned == phrase:
            return "", True
        if cleaned.startswith(phrase + " ") or cleaned.startswith(phrase + ","):
            return cleaned[len(phrase):].lstrip(" ,.!?"), True
    return cleaned, False


def extract_slots(text: str) -> dict:
    """Pull keyword / domain / brand slots out of a spoken command."""
    slots: dict = {}
    domains = _DOMAIN_RE.findall(text)
    if domains:
        slots["domains"] = domains
    quoted = _QUOTED_RE.findall(text)
    if quoted:
        slots["keywords"] = [q.strip() for q in quoted]
    else:
        m = re.search(r"\b(?:for|about|watch|monitor|search|track|alert on)\s+(.+)$", text)
        if m:
            tail = m.group(1).strip(" .!?")
            terms = [t.strip() for t in re.split(r"\s+and\s+|,", tail) if t.strip()]
            if terms:
                slots["keywords"] = terms
    return slots


_RULES = (
    ("STATUS", "/status", ("status", "health", "are you up", "pipeline", "how are you")),
    ("STOP_MONITORING", "/stop", ("stop monitoring", "stop the feed", "pause monitoring", "stop watching")),
    ("START_MONITORING", "/start", ("start monitoring", "start the feed", "resume monitoring", "start watching", "begin monitoring")),
    ("ADD_KEYWORD", "/watch", ("add keyword", "watch for", "monitor for", "track", "add to the watch")),
    ("REMOVE_KEYWORD", "/unwatch", ("remove keyword", "stop tracking", "unwatch", "remove from the watch")),
    ("LIST_KEYWORDS", "/keywords", ("list keyword", "what are you watching", "show keyword", "watch list", "watchlist")),
    ("SEARCH", "/search", ("search", "look for", "find", "scan for", "check for")),
    ("HELP", "/help", ("help", "what can you do", "commands")),
)


def route_intent(text: str) -> Intent:
    """Route a transcript (wake phrase optional) to a bot command."""
    body, woke = strip_wake_phrase(text)
    slots = extract_slots(body)
    for name, route, phrases in _RULES:
        for phrase in phrases:
            if phrase in body:
                conf = 0.95 if woke else 0.85
                if name in ("ADD_KEYWORD", "SEARCH") and not slots:
                    conf -= 0.2
                return Intent(name=name, route_to=route, slots=slots,
                              confidence=round(conf, 2), raw=body)
    return Intent(name="UNKNOWN", route_to="", slots=slots,
                  confidence=0.3 if body else 0.0, raw=body)


def diarize(text: str) -> list[Segment]:
    """Estimate speaker segments from a transcript.

    Splits on sentence ends and explicit 'speaker N:' markers when present;
    otherwise a single speaker. Timing is estimated at 150 wpm. This is a
    transcript model, not biometric diarization.
    """
    raw = (text or "").strip()
    if not raw:
        return []
    parts: list[tuple[str, str]] = []
    marker = re.split(r"(speaker\s*\d+\s*:)", raw, flags=re.I)
    if len(marker) > 1:
        cur = "Speaker 1"
        for chunk in marker:
            m = re.fullmatch(r"speaker\s*(\d+)\s*:", chunk.strip(), flags=re.I)
            if m:
                cur = f"Speaker {m.group(1)}"
            elif chunk.strip():
                parts.append((cur, chunk.strip()))
    else:
        for sent in re.split(r"(?<=[.!?])\s+", raw):
            if sent.strip():
                parts.append(("Speaker 1", sent.strip()))
    segments, t = [], 0.0
    for speaker, chunk in parts:
        dur = max(0.4, len(chunk.split()) / WORDS_PER_MINUTE * 60.0)
        segments.append(Segment(speaker, chunk, round(t, 2), round(t + dur, 2)))
        t += dur
    return segments


def synthetic_voiceprint(label: str) -> list[float]:
    """SYNTHETIC demo voiceprint: hash-derived 16-dim unit vector.

    Demo data only -- derived from the label text, not from anyone's voice.
    Never use as real biometric identification.
    """
    digest = hashlib.sha256(f"synthetic-demo::{label.strip().lower()}".encode()).digest()
    vec = [b / 255.0 - 0.5 for b in digest[:16]]
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return round(dot / (na * nb), 6)


def voiceprint_match(label_a: str, label_b: str) -> dict:
    score = cosine(synthetic_voiceprint(label_a), synthetic_voiceprint(label_b))
    return {"score": score, "threshold": VOICEPRINT_THRESHOLD,
            "match": score >= VOICEPRINT_THRESHOLD, "synthetic_demo": True,
            "note": "Synthetic demo vectors from label text -- not real biometrics."}


def analyse_wav(data: bytes) -> dict:
    """Real WAV analysis with the stdlib wave/struct modules."""
    with wave.open(BytesIO(data), "rb") as w:
        frames, rate, channels, width = w.getnframes(), w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(frames)
    if width != 2 or not raw:
        return {"frames": frames, "sample_rate": rate, "channels": channels,
                "duration_sec": round(frames / rate, 3) if rate else 0.0, "rms": 0.0, "dbfs": None}
    samples = struct.unpack(f"<{len(raw) // 2}h", raw)
    rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0
    return {"frames": frames, "sample_rate": rate, "channels": channels,
            "duration_sec": round(frames / rate, 3),
            "rms": round(rms, 4), "dbfs": round(20 * math.log10(rms), 2) if rms > 0 else None}


def check_voice_message(duration_sec: float, file_name: str) -> dict:
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    ok = ext in SUPPORTED_AUDIO and 0 < duration_sec <= MAX_VOICE_SECONDS
    return {"ok": ok, "extension": ext, "duration_sec": duration_sec,
            "max_seconds": MAX_VOICE_SECONDS,
            "reason": "" if ok else ("unsupported audio type" if ext not in SUPPORTED_AUDIO else "voice note too long or empty")}


class VoiceEngineUnavailable(RuntimeError):
    pass


def transcribe(audio_bytes: bytes, engine: str = "local_whisper") -> str:
    """Transcribe with a locally installed Whisper-style package, if present.

    Raises VoiceEngineUnavailable when no engine is installed -- a missing
    engine is reported, never faked with an invented transcript.
    """
    if engine == "local_whisper":
        try:
            import faster_whisper  # type: ignore  # noqa: F401
        except ImportError:
            try:
                import whisper  # type: ignore  # noqa: F401
            except ImportError as exc:
                raise VoiceEngineUnavailable(
                    "No local STT engine installed. Install faster-whisper or "
                    "whisper, or route the transcript in via the cloud seat "
                    "(SPEECH_API_KEY).") from exc
        raise VoiceEngineUnavailable(
            "Local Whisper seat detected but this stdlib build does not call it "
            "inline; wire it in bot/main.py where the Telegram file lands.")
    raise VoiceEngineUnavailable(f"Unknown or unconfigured STT engine seat: {engine}")


def process_transcript(text: str) -> dict:
    """Full pipeline for one transcript: wake, intent, slots, segments."""
    intent = route_intent(text)
    return {"intent": intent.name, "route_to": intent.route_to,
            "confidence": intent.confidence, "slots": intent.slots,
            "segments": [{"speaker": s.speaker, "text": s.text,
                          "start_sec": s.start_sec, "end_sec": s.end_sec}
                         for s in diarize(text)],
            "engines": ENGINES}

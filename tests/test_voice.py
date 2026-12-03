import io
import struct
import unittest
import wave

import voice


def make_wav(seconds=1.0, rate=16000, freq=440):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        import math
        frames = b"".join(
            struct.pack("<h", int(16000 * math.sin(2 * math.pi * freq * i / rate)))
            for i in range(int(rate * seconds))
        )
        w.writeframes(frames)
    return buf.getvalue()


class WakeAndIntentTests(unittest.TestCase):
    def test_wake_phrases_strip(self):
        for text in ("TeleBot status", "hey telebot, status", "ok telebot status",
                     "darkweb telebot status"):
            body, woke = voice.strip_wake_phrase(text)
            self.assertTrue(woke, text)
            self.assertEqual(body, "status")

    def test_no_wake_phrase(self):
        body, woke = voice.strip_wake_phrase("status please")
        self.assertFalse(woke)
        self.assertIn("status", body)

    def test_status_intent_routes_to_status_command(self):
        i = voice.route_intent("hey telebot, what is the status")
        self.assertEqual(i.name, "STATUS")
        self.assertEqual(i.route_to, "/status")
        self.assertGreaterEqual(i.confidence, 0.9)

    def test_start_and_stop_monitoring(self):
        self.assertEqual(voice.route_intent("telebot start monitoring").name, "START_MONITORING")
        self.assertEqual(voice.route_intent("telebot stop monitoring").name, "STOP_MONITORING")

    def test_search_extracts_domain_slot(self):
        i = voice.route_intent("telebot search for yourdomain.com")
        self.assertEqual(i.name, "SEARCH")
        self.assertEqual(i.slots.get("domains"), ["yourdomain.com"])

    def test_add_keyword_quoted_slot(self):
        i = voice.route_intent('telebot watch for "acme corp"')
        self.assertEqual(i.name, "ADD_KEYWORD")
        self.assertEqual(i.slots.get("keywords"), ["acme corp"])

    def test_list_keywords(self):
        self.assertEqual(voice.route_intent("telebot show watch list").name, "LIST_KEYWORDS")

    def test_unknown_intent(self):
        i = voice.route_intent("telebot tell me a joke")
        self.assertEqual(i.name, "UNKNOWN")
        self.assertEqual(i.route_to, "")

    def test_deterministic_routing(self):
        a = voice.route_intent("hey telebot search for example.io")
        b = voice.route_intent("hey telebot search for example.io")
        self.assertEqual(a, b)


class SegmentTests(unittest.TestCase):
    def test_diarize_speaker_markers(self):
        segs = voice.diarize("Speaker 1: start monitoring. Speaker 2: confirmed.")
        self.assertEqual([s.speaker for s in segs], ["Speaker 1", "Speaker 2"])
        self.assertLess(segs[0].start_sec, segs[1].start_sec)

    def test_diarize_single_speaker_timing(self):
        segs = voice.diarize("Status check now. All feeds are healthy today.")
        self.assertEqual(len(segs), 2)
        self.assertEqual(segs[0].start_sec, 0.0)
        self.assertGreater(segs[1].end_sec, segs[0].end_sec)

    def test_diarize_empty(self):
        self.assertEqual(voice.diarize(""), [])


class VoiceprintTests(unittest.TestCase):
    def test_synthetic_match_same_label(self):
        r = voice.voiceprint_match("admin", "admin")
        self.assertTrue(r["match"])
        self.assertEqual(r["score"], 1.0)
        self.assertTrue(r["synthetic_demo"])

    def test_synthetic_no_match_different_label(self):
        r = voice.voiceprint_match("admin", "someone else entirely")
        self.assertFalse(r["match"])


class AudioTests(unittest.TestCase):
    def test_analyse_wav_real_tone(self):
        info = voice.analyse_wav(make_wav())
        self.assertEqual(info["sample_rate"], 16000)
        self.assertAlmostEqual(info["duration_sec"], 1.0, places=2)
        self.assertGreater(info["rms"], 0.3)
        self.assertIsNotNone(info["dbfs"])

    def test_check_voice_message(self):
        self.assertTrue(voice.check_voice_message(12, "note.ogg")["ok"])
        self.assertFalse(voice.check_voice_message(12, "note.exe")["ok"])
        self.assertFalse(voice.check_voice_message(9999, "note.ogg")["ok"])


class EngineTests(unittest.TestCase):
    def test_missing_engine_is_reported_not_faked(self):
        with self.assertRaises(voice.VoiceEngineUnavailable):
            voice.transcribe(b"not audio", engine="nope")

    def test_process_transcript_full_pipeline(self):
        out = voice.process_transcript("hey telebot, search for example.com")
        self.assertEqual(out["intent"], "SEARCH")
        self.assertEqual(out["route_to"], "/search")
        self.assertEqual(out["slots"]["domains"], ["example.com"])
        self.assertTrue(out["segments"])
        self.assertIn("local_whisper", out["engines"])


if __name__ == "__main__":
    unittest.main()

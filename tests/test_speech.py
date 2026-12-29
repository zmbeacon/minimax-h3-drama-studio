"""Offline contract tests. System loaders and optional model SDKs are replaced by in-memory fakes."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from h3studio import speech
from h3studio.draft import create, draft
from h3studio.util import StudioError, read_json
from tests.test_media import HAS_MEDIA, wav


class SpeechAdapters(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "test voice.wav"
        speech._model.cache_clear()
        self.addCleanup(speech._model.cache_clear)
        isolated = patch.dict(
            os.environ,
            {
                "H3_QWEN_TTS": str(self.root),
                "H3_QWEN_ASR": str(self.root),
                "H3_QWEN_ALIGN": str(self.root),
            },
        )
        isolated.start()
        self.addCleanup(isolated.stop)

    def test_installed_voices_receive_text_as_data(self):
        text = '台词 " $(nothing) --flag <speak>'

        def windows(args, cwd=None):
            self.assertEqual(args[0], "powershell.exe")
            self.assertNotIn(text, args[-1])
            job = read_json(Path(cwd) / "voice.json")
            self.assertEqual(job["text"], text)
            self.assertEqual(job["locale"], "zh")
            self.assertEqual(job["rate"], -1)

        with (
            patch.object(speech, "command", side_effect=windows) as cmd,
            patch.object(speech.platform, "system", return_value="Windows"),
        ):
            speech.say_system(text, "Chinese", self.out, role="shan")
            cmd.assert_called_once()
        for name, exe in [("Darwin", "say"), ("Linux", "espeak-ng")]:
            with (
                patch.object(speech, "command") as cmd,
                patch.object(speech.platform, "system", return_value=name),
                patch("shutil.which", return_value=exe),
            ):
                speech.say_system(text, "English", self.out)
                self.assertEqual(cmd.call_args.args[0][0], exe)
                self.assertNotIn(text, cmd.call_args.args[0])
                self.assertEqual(cmd.call_args.kwargs["input_bytes"], text.encode("utf-8"))
        with (
            patch.object(speech.platform, "system", return_value="Linux"),
            patch("shutil.which", return_value=None),
        ):
            with self.assertRaises(StudioError):
                speech.say_system("Hello", "English", self.out)

    def test_missing_local_models_never_download(self):
        os.environ["H3_QWEN_TTS"] = ""
        with patch.object(speech, "_lazy") as load:
            self.assertRaises(StudioError, speech.say_qwen, "test", "English", self.out, None, "")
            load.assert_not_called()
        with patch("importlib.import_module", side_effect=ImportError("mocked")):
            self.assertRaises(StudioError, speech._lazy, "optional")
            self.assertEqual(os.environ["HF_HUB_OFFLINE"], "1")
            self.assertEqual(os.environ["TRANSFORMERS_OFFLINE"], "1")

    def test_cpu_only_and_named_voice(self):
        tts = Mock()
        tts.get_supported_speakers.return_value = ["A"]
        tts.generate_custom_voice.return_value = ([b"audio"], 24000)
        asr = Mock()
        asr.transcribe.return_value = [
            SimpleNamespace(
                text="light", time_stamps=[SimpleNamespace(text="light", start_time=0.1, end_time=0.6)]
            )
        ]
        fake = Mock()
        fake.Qwen3TTSModel.from_pretrained.return_value = tts
        fake.Qwen3ASRModel.from_pretrained.return_value = asr
        with patch.object(speech, "_lazy", return_value=fake):
            speech.say_qwen("Hello", "English", self.out, "A", "speak softly")
            fake.write.assert_called_once_with(str(self.out), b"audio", 24000)
            self.assertRaises(StudioError, speech.say_qwen, "hello", "English", self.out, "other", "")
            self.assertEqual(fake.Qwen3TTSModel.from_pretrained.call_count, 1)
            self.assertEqual(fake.Qwen3TTSModel.from_pretrained.call_args.kwargs["device_map"], "cpu")
            data = speech.transcribe(self.out, "English")
            self.assertEqual(data["words"], [{"text": "light", "start": 0.1, "end": 0.6}])
            self.assertTrue(asr.transcribe.call_args.kwargs["return_time_stamps"])
            self.assertEqual(
                fake.Qwen3ASRModel.from_pretrained.call_args.kwargs["forced_aligner_kwargs"][
                    "device_map"
                ],
                "cpu",
            )

    def test_timestamps_must_cover_words(self):
        gap = {"sha256": "a", "text": "One two.", "words": [{"text": "One", "start": 0.1, "end": 0.4}]}
        with self.assertRaises(StudioError) as e:
            speech.verify_words(gap, "One two", "a", {"frames": 100})
        self.assertEqual(e.exception.code, "LINE_MISMATCH")
        for end in [float("inf"), float("nan"), 0, True, "late"]:
            with self.assertRaises(StudioError):
                speech.verify_words(
                    {**gap, "words": [{"text": "One two", "start": 0.1, "end": end}]},
                    "One two",
                    "a",
                    {"frames": 100},
                )

    @unittest.skipUnless(HAS_MEDIA, "CPU ffmpeg")
    def test_synthesis_cache_and_rollback(self):
        data = draft("Words", seconds=2)
        shot = data["chapters"][0]["shots"][0]
        shot["speech"] = {"mode": "voiceover", "source": "system", "language": "English", "text": "Go."}
        f = create(self.root / "test", data)

        def system(text, language, path, **kwargs):
            wav(path, d=0.8, silence=text == "bad")

        with patch.object(speech, "say_system", side_effect=system) as say:
            first = speech.source_voice(f, shot)
            self.assertEqual(speech.source_voice(f, shot), first)
            self.assertEqual(say.call_count, 1)
            shot["speech"]["text"] = "bad"
            self.assertRaises(StudioError, speech.source_voice, f, shot)
            self.assertEqual(list(first.parent.iterdir()), [first])
            shot["speech"]["text"] = "back"
            self.assertNotEqual(speech.source_voice(f, shot), first)

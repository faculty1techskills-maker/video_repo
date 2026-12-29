"""Offline tests: Sarvam, Cloudflare and Telegram are replaced by stand-ins. Run: python -m unittest discover -s tests"""
import base64
import io
import json
import os
import re
import sys
import tempfile
import unittest
import wave
from datetime import datetime, time
from pathlib import Path
from unittest import mock

from openpyxl import load_workbook
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from app import __main__ as main, config, pictures, sheet, state, telegram, video, voice  # noqa: E402
from make_excel import EXAMPLE  # noqa: E402

LONG = " ".join(text for _, _, text in EXAMPLE)


class Reply:
    def __init__(self, status=200, body=None, text=None):
        self.status_code, self.ok = status, status < 400
        self.text = text if text is not None else json.dumps(body or {}, ensure_ascii=False)

    def json(self):
        return json.loads(self.text)


class World:
    """Counts what is sent to each service, and can be told to fail."""
    def __init__(self):
        self.voice, self.images, self.plans, self.sent = [], [], 0, []
        self.fail = {}
        self.updates = [{"message": {"chat": {"id": 777, "type": "private"}}}]

    def post(self, url, data=None, files=None, json=None, headers=None, timeout=None):
        for part, reply in self.fail.items():
            if part in url:
                return reply
        if "sarvam" in url:
            self.voice.append(json["text"])
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as out:
                out.setnchannels(1); out.setsampwidth(2); out.setframerate(24000)
                out.writeframes(b"\x10\x05" * int(24000 * len(json["text"]) / 13.3))
            return Reply(body={"audios": [base64.b64encode(buffer.getvalue()).decode()]})
        if "flux" in url:
            self.images.append((files["prompt"][1], sum(k.startswith("input_image") for k in files)))
            size = int(files["width"][1]), int(files["height"][1])
            buffer = io.BytesIO()
            Image.new("RGB", size, (90, 60, 120)).save(buffer, "JPEG")
            return Reply(body={"result": {"image": base64.b64encode(buffer.getvalue()).decode()}})
        if "cloudflare" in url:
            self.plans += 1
            asked = json["messages"][1]["content"]
            if "PERSON |" in asked:
                answer = "PLACE | a village in India at night\nPERSON | रवि | boy, 12, round face, blue shirt\n"
            else:
                numbers = re.findall(r"^(\d+)\. ", asked.split("Never put writing")[1], re.M)
                answer = "Here you go:\n" + "\n".join(f"**{n}** | रवि | Ravi looks at the sky, wide shot" for n in numbers[:-1])
            return Reply(body={"result": {"choices": [{"message": {"content": answer}}]}})
        method = url.rsplit("/", 1)[1]
        if method == "getUpdates":
            return Reply(body={"ok": True, "result": self.updates})
        self.sent.append((method, dict(data)))
        return Reply(body={"ok": True, "result": {}})

    def texts(self):
        return "\n".join(d.get("text") or d.get("caption") or "" for _, d in self.sent)


class Flow(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        root = Path(self.folder.name)
        self.excel, self.world = root / "stories.xlsx", World()
        self.at = datetime(2027, 1, 5, 12, 0, tzinfo=config.IST)
        keys = {k: "x" for k in config.KEYS}
        keys["TELEGRAM_BOT_TOKEN"] = "123:abc"
        self.slept = []
        patches = [
            mock.patch.dict(os.environ, keys), mock.patch("requests.post", self.world.post),
            mock.patch.object(state, "STATE", root), mock.patch.object(state, "DONE", root / "done.json"),
            mock.patch.object(state, "CHAT", root / "telegram.txt"), mock.patch.object(state, "PREVIEW", root / "preview.txt"),
            mock.patch.object(state, "FACES", root / "characters"), mock.patch.object(main, "WORK", root / "work"),
            mock.patch.object(sheet, "find_file", lambda: self.excel), mock.patch.object(main, "now", lambda: self.at),
            mock.patch("time.sleep", self.slept.append)]
        for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY"):
            os.environ.pop(name, None)
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.folder.cleanup)
        self.out = {}
        patch = mock.patch.object(main, "_output", lambda **v: self.out.update(v))
        patch.start()
        self.addCleanup(patch.stop)
        self.write([(1, "नीली रोशनी", LONG), (2, "दूसरी", LONG + " फिर सुबह हुई।")])

    def write(self, rows, **settings):
        book = load_workbook(ROOT / "stories.xlsx")
        for i, row in enumerate(rows, 2):
            for column, value in enumerate(row, 1):
                book["Stories"].cell(i, column, value)
        for row in book["Settings"].iter_rows(min_row=2, max_col=2):
            name = row[0].value.replace(" ", "_")
            if name in settings:
                row[1].value = settings[name]
        book.save(self.excel)

    def run_app(self, *args):
        with mock.patch.object(sys, "argv", ["app", *args]):
            try:
                main.main()
                return 0
            except SystemExit as stop:
                return stop.code

    def due(self, *args):
        self.assertEqual(self.run_app("due", *args), 0)
        return self.out["due"] == "true"

    def test_whole_month_flow(self):
        self.assertEqual(self.run_app("check"), 0)
        self.assertIn("2 stories ready", self.world.texts())
        self.assertIn("7:00 PM", self.world.texts())
        self.assertNotIn(b"777", state.CHAT.read_bytes())   # the chat number is not readable in the public project
        self.run_app("check")
        self.assertEqual(len(self.world.voice), 1)          # the sample is paid for once
        self.assertFalse(self.due())                        # 12:00 is too early for 7 PM
        self.at = self.at.replace(hour=17, minute=13)
        self.assertTrue(self.due())
        self.assertEqual(self.run_app("make", "--wait"), 0)
        self.assertEqual(self.slept[-1], 107 * 60)          # held until 7:00 PM
        method, sent = self.world.sent[-2]
        self.assertEqual((method, sent["caption"], sent["width"]), ("sendVideo", "🎬 Day 1: नीली रोशनी", 1080))
        self.assertIn("Only 1 story left", self.world.texts())
        self.assertFalse(self.due())                        # one a day
        self.at = self.at.replace(day=6, hour=23)           # GitHub was very late
        self.assertTrue(self.due())
        self.assertEqual(self.run_app("make", "--wait"), 0)
        self.assertIn("last story", self.world.texts())
        self.at = self.at.replace(day=7)
        self.assertFalse(self.due())
        # Next month: a new file that starts at Day 1 again.
        self.write([(1, "नया महीना", "नई कहानी शुरू होती है। " + LONG)])
        self.assertTrue(self.due())

    def test_pictures_use_the_plan_and_the_same_face(self):
        self.write([(1, "एक", LONG)], Type_of_story="One continuing story", Video_shape="Wide (normal YouTube)")
        self.run_app("make")
        prompts = [p for p, _ in self.world.images]
        self.assertEqual(sum("reference sheet" in p for p in prompts), 1)
        self.assertTrue(any("Ravi looks at the sky" in p and refs == 1 for p, refs in self.world.images))
        self.assertTrue(any(re.search("Scene: .*[\u0900-\u097f]", p) for p in prompts))  # the part the model skipped
        self.write([(1, "एक", LONG), (2, "दो", LONG + " और फिर।")], Type_of_story="One continuing story",
                   Video_shape="Wide (normal YouTube)")
        self.world.images.clear()
        self.at = self.at.replace(day=6)
        self.run_app("make")
        self.assertFalse(any("reference sheet" in p for p, _ in self.world.images))      # drawn on day 1, used again

    def test_failure_then_retry_does_not_pay_twice(self):
        self.at = self.at.replace(hour=18)
        self.world.fail["flux"] = Reply(429, text="you have used up your daily free allocation of 10,000 neurons")
        self.assertEqual(self.run_app("make", "--wait"), 1)
        self.assertIn("5:30 AM", self.world.texts())
        paid = len(self.world.voice)
        self.assertEqual(self.run_app("make", "--wait"), 1)
        self.assertEqual(self.world.texts().count("5:30 AM"), 1)    # not the same message every hour
        self.assertEqual(self.run_app("make", "--wait"), 1)
        self.assertIn("I tried 3 times", self.world.texts())
        self.assertFalse(self.due())
        self.world.fail.clear()
        self.at = self.at.replace(day=6)
        self.assertTrue(self.due())
        self.assertEqual(self.run_app("make", "--wait"), 0)
        self.assertEqual(len(self.world.voice), paid)

    def test_text_model_missing_still_makes_a_video(self):
        for model in config.TEXT_MODELS:
            self.world.fail[model] = Reply(410, text="model removed")
        self.assertEqual(self.run_app("make"), 0)

    def test_wrong_keys_are_explained(self):
        cases = [("sarvam", Reply(403, text='{"error":{"code":"invalid_api_key_error"}}'), "SARVAM_API_KEY"),
                 ("sarvam", Reply(429, text='{"error":{"code":"insufficient_quota_error"}}'), "credits are finished"),
                 ("flux", Reply(401, text='{"errors":[{"message":"Authentication error"}]}'), "CLOUDFLARE_API_TOKEN"),
                 ("flux", Reply(400, text='{"errors":[{"message":"Could not route to /accounts/x"}]}'), "CLOUDFLARE_ACCOUNT_ID")]
        for part, reply, words in cases:
            self.world.sent.clear()
            self.world.fail = {part: reply}
            self.assertEqual(self.run_app("check"), 1)
            self.assertIn(words, self.world.texts())

    def test_missing_keys_and_no_chat(self):
        with mock.patch.dict(os.environ, {"SARVAM_API_KEY": " "}):
            self.assertEqual(self.run_app("check"), 1)
            self.assertIn("SARVAM_API_KEY", self.world.texts())
            self.assertFalse(self.due())
        state.CHAT.unlink()
        self.world.updates = []
        self.assertEqual(self.run_app("check"), 1)

    def test_new_untouched_project_is_quiet(self):
        self.write([])
        with mock.patch.dict(os.environ, {k: "" for k in config.KEYS}):
            self.assertEqual(self.run_app("check"), 0)
            self.assertFalse(self.due())
        self.assertEqual(self.world.sent, [])

    def test_make_one_day_again(self):
        self.run_app("make")
        self.assertTrue(self.due("--day", "1", "--by-hand"))
        self.assertEqual(self.run_app("make", "--day", "1"), 0)
        self.assertEqual(len(state.load()["sent"]), 1)
        self.assertEqual(self.run_app("make", "--day", "9"), 1)
        self.assertIn("Day 9", self.world.texts())

    def test_fixing_a_typo_does_not_make_the_day_again(self):
        self.run_app("make")
        self.write([(1, "नीली रोशनी", LONG + " अंत।"), (2, "दूसरी", LONG + " फिर सुबह हुई।")])
        self.assertEqual(state.waiting(state.load(), sheet.load()[1])[0].day, 2)

    def test_excel_mistakes(self):
        self.write([(1, "", LONG), (2, "छोटी", "बहुत छोटी।"), (2.0, "ok", LONG), ("2", "दो बार", LONG), (" ", "बिना दिन", LONG),
                    (5, "English", "This is an English story. " * 20), (6, "लंबी", LONG * 20), (7, "खाली", None),
                    ("Day 8", "इमोजी 😀 **bold**", LONG)])
        _, stories, problems, notes = sheet.load()
        self.assertEqual([s.day for s in stories], [1, 2, 8])
        self.assertEqual(stories[2].title, "इमोजी bold")
        self.assertEqual(len(problems), 6)
        self.assertTrue(notes[0].startswith("Day 1: no title"))
        self.write([(1, "एक", LONG)], Voice="Robot")
        self.assertEqual(self.run_app("check"), 1)
        self.assertIn("'Robot' is not a choice for Voice", self.world.texts())
        self.excel.write_text("not excel")
        self.assertEqual(self.run_app("check"), 1)
        self.assertIn("could not open", self.world.texts())


class Small(unittest.TestCase):
    def test_times(self):
        for given, wanted in [("7:00 PM", time(19)), ("7 pm", time(19)), ("12:15 am", time(0, 15)), ("19:30", time(19, 30)),
                              (time(6, 5), time(6, 5)), (0.75, time(18)), ("7.30 p.m.", time(19, 30)), ("07:00:00 AM", time(7))]:
            self.assertEqual(sheet.parse_time(given), wanted, given)
        for wrong in ("evening", "25:00", "7"):
            with self.assertRaises(config.Problem):
                sheet.parse_time(wrong)

    def test_lines_keep_every_word(self):
        story = LONG + '\nक्या 3.5 किलो सोना था? "हाँ!" ' + "बहुत " * 60 + "लंबा वाक्य।"
        lines = video.split_lines(story)
        self.assertEqual("".join(" ".join(lines).split()), "".join(story.split()))
        self.assertLessEqual(max(map(len, lines)), 130)
        groups = video.group(lines, 12)
        self.assertEqual([i for g in groups for i in g], list(range(len(lines))))

    def test_every_picture_fits_the_free_limit(self):
        # 104 a picture, about 6 for each of 3 faces, 4 character sheets, and roughly 1,000 for planning
        self.assertLess(config.MAX_PICTURES * (104 + 18) + 4 * 104 + 1000, 10000)


if __name__ == "__main__":
    unittest.main()

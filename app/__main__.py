"""Commands the GitHub workflows run:
    python -m app check            read the Excel file, test the keys, tell the student on Telegram
    python -m app due              is it time to make today's video?
    python -m app make             make the next story and send it (--day 5 for one day, --wait to hold it until the time)
    python -m app demo             make a video with pretend voice and pictures, free and offline
"""
import argparse
import hashlib
import math
import os
import shutil
import sys
import time
import traceback
from datetime import datetime

from . import pictures, sheet, state, telegram, video, voice
from .config import (IST, MAX_PICTURES, MAX_TEMPO, MIN_TEMPO, ROOT, RUPEES_PER_CHAR, SECONDS_PER_PICTURE, SHAPES,
                     START_EARLY, STYLES, TRIES_PER_DAY, VOICES, WORK, Problem, missing_keys)

SAMPLE = "नमस्ते! आपकी हर कहानी इसी आवाज़ में सुनाई देगी।"


def now():
    return datetime.now(IST)


def _plural(count, word):
    return f"{count} {word}" if count == 1 else f"{count} {word[:-1] + 'ies' if word.endswith('y') else word + 's'}"


def _say(text):
    """Show a message on the GitHub run page too, for when Telegram is not connected yet."""
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as page:
            page.write(text.replace("\n", "  \n") + "\n")


def _output(**values):
    print(values)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.writelines(f"{name}={value}\n" for name, value in values.items())


def _signature(*parts):
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:16]


def _work_name(story, settings):
    """A different style, voice or shape needs new files. The time and length do not change the paid voice."""
    return _signature(story.id, settings["Picture style"], settings["Video shape"], settings["Voice"],
                      settings["Type of story"])


# ----- check -----

def _preview(settings):
    """One sample of the chosen voice and picture style, sent only when those choices or the keys change."""
    look, speaker = settings["Picture style"], settings["Voice"]
    shape = SHAPES[settings["Video shape"]]["picture"]
    mark = _signature(look, speaker, shape, *(os.environ.get(k, "").strip() for k in
                                              ("SARVAM_API_KEY", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")))
    if state.PREVIEW.exists() and state.PREVIEW.read_text().strip() == mark:
        return
    folder = WORK / "preview"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    voice.speak(SAMPLE, VOICES[speaker], folder / "voice.wav")
    voice.ffmpeg("-i", folder / "voice.wav", "-b:a", "128k", folder / "voice.mp3")
    pictures.draw(f"{STYLES[look]}.\nScene: a smiling young Indian student writes in a notebook under a big banyan tree "
                  f"at sunset.\n{pictures.RULES}", folder / "picture.jpg", shape)
    telegram.photo(folder / "picture.jpg", f"Your picture style: {look}")
    telegram.audio(folder / "voice.mp3", f"Your voice: {speaker}")
    state.PREVIEW.write_text(mark)


def check():
    missing = missing_keys()
    if len(missing) == 4 and not _any_story():
        _say("This project is not set up yet. Follow the steps on the front page.")
        return
    if missing:
        raise Problem("These keys are missing on GitHub: " + ", ".join(missing) +
                      ". Open Settings > Secrets and variables > Actions and add them with exactly these names. "
                      "Then upload your Excel file again.")
    telegram.connect()
    settings, stories, problems, notes = sheet.load()
    waiting = state.waiting(state.load(), stories)
    _preview(settings)
    lines = []
    if waiting:
        cost = sum(len(s.text) for s in waiting) * RUPEES_PER_CHAR
        clock = sheet.time_text(settings["Daily video time"])
        lines += [f"✅ {_plural(len(waiting), 'story')} ready.",
                  f"Next: Day {waiting[0].day} - {waiting[0].title}",
                  f"You will get one video every day at about {clock}.",
                  f"Pictures: {settings['Picture style']}. Voice: {settings['Voice']}.",
                  f"Sarvam voice cost for all of them: about ₹{max(math.ceil(cost), 1)}."]
    elif stories:
        lines.append("All the stories in your Excel file are already done. Add new days and upload it again.")
    elif not problems:
        lines.append("Your Excel file has no stories yet. Write them in the Stories tab and upload it again.")
    if problems:
        lines += ["", "❌ Please fix these. I will skip them until then:"] + [f"• {p}" for p in problems[:20]]
        if len(problems) > 20:
            lines.append(f"• and {len(problems) - 20} more")
    if notes:
        lines += ["", "ℹ️ Good to know:"] + [f"• {n}" for n in notes[:10]]
        if len(notes) > 10:
            lines.append(f"• and {len(notes) - 10} more like this")
    message = "\n".join(lines)
    telegram.text(message)
    _say(message)


def _any_story():
    try:
        _, stories, problems, _ = sheet.load()
        return bool(stories or problems)
    except Problem:
        return False


# ----- due -----

def _next(day=None):
    settings, stories, _, _ = sheet.load()
    data = state.load()
    if day is not None:
        story = next((s for s in stories if s.day == day), None)
        if not story:
            raise Problem(f"I could not find a correct story for Day {day} in your Excel file.")
        return settings, data, story, 0
    waiting = state.waiting(data, stories)
    return settings, data, (waiting[0] if waiting else None), max(len(waiting) - 1, 0)


def _send_time(settings, moment):
    clock = settings["Daily video time"]
    return moment.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)


def due(day=None, by_hand=False):
    """by_hand: the student pressed 'Run workflow', so the time of day does not matter."""
    if missing_keys():
        _output(due="false")
        return
    try:
        settings, data, story, _ = _next(day)
    except Problem as error:
        if by_hand:
            raise
        print(error)  # the check workflow has already told the student about it
        _output(due="false")
        return
    ready = story is not None
    if ready and not by_hand:
        moment = now()
        today = moment.date().isoformat()
        ready = (moment >= _send_time(settings, moment) - START_EARLY and data["last_day"] != today
                 and data["tries"].get(today, 0) < TRIES_PER_DAY)
    _output(due=str(ready).lower(), work=_work_name(story, settings) if story else "none")


# ----- make -----

def produce(story, settings, demo=False):
    folder = WORK / _work_name(story, settings)
    size = SHAPES[settings["Video shape"]]
    lines = video.split_lines(story.text)
    track, lengths = voice.narrate(lines, VOICES[settings["Voice"]], folder / "voice", demo)
    natural = voice.seconds(track)
    wanted = int(settings["Video length"].split()[0]) * 60
    tempo = min(max(natural / wanted, MIN_TEMPO), MAX_TEMPO)
    # Only change the speed when it really gets close to the chosen length. Otherwise keep the natural voice.
    if abs(natural / tempo - wanted) > 0.15 * wanted:
        tempo = 1.0
    final = folder / "voice" / "final.wav"
    voice.set_speed(track, final, tempo)
    lengths = [s / tempo for s in lengths]

    # Counted from the text, not the sound, so a retry always finds the same number of pictures.
    count = min(math.ceil(len(story.text) / 800 * 60 / SECONDS_PER_PICTURE), MAX_PICTURES)
    groups = video.group(lines, count)
    scenes = [" ".join(lines[i] for i in members) for members in groups]
    files = pictures.illustrate(story, scenes, settings, size["picture"], folder / "pictures", demo)
    out = folder / f"day{story.day}.mp4"
    shutil.rmtree(folder / "parts", ignore_errors=True)  # their timing depends on the chosen length
    shown = video.build(lines, lengths, groups, files, final, size["video"], settings["Subtitles"] == "Yes",
                        folder / "parts", out)
    return out, shown


def make(day=None, wait=False):
    settings, data, story, left = _next(day)
    if not story:
        raise Problem("There is no new story to make. Add more days to your Excel file and upload it.")
    today = now().date().isoformat()
    print(f"Making Day {story.day}")
    out, shown = produce(story, settings)
    if wait:
        pause = (_send_time(settings, now()) - now()).total_seconds()
        if pause > 0:
            print(f"Finished. Waiting {pause / 60:.0f} minutes to send it on time.")
            time.sleep(min(pause, START_EARLY.total_seconds()))
    telegram.video(out, f"🎬 Day {story.day}: {story.title}", shown, video.length_of(out))
    if day is None or not state.is_sent(data, story):
        data["sent"].append({"day": story.day, "title": story.title, "id": story.id, "date": today})
    if day is None:
        data["last_day"] = today
        data["tries"] = {}
    state.save(data)
    if day is None and left == 0:
        telegram.text("That was your last story. Add more days to your Excel file and upload it to get more videos.")
    elif day is None and left <= 3:
        telegram.text(f"Only {_plural(left, 'story')} left. Add more days to your Excel file soon.")


def _failed_make(error, day):
    """Count the try, and tell the student once a day (and once more when it gives up)."""
    data, today = state.load(), now().date().isoformat()
    tries = 1
    if day is None:
        tries = data["tries"].get(today, 0) + 1
        data["tries"] = {today: tries}
        state.save(data)
    reason = str(error) if isinstance(error, Problem) else "Something went wrong while making it."
    if day is not None:
        telegram.text(f"❌ I could not make the video for Day {day}. {reason}")
    elif tries == 1:
        telegram.text(f"❌ Today's video is not ready. {reason}\nI will try again by myself. "
                      f"You will not pay twice for the voice.")
    elif tries == TRIES_PER_DAY:
        telegram.text(f"❌ I tried {tries} times but could not make today's video. {reason}\n"
                      f"I will try the same story again tomorrow.")


# ----- demo -----

def demo():
    settings, stories, problems, notes = sheet.load()
    story = stories[0] if stories else sheet.Story(1, "नमूना कहानी", sheet.clean(
        "एक छोटे से गाँव में रवि नाम का लड़का रहता था। उसे तारे देखना बहुत पसंद था। एक रात उसने आसमान में नीली रोशनी देखी! "
        "वह दौड़कर खेत में पहुँचा, जहाँ एक पुरानी संदूक चमक रही थी। संदूक के अंदर उसके दादाजी की लिखी हुई एक चिट्ठी थी। "
        "चिट्ठी में लिखा था कि सच्चा खज़ाना ज्ञान है। उस दिन से रवि रोज़ पढ़ने लगा, और गाँव का पहला वैज्ञानिक बना।"))
    out, _ = produce(story, settings, demo=True)
    shutil.copy(out, ROOT / "work" / "demo.mp4")
    print("Made work/demo.mp4", f"{video.length_of(out):.0f} seconds")


def main():
    parser = argparse.ArgumentParser(prog="app")
    parser.add_argument("command", choices=["check", "due", "make", "demo"])
    parser.add_argument("--day", default="")
    parser.add_argument("--wait", action="store_true")
    parser.add_argument("--by-hand", action="store_true")
    args = parser.parse_args()
    day = None
    try:
        if args.day.strip():
            if not args.day.strip().isdigit():
                raise Problem("The day must be a number like 5.")
            day = int(args.day)
        if args.command == "check":
            check()
        elif args.command == "due":
            due(day, args.by_hand)
        elif args.command == "make":
            make(day, args.wait)
        else:
            demo()
    except Exception as error:
        if not isinstance(error, Problem):
            traceback.print_exc()
        _say(f"❌ {error}")
        try:
            if args.command == "make":
                _failed_make(error, day)
            elif args.command != "demo":
                telegram.text(f"❌ {error}" if isinstance(error, Problem) else
                              "❌ Something went wrong while reading your file. Please upload it again in a few minutes.")
        except Exception as second:  # Telegram itself may be the problem
            print("Could not send this on Telegram:", second)
        sys.exit(1)


if __name__ == "__main__":
    main()

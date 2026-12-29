"""Read stories.xlsx and explain any mistake in plain words."""
import hashlib
import re
import subprocess
import unicodedata
import zipfile
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .config import CHARS_PER_MINUTE, MAX_CHARS, MIN_CHARS, ROOT, SETTINGS, Problem


@dataclass
class Story:
    day: int
    title: str
    text: str

    @property
    def id(self):
        """The same story keeps the same id even if its day number changes."""
        return hashlib.sha256(_squash(self.text).encode()).hexdigest()[:16]

    @property
    def minutes(self):
        return len(self.text) / CHARS_PER_MINUTE


def _squash(text):
    return re.sub(r"\s+", " ", text).strip().lower()


def clean(value):
    """Drop emoji, markdown marks and invisible characters, which the voice would stumble over."""
    text = unicodedata.normalize("NFC", str(value))
    text = re.sub(r"[*_#`~|{}\\<>\[\]]", " ", text)
    # Zero-width joiners shape some Hindi letters, so they stay.
    text = "".join(c for c in text if c in "\n\u200c\u200d" or unicodedata.category(c)[0] != "C")
    text = "".join(c for c in text if unicodedata.category(c) != "So" and c != "\ufe0f")
    text = re.sub(r"[^\S\n]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def find_file():
    """Students rename files, so take whichever Excel file was uploaded last."""
    files = [p for p in ROOT.glob("*.xlsx") if not p.name.startswith("~$")]
    if not files:
        raise Problem("There is no Excel file here. Upload your stories.xlsx file on GitHub.")

    def uploaded(path):
        done = subprocess.run(["git", "log", "-1", "--format=%ct", "--", path.name],
                              cwd=ROOT, capture_output=True, text=True)
        return int(done.stdout.strip() or 0), path.stat().st_mtime
    return max(files, key=uploaded)


def parse_time(value):
    """Excel may turn '7:00 PM' into a real time, a fraction of a day, or leave it as text."""
    if isinstance(value, datetime):
        value = value.time()
    if isinstance(value, time):
        return value.replace(second=0, microsecond=0, tzinfo=None)
    if isinstance(value, timedelta):
        value = value.total_seconds() / 86400
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 1:
        minutes = round(value * 1440) % 1440
        return time(minutes // 60, minutes % 60)
    found = re.fullmatch(r"\s*(\d{1,2})(?:[:.](\d{2}))?(?::\d{2})?\s*([ap])?\.?(?:m\.?)?\s*", str(value).lower())
    if found:
        hour, minute, half = int(found[1]), int(found[2] or 0), found[3]
        if half and 1 <= hour <= 12:
            hour = hour % 12 + (12 if half == "p" else 0)
        if hour < 24 and minute < 60 and (half or found[2]):
            return time(hour, minute)
    raise Problem(f"Settings: I could not understand the Daily video time '{value}'. Write it like 7:00 PM.")


def time_text(moment):
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"


def _tab(book, name):
    for tab in book.worksheets:
        if tab.title.strip().lower() == name.lower():
            return tab
    raise Problem(f"The Excel file has no '{name}' tab. Please use the original file and do not rename its tabs.")


def _settings(book):
    given = {}
    for label, value, *_ in _tab(book, "Settings").iter_rows(min_col=1, max_col=2, values_only=True):
        if label is not None:
            given[_squash(str(label))] = value
    settings = {}
    for name, (allowed, usual) in SETTINGS.items():
        value = given.get(name.lower())
        if value is None or not str(value).strip():
            value = usual
        if allowed is None:
            settings[name] = parse_time(value)
            continue
        match = [a for a in allowed if _squash(a) == _squash(str(value))]
        if not match:
            raise Problem(f"Settings: '{value}' is not a choice for {name}. Pick one from the list: "
                          + ", ".join(allowed) + ".")
        settings[name] = match[0]
    return settings


def _day(value, row):
    try:
        number = float(str(value).lower().replace("day", "").strip())
    except ValueError:
        number = 0
    if number < 1 or number != int(number):
        raise Problem(f"Row {row}: the Day must be a number like 1, 2, 3.")
    return int(number)


def _hindi_share(text):
    letters = [c for c in text if c.isalpha()]
    return sum("\u0900" <= c <= "\u097f" for c in letters) / max(len(letters), 1)


def load(path=None):
    """Returns settings, stories in day order, problems (these days are skipped) and notes (still fine)."""
    path = path or find_file()
    try:
        book = load_workbook(path, data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, ValueError, OSError):
        raise Problem(f"I could not open {path.name}. Save it again as an Excel file (.xlsx) and upload it.")
    settings = _settings(book)
    target = int(settings["Video length"].split()[0])
    stories, problems, notes, seen = [], [], [], {}
    for row, cells in enumerate(_tab(book, "Stories").iter_rows(min_row=2, max_col=3, values_only=True), 2):
        day, title, text = (list(cells) + [None] * 3)[:3]
        title, text = clean(title or ""), clean(text or "")
        if not title and not text:
            continue
        try:
            if day is None or not str(day).strip():
                raise Problem(f"Row {row}: write the Day number.")
            day = _day(day, row)
            name = f"Day {day}"
            if not text:
                raise Problem(f"{name} (row {row}): the title is there but the story is empty.")
            if day in seen:
                raise Problem(f"{name} is written twice, in rows {seen[day]} and {row}. Give each story its own day.")
            if len(text) < MIN_CHARS:
                raise Problem(f"{name} (row {row}): the story is too short. Write at least {MIN_CHARS} letters.")
            if len(text) > MAX_CHARS:
                raise Problem(f"{name} (row {row}): the story is too long, about {len(text) / CHARS_PER_MINUTE:.0f} "
                              f"minutes. The limit is {MAX_CHARS // CHARS_PER_MINUTE} minutes. Split it into two days.")
            if _hindi_share(text) < 0.5:
                raise Problem(f"{name} (row {row}): please write the story in Hindi letters (हिंदी). "
                              f"The narrator cannot read it properly otherwise.")
        except Problem as error:
            problems.append(str(error))
            continue
        seen[day] = row
        if not title:
            title = " ".join(text.split()[:6])
            notes.append(f"{name}: no title, so I will use the first words of the story.")
        story = Story(day, " ".join(title.split()), text)
        if not 0.8 * target <= story.minutes <= 1.25 * target:
            size = "shorter" if story.minutes < target else "longer"
            notes.append(f"{name}: the story is {size} than {settings['Video length']}. "
                         f"The video will be about {_length_text(story.minutes)}.")
        stories.append(story)
    stories.sort(key=lambda s: s.day)
    return settings, stories, problems, notes


def _length_text(minutes):
    seconds = max(round(minutes * 6) * 10, 10)
    return f"{seconds // 60} min {seconds % 60} sec" if seconds >= 60 else f"{seconds} seconds"

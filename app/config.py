"""All the choices students see in stories.xlsx, and the limits behind them."""
import os
from datetime import timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
WORK = ROOT / "work"
IST = timezone(timedelta(hours=5, minutes=30))

SARVAM_MODEL = "bulbul:v4-flash"
RUPEES_PER_CHAR = 20 / 10000          # Sarvam's list price for that voice, December 2026
SAMPLE_RATE = 24000
FPS = 24
TELEGRAM_MAX_MB = 48                  # Telegram bots cannot send files over 50 MB

CHARS_PER_MINUTE = 800                # how fast the narrator reads Hindi
MIN_CHARS, MAX_CHARS = 200, 8000      # about 15 seconds to 10 minutes
MIN_TEMPO, MAX_TEMPO = 0.9, 1.15      # how far the voice may be slowed or sped up to reach the chosen length

SECONDS_PER_PICTURE = 6.5
MAX_PICTURES = 60                     # stays inside Cloudflare's free 10,000 neurons a day (about 110 a picture)
MAX_FACES = 3                         # reference pictures per scene

START_EARLY = timedelta(hours=2)      # GitHub is often late, so work starts early and the video waits
TRIES_PER_DAY = 3

IMAGE_MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
TEXT_MODELS = ["@cf/google/gemma-4-26b-a4b-it", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"]

STYLES = {
    "Indian comic": "2D Indian graphic novel illustration, bold black ink outlines, flat cel shading, rich colours, "
                    "dramatic lighting, hand-drawn paper texture",
    "Movie look (realistic)": "Photorealistic cinematic film still, natural skin and fabric detail, soft directional "
                              "light, shallow depth of field, subtle film grain",
    "Storybook painting": "Gentle hand-painted watercolour storybook illustration, soft edges, warm pastel colours, "
                          "visible paper grain",
    "3D cartoon": "Colourful 3D animated cartoon render, rounded friendly shapes, big expressive eyes, soft global "
                  "illumination, clean detailed background",
    "Anime": "Hand-drawn anime style illustration, clean line art, soft cel shading, detailed painted background, "
             "glowing atmospheric light",
}
SHAPES = {
    "Tall (Shorts and Reels)": {"video": (1080, 1920), "picture": (576, 1024)},
    "Wide (normal YouTube)": {"video": (1920, 1080), "picture": (1024, 576)},
}
VOICES = {
    "Man - dramatic storyteller": "shubh_hi_stories_dramatic",
    "Man - documentary": "mahesh_hi_documentary",
    "Woman - storyteller 1": "tanya_hi_narration",
    "Woman - storyteller 2": "roopa_hi_narration",
}
LENGTHS = [f"{n} minute{'s' if n > 1 else ''}" for n in range(1, 11)]
YES_NO = ["Yes", "No"]
KINDS = ["A new story every day", "One continuing story"]

# Setting name in the Excel file -> (allowed answers, answer used when the cell is empty)
SETTINGS = {
    "Picture style": (list(STYLES), "Indian comic"),
    "Video shape": (list(SHAPES), "Tall (Shorts and Reels)"),
    "Video length": (LENGTHS, "2 minutes"),
    "Voice": (list(VOICES), "Man - dramatic storyteller"),
    "Subtitles": (YES_NO, "Yes"),
    "Daily video time": (None, "7:00 PM"),
    "Type of story": (KINDS, "A new story every day"),
}

KEYS = ["SARVAM_API_KEY", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN", "TELEGRAM_BOT_TOKEN"]


class Problem(Exception):
    """Something the student can fix. The message is sent to them as it is."""


def key(name):
    # Copying often adds a space or a new line at the end.
    value = os.environ.get(name, "").strip()
    if not value:
        raise Problem(f"The key {name} is missing. On GitHub open Settings > Secrets and variables > Actions, "
                      f"press 'New repository secret' and add it with exactly this name.")
    return value


def missing_keys():
    return [name for name in KEYS if not os.environ.get(name, "").strip()]

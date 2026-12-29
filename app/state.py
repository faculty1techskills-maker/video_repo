"""What the program remembers between days, saved in the state folder."""
import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken

from .config import STATE, key

DONE, CHAT = STATE / "done.json", STATE / "telegram.txt"
PREVIEW, FACES = STATE / "preview.txt", STATE / "characters"


def load():
    data = {"sent": [], "last_day": "", "tries": {}}
    if DONE.exists():
        data.update(json.loads(DONE.read_text(encoding="utf-8")))
    return data


def save(data):
    STATE.mkdir(exist_ok=True)
    DONE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def is_sent(data, story):
    """A small correction to a story that was already sent must not make it again (the voice costs money)."""
    return any(s["id"] == story.id or (s["day"] == story.day and s["title"] == story.title) for s in data["sent"])


def waiting(data, stories):
    return [s for s in stories if not is_sent(data, s)]


# The project is public, so the Telegram chat number is stored locked. Only the bot's own token opens it.
def _lock():
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key("TELEGRAM_BOT_TOKEN").encode()).digest()))


def saved_chat():
    try:
        return _lock().decrypt(CHAT.read_bytes().strip()).decode()
    except (FileNotFoundError, InvalidToken):  # not connected yet, or the student made a new bot
        return None


def save_chat(chat):
    STATE.mkdir(exist_ok=True)
    CHAT.write_bytes(_lock().encrypt(chat.encode()))

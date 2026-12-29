"""Talk to the student through their own Telegram bot."""
import time

import requests

from . import state
from .config import Problem, key


def _call(method, files=None, **data):
    url = f"https://api.telegram.org/bot{key('TELEGRAM_BOT_TOKEN')}/{method}"
    for attempt in range(5):
        for handle in (files or {}).values():
            handle.seek(0)
        try:
            reply = requests.post(url, data=data, files=files, timeout=600)
            answer = reply.json()
        except (requests.ConnectionError, ValueError):
            time.sleep(5 * (attempt + 1))
            continue
        except requests.RequestException as error:
            # The address contains the token, so the original message is not passed on.
            raise RuntimeError(f"Telegram {method}: {type(error).__name__}") from None
        if answer.get("ok"):
            return answer["result"]
        if reply.status_code == 429:
            time.sleep(answer.get("parameters", {}).get("retry_after", 30) + 1)
        elif reply.status_code in (401, 404):
            raise Problem("Telegram did not accept TELEGRAM_BOT_TOKEN. Copy the token from @BotFather again and "
                          "update the secret on GitHub.")
        elif reply.status_code == 403:
            raise Problem("Your Telegram bot is blocked. Open the bot in Telegram and press Start.")
        elif reply.status_code < 500:
            raise RuntimeError(f"Telegram {method}: {answer.get('description')}")
        else:
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Telegram {method} kept failing")


def connect():
    """Find the student's chat: the private chat that last wrote to the bot. Saved after the first time."""
    chat = state.saved_chat()
    if chat:
        return chat
    for update in reversed(_call("getUpdates")):
        source = (update.get("message") or {}).get("chat", {})
        if source.get("type") == "private":
            state.save_chat(str(source["id"]))
            return str(source["id"])
    raise Problem("I could not find you on Telegram. Open your bot in Telegram, press Start, send it 'hi', "
                  "then upload your Excel file again.")


def text(message):
    for start in range(0, len(message), 4000):
        _call("sendMessage", chat_id=connect(), text=message[start:start + 4000])


def photo(path, caption):
    with open(path, "rb") as handle:
        _call("sendPhoto", files={"photo": handle}, chat_id=connect(), caption=caption[:1000])


def audio(path, caption):
    with open(path, "rb") as handle:
        _call("sendAudio", files={"audio": handle}, chat_id=connect(), caption=caption[:1000], title="Voice sample")


def video(path, caption, size, seconds):
    with open(path, "rb") as handle:
        _call("sendVideo", files={"video": handle}, chat_id=connect(), caption=caption[:1000], width=size[0],
              height=size[1], duration=round(seconds), supports_streaming="true")

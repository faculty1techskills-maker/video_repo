"""Plan the scenes and draw them, both on Cloudflare's free daily allowance."""
import base64
import hashlib
import io
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from PIL import Image, ImageDraw

from . import state
from .config import IMAGE_MODEL, MAX_FACES, STYLES, TEXT_MODELS, Problem, key

SAFE = "A quiet empty room with soft window light, no people"
RULES = "Single full-bleed picture, no borders. No text, letters, captions, watermark or speech bubbles."
SCENES_PER_REQUEST = 10
MAX_CAST = 4
KEY_ERRORS = ("could not route", "invalid request headers", "authentication error")


def _cloudflare(model, timeout=180, **body):
    url = f"https://api.cloudflare.com/client/v4/accounts/{key('CLOUDFLARE_ACCOUNT_ID')}/ai/run/{model}"
    reply = None
    for attempt in range(5):
        try:
            reply = requests.post(url, headers={"Authorization": f"Bearer {key('CLOUDFLARE_API_TOKEN')}"},
                                  timeout=timeout, **body)
        except requests.RequestException:
            time.sleep(2 ** attempt * 2)
            continue
        if reply.status_code == 429 and "daily free allocation" in reply.text:
            raise Problem("Today's free picture limit on Cloudflare is used up. It starts again at 5:30 AM, "
                          "and I will continue from the pictures that are already done.")
        said = reply.text[:500].lower() if not reply.ok else ""
        if reply.status_code in (401, 403) or any(sign in said for sign in KEY_ERRORS):
            raise Problem("Cloudflare did not accept your keys. Check CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN: "
                          "copy both again from the 'Use REST API' page and update the secrets on GitHub.")
        if reply.status_code == 429 or reply.status_code >= 500:
            time.sleep(2 ** attempt * 2)
            continue
        return reply
    raise RuntimeError(f"Cloudflare is not answering right now ({reply.status_code if reply is not None else 'no reply'})")


# ----- Planning -----

def ask(system, user):
    """Ask the free text model. The second one is used if the first is removed or returns nothing."""
    problem = "no answer"
    for model in TEXT_MODELS:
        try:
            reply = _cloudflare(model, json={"max_tokens": 4000, "temperature": 0.4, "messages": [
                {"role": "system", "content": system}, {"role": "user", "content": user}]})
            if not reply.ok:
                problem = f"{reply.status_code} {reply.text[:200]}"
                continue
            result = reply.json()["result"]
            answer = result.get("response") or (result.get("choices") or [{}])[0].get("message", {}).get("content")
            answer = re.sub(r"(?s)<think>.*?</think>", "", str(answer or "")).strip()
            if answer:
                return answer
        except (KeyError, ValueError, RuntimeError) as error:
            problem = str(error)
    print("The text model gave no usable answer:", problem)
    return ""


def _fields(answer, count):
    """Lines like 'a | b | c', whatever bullets or stars the model adds around them."""
    for line in answer.splitlines():
        parts = [p.strip(" *`-") for p in line.strip().strip("|").split("|")]
        if len(parts) >= count:
            yield parts[:count - 1] + [" ".join(parts[count - 1:])]


def _short(text, limit):
    """Trim to a limit at a word, so one long answer cannot push the rest out of the prompt."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0]


def plan(story, scenes, remembered):
    """Returns the place, the characters {name: look} and one (names, picture description) for each scene."""
    known = "".join(f"\nPERSON | {name} | {look}" for name, look in remembered.items())
    answer = ask(
        "You prepare illustrations for a Hindi story. Reply only with lines in the format asked for, no other words.",
        f"Read this story and reply in English with:\nPLACE | the place, time period and mood in one short phrase\n"
        f"PERSON | name exactly as written in the story | age, gender, face, hair, clothes with colours\n"
        f"Write one PERSON line for each main character, {MAX_CAST} at most. Everyone is fully clothed. If the story "
        f"does not say how someone looks, decide it yourself."
        + (f"\nThese people were drawn before. If one of them is in this story, repeat their line exactly:{known}"
           if known else "")
        + f"\n\nTITLE: {story.title}\nSTORY:\n{story.text}")
    place, cast = "India", {}
    for kind, *rest in _fields(answer, 2):
        if kind.upper().endswith("PLACE"):
            place = _short(rest[0], 200)
    for kind, name, look in _fields(answer, 3):
        if kind.upper().endswith("PERSON") and name and look and len(cast) < MAX_CAST:
            cast[name] = remembered.get(name) or _short(look, 220)

    shots = {}
    for first in range(0, len(scenes), SCENES_PER_REQUEST):
        part = scenes[first:first + SCENES_PER_REQUEST]
        numbered = "\n".join(f"{first + i + 1}. {text}" for i, text in enumerate(part))
        answer = ask(
            "You turn parts of a Hindi story into picture descriptions for an illustrator. Reply only with lines in "
            "the format asked for, no other words.",
            f"PLACE: {place}\nPEOPLE: {', '.join(cast) or 'none named'}\nWHOLE STORY:\n{story.text}\n\n"
            f"Describe one picture for each numbered part below. Write exactly {len(part)} lines, each like this:\n"
            f"number | names of the people in the picture, copied from PEOPLE, or none | one English sentence saying "
            f"what we see: the action, expression, surroundings and camera view\n"
            f"Change the camera view often. Never put writing, signs or gore in a picture.\n\n{numbered}")
        for number, names, seen in _fields(answer, 3):
            digits = re.sub(r"\D", "", number)
            if digits and first < int(digits) <= first + len(part) and seen:
                who = [name for name in cast if name.lower() in names.lower()]
                shots[int(digits) - 1] = (who[:MAX_FACES], _short(seen, 500))
    # If the model skipped a part, draw the story text itself for that part.
    return place, cast, [shots.get(i, ([], _short(text, 400))) for i, text in enumerate(scenes)]


# ----- Drawing -----

def _reference(path):
    """Reference pictures must be smaller than 512x512."""
    image = Image.open(path).convert("RGB")
    image.thumbnail((511, 511))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=92)
    return buffer.getvalue()


def _flux(prompt, path, size, faces=()):
    for wording, pictures in ((prompt, faces), (SAFE + ". " + prompt.splitlines()[0], ())):
        form = {"prompt": (None, wording[:2048]), "width": (None, str(size[0])), "height": (None, str(size[1]))}
        for i, face in enumerate(pictures):
            form[f"input_image_{i}"] = (f"face{i}.jpg", _reference(face), "image/jpeg")
        reply = _cloudflare(IMAGE_MODEL, files=form)
        if reply.status_code == 400:
            # The picture filter refused these words. Use a calm empty scene instead of stopping the whole video.
            print("Cloudflare refused one picture:", reply.text[:200])
            continue
        if not reply.ok:
            raise RuntimeError(f"Cloudflare {reply.status_code}: {reply.text[:300]}")
        path.write_bytes(base64.b64decode(reply.json()["result"]["image"]))
        return
    raise RuntimeError("Cloudflare refused to draw a picture")


def _pretend(path, size, label):
    seed = hashlib.md5(label.encode()).digest()
    image = Image.new("RGB", size, (40 + seed[0] % 120, 40 + seed[1] % 120, 60 + seed[2] % 120))
    draw = ImageDraw.Draw(image)
    w, h = size
    draw.ellipse((w // 2 - 150, h // 2 - 150, w // 2 + 150, h // 2 + 150), outline="white", width=10)
    draw.text((w // 2 - 30, h // 2 - 25), label, fill="white", font_size=48)
    image.save(path, "JPEG")


def draw(prompt, path, size, faces=(), demo=False, label="?"):
    path = Path(path)
    if path.exists():
        return
    temp = path.with_suffix(".tmp")
    _pretend(temp, size, label) if demo else _flux(prompt, temp, size, faces)
    temp.replace(path)


def _face_file(folder, name, style):
    return folder / (hashlib.md5(f"{name}|{style}".encode()).hexdigest()[:12] + ".jpg")


def illustrate(story, scenes, settings, size, folder, demo=False):
    """Draw one picture per scene, keeping each character's face the same. Returns the files in order."""
    folder.mkdir(parents=True, exist_ok=True)
    style = STYLES[settings["Picture style"]]
    continuing = settings["Type of story"] == "One continuing story"
    faces = state.FACES if continuing else folder / "faces"
    faces.mkdir(parents=True, exist_ok=True)
    book = faces / "names.json"
    remembered = json.loads(book.read_text(encoding="utf-8")) if continuing and book.exists() else {}

    saved = folder / "plan.json"
    if saved.exists():
        place, cast, shots = json.loads(saved.read_text(encoding="utf-8"))
    else:
        place, cast, shots = (("Demo", {}, [([], text) for text in scenes]) if demo
                              else plan(story, scenes, remembered))
        saved.write_text(json.dumps([place, cast, shots], ensure_ascii=False, indent=1), encoding="utf-8")

    used = {name for who, _ in shots for name in who}
    for name in used:
        draw(f"{style}\nCharacter reference sheet: one person, full body front view on the left and a head-and-shoulders "
             f"close-up on the right, plain light grey background. {cast[name]}. {RULES}",
             _face_file(faces, name, style), (1024, 576), demo=demo, label="face")
    if continuing and used and not demo:
        remembered.update({name: cast[name] for name in used})
        book.write_text(json.dumps(remembered, ensure_ascii=False, indent=1), encoding="utf-8")

    def one(index):
        who, seen = shots[index]
        lines = [f"{style}.", f"Scene: {seen.rstrip('. ')}.", f"Place: {place}."]
        if who:
            lines.append("People in this picture, drawn exactly like their reference picture (same face, hair, clothes):")
            lines += [f"- reference picture {i} is {cast[name]}" for i, name in enumerate(who, 1)]
        lines.append(RULES)
        path = folder / f"scene{index:02d}.jpg"
        draw("\n".join(lines), path, size, [_face_file(faces, name, style) for name in who], demo, str(index + 1))
        return path
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(one, range(len(shots))))

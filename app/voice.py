"""Hindi narration from Sarvam. Finished parts stay on disk, so a retry never pays twice."""
import base64
import subprocess
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests

from .config import CHARS_PER_MINUTE, SAMPLE_RATE, SARVAM_MODEL, Problem, key

PASSAGE_CHARS = 1200
PAUSE = 0.25


def ffmpeg(*args):
    done = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError("ffmpeg failed: " + done.stderr[-600:])


def _sarvam(text, speaker, path):
    for attempt in range(5):
        try:
            reply = requests.post(
                "https://api.sarvam.ai/text-to-speech", headers={"api-subscription-key": key("SARVAM_API_KEY")},
                json={"text": text, "language_code": "hi-IN", "model": SARVAM_MODEL, "speaker": speaker,
                      "speech_sample_rate": SAMPLE_RATE, "output_audio_codec": "wav"}, timeout=120)
        except requests.RequestException:
            time.sleep(2 ** attempt * 2)
            continue
        said = "" if reply.ok else reply.text[:500].lower()
        if reply.status_code == 402 or "insufficient" in said or "credit" in said:
            raise Problem("Your Sarvam credits are finished. Add credits at dashboard.sarvam.ai.")
        if reply.status_code in (401, 403):
            raise Problem("Sarvam did not accept SARVAM_API_KEY. Copy the key from dashboard.sarvam.ai again and "
                          "update the secret on GitHub.")
        if reply.status_code == 429 or reply.status_code >= 500:
            time.sleep(2 ** attempt * 2)
            continue
        if not reply.ok:
            raise RuntimeError(f"Sarvam {reply.status_code}: {reply.text[:300]}")
        raw = path.with_suffix(".raw.wav")
        raw.write_bytes(b"".join(base64.b64decode(part) for part in reply.json()["audios"]))
        ffmpeg("-i", raw, "-ac", "1", "-ar", SAMPLE_RATE, "-c:a", "pcm_s16le", path)
        raw.unlink()
        return
    raise RuntimeError("Sarvam is not answering right now")


def _pretend(text, path):
    seconds = max(len(text) / CHARS_PER_MINUTE * 60, 1)
    ffmpeg("-f", "lavfi", "-i", f"sine=frequency=180:duration={seconds:.2f}", "-ac", "1", "-ar", SAMPLE_RATE,
           "-af", "volume=0.1", "-c:a", "pcm_s16le", path)


def speak(text, speaker, path, demo=False):
    path = Path(path)
    if not path.exists():
        temp = path.with_suffix(".tmp.wav")
        _pretend(text, temp) if demo else _sarvam(text, speaker, temp)
        temp.replace(path)


def _quiet_spot(samples, target, floor):
    """Move a cut to the quietest 20 ms nearby, so it lands in a pause and not inside a word."""
    window, reach = SAMPLE_RATE // 50, int(SAMPLE_RATE * 0.8)
    target = max(target, floor)
    spots = range(max(target - reach, floor), min(target + reach, len(samples) - window), window)
    energy = lambda s: int(np.abs(samples[s:s + window].astype(np.int32)).sum())
    return min(spots, key=energy) + window // 2 if len(spots) else min(target, len(samples))


def _write(path, samples):
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(samples.tobytes())


def _read(path):
    with wave.open(str(path), "rb") as source:
        return np.frombuffer(source.readframes(source.getnframes()), dtype=np.int16)


def seconds(path):
    with wave.open(str(path), "rb") as source:
        return source.getnframes() / source.getframerate()


def narrate(lines, speaker, folder, demo=False):
    """Voice the whole story in passages, so the tone carries across lines.
    Returns the joined track and how long each line lasts."""
    folder.mkdir(parents=True, exist_ok=True)
    groups = []
    for line in lines:
        if groups and sum(map(len, groups[-1])) + len(line) <= PASSAGE_CHARS:
            groups[-1].append(line)
        else:
            groups.append([line])
    paths = [folder / f"passage{i:02d}.wav" for i in range(len(groups))]
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda job: speak(" ".join(job[0]), speaker, job[1], demo), zip(groups, paths)))

    pieces, lengths = [], []
    pause = np.zeros(int(SAMPLE_RATE * PAUSE), dtype=np.int16)
    for group, path in zip(groups, paths):
        samples, start, spoken = _read(path), 0, 0
        total = sum(map(len, group))
        for index, line in enumerate(group):
            spoken += len(line)
            last = index == len(group) - 1
            end = len(samples) if last else _quiet_spot(samples, len(samples) * spoken // total,
                                                        min(start + SAMPLE_RATE, len(samples)))
            lengths.append((max(end - start, 0) + (len(pause) if last else 0)) / SAMPLE_RATE)
            start = end
        pieces += [samples, pause]
    track = folder / "joined.wav"
    _write(track, np.concatenate(pieces))
    return track, lengths


def set_speed(track, out, tempo):
    ffmpeg("-i", track, "-filter:a", f"atempo={tempo:.5f}", "-c:a", "pcm_s16le", out)

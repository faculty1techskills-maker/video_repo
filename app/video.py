"""Join pictures, voice and Hindi subtitles into one video that fits Telegram."""
import re
import subprocess
from pathlib import Path

from .config import FPS, TELEGRAM_MAX_MB
from .voice import ffmpeg

FONT = "Noto Sans Devanagari"
FULL_SIZE_KBPS = 900


def split_lines(text, longest=110):
    """Break a story into spoken lines: whole sentences, with long ones cut at a comma or a space."""
    lines = []
    for sentence in re.split(r"""(?:(?<=[।॥?!])|(?<=[।॥?!]["”’]))(?!["”’।॥?!])\s*|(?<=\.)\s+|\n""", text):
        sentence = sentence.strip()
        if not re.search(r"\w", sentence):
            continue
        while len(sentence) > longest:
            cut = max(sentence.rfind(mark, 40, longest) for mark in ",;:–—")
            cut = cut + 1 if cut > 0 else sentence.rfind(" ", 40, longest)
            if cut <= 0:
                break
            lines.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if lines and len(sentence) < 20 and len(lines[-1]) + len(sentence) < longest:
            lines[-1] += " " + sentence
        elif sentence:
            lines.append(sentence)
    return lines


def group(lines, count):
    """Share the lines between the pictures so each stays on screen for about the same time."""
    count = max(1, min(count, len(lines)))
    total, spoken, groups = sum(map(len, lines)), 0, [[] for _ in range(count)]
    for index, line in enumerate(lines):
        middle = spoken + len(line) / 2
        groups[min(int(middle / total * count), count - 1)].append(index)
        spoken += len(line)
    return [g for g in groups if g]


def _stamp(seconds):
    cs = round(seconds * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _wrap(text, limit):
    rows, row = [], ""
    for word in text.split():
        if row and len(row) + len(word) + 1 > limit:
            rows.append(row)
            row = word
        else:
            row = f"{row} {word}".strip()
    return rows + [row] if row else rows


def _subtitles(path, lines, lengths, size):
    width, height = size
    tall = height > width
    font, limit, y = (72, 24, 0.78) if tall else (54, 46, 0.9)
    events, clock = [], 0.0
    for line, seconds in zip(lines, lengths):
        rows = _wrap(line, limit)
        total, cursor = sum(map(len, rows)) or 1, clock
        for row in rows:
            end = cursor + seconds * len(row) / total
            events.append(f"Dialogue: 0,{_stamp(cursor)},{_stamp(end)},Default,,0,0,0,,"
                          rf"{{\an5\pos({width // 2},{int(height * y)})}}{row}")
            cursor = end
        clock += seconds
    path.write_text(
        f"[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nPlayResX: {width}\nPlayResY: {height}\n"
        "ScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
        "Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{FONT},{font},&H00FFFFFF,&H00FFFFFF,&H00101010,&H00000000,1,0,0,0,100,100,0,0,1,5,0,5,0,0,0,1"
        "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events) + "\n", encoding="utf-8-sig")


def length_of(path):
    done = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1",
                           str(path)], capture_output=True, text=True, check=True)
    return float(done.stdout)


def build(lines, lengths, groups, pictures, track, size, subtitles, folder, out):
    """Slow zoom over each picture, then subtitles and sound in one last pass."""
    folder.mkdir(parents=True, exist_ok=True)
    width, height = size
    clock, shown, parts = 0.0, 0, []
    for index, (members, picture) in enumerate(zip(groups, pictures)):
        clock += sum(lengths[i] for i in members)
        # Counted from the running total, so picture and voice never drift apart.
        frames = max(round(clock * FPS) - shown, 2)
        shown += frames
        part = folder / f"part{index:02d}.mp4"
        parts.append(part)
        if part.exists():
            continue
        zoom = f"1+{0.15 / frames:.6f}*on" if index % 2 == 0 else f"1.15-{0.15 / frames:.6f}*on"
        temp = folder / "part.tmp.mp4"
        ffmpeg("-i", picture, "-vf",
               f"crop='min(iw,ih*{width}/{height})':'min(ih,iw*{height}/{width})',scale={width * 3 // 2}:{height * 3 // 2},"
               f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={FPS},"
               "format=yuv420p", "-frames:v", frames, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", temp)
        temp.replace(part)
    listing = folder / "parts.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    joined = folder / "joined.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", joined)

    filters = []
    if subtitles:
        _subtitles(folder / "text.ass", lines, lengths, size)
        filters.append(f"ass={(folder / 'text.ass').as_posix()}")
    seconds = length_of(track)
    kbps = min(int(TELEGRAM_MAX_MB * 8192 / seconds - 140), 4000)
    if kbps < FULL_SIZE_KBPS:  # long videos: a smaller picture looks better than a blurry large one
        size = (width * 2 // 3, height * 2 // 3)
        filters.append(f"scale={size[0]}:{size[1]}")
    filters.append("format=yuv420p")
    for _ in range(4):
        ffmpeg("-i", joined, "-i", track, "-vf", ",".join(filters), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100",
               "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium", "-b:v", f"{kbps}k",
               "-maxrate", f"{int(kbps * 1.4)}k", "-bufsize", f"{kbps * 2}k", "-r", FPS, "-c:a", "aac", "-b:a", "128k",
               "-movflags", "+faststart", "-shortest", out)
        if Path(out).stat().st_size <= TELEGRAM_MAX_MB * 1024 * 1024:
            return size
        kbps = int(kbps * 0.8)
    raise RuntimeError("The video is too big for Telegram")

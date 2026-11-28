"""ffmpeg finishing: 1080x1920 H.264/AAC Reel, optional hook text for the first seconds, cover frame."""
from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

from .common import FONT


def _run(cmd: list[str]) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {p.stderr[-1500:]}")
    return p.stdout


def probe(path: Path) -> dict:
    out = _run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    info = json.loads(out)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    return {
        "duration": float(info["format"].get("duration", 0)),
        "width": v.get("width"), "height": v.get("height"),
        "has_audio": any(s["codec_type"] == "audio" for s in info["streams"]),
    }


def _esc(text: str) -> str:
    # drawtext escaping: backslash, colon, quote, percent
    return (text.replace("\\", "\\\\").replace(":", "\\:")
                .replace("'", "’").replace("%", "\\%"))


def finish(src: Path, dest: Path, hook_text: str | None = None, hook_seconds: float = 2.2) -> dict:
    info = probe(src)
    vf = ["scale=1080:1920:force_original_aspect_ratio=increase", "crop=1080:1920", "fps=30", "setsar=1"]
    if hook_text:
        lines = textwrap.wrap(hook_text.strip(), width=18)[:3]
        for i, line in enumerate(lines):
            y = f"h*0.16+{i}*96"
            alpha = f"if(lt(t,{hook_seconds - 0.3}),1,max(0,({hook_seconds}-t)/0.3))"
            vf.append(
                f"drawtext=fontfile='{FONT}':text='{_esc(line)}':fontsize=78:fontcolor=white"
                f":borderw=6:bordercolor=black@0.85:x=(w-text_w)/2:y={y}"
                f":alpha='{alpha}':enable='lt(t,{hook_seconds})'"
            )
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src)]
    if not info["has_audio"]:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest"]
    cmd += ["-vf", ",".join(vf), "-map", "0:v:0", "-map", "0:a:0" if info["has_audio"] else "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(dest)]
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run(cmd)
    return probe(dest)


def cover_frame(src: Path, dest: Path, at: float = 1.0) -> Path:
    _run(["ffmpeg", "-y", "-v", "error", "-ss", str(at), "-i", str(src), "-frames:v", "1", "-q:v", "2", str(dest)])
    return dest

"""Two stages with a human approval in between.

render:  plans/queue.json -> Higgsfield video -> ffmpeg finish -> data/outbox/<id>/{final.mp4,cover.jpg,meta.json}
         (the agent then uploads them to the Approval Board and marks them "pending")
publish: an APPROVED video file -> public hosting -> Instagram Reel
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .common import DATA, PLANS, WORK, Store, brand, load_json, now_iso, save_json, settings
from . import edit

QUEUE = PLANS / "queue.json"
OUTBOX = DATA / "outbox"
REQUIRED = ["id", "format", "concept", "prompt", "caption"]


def validate_item(it: dict) -> list[str]:
    errs = [f"missing {k}" for k in REQUIRED if not it.get(k)]
    if it.get("format") and it["format"] not in brand()["formats"]:
        errs.append(f"unknown format {it['format']}")
    if len(it.get("caption", "")) > 2200:
        errs.append("caption > 2200 chars")
    if it.get("hook_text") and len(it["hook_text"].split()) > 7:
        errs.append("hook_text > 7 words")
    if len(it.get("prompt", "")) > 2400:
        errs.append("prompt > 2400 chars")
    if not re.fullmatch(r"[a-z0-9-]{3,60}", it.get("id", "")):
        errs.append("id must be lowercase-kebab, 3-60 chars")
    return errs


def load_queue() -> list[dict]:
    return load_json(QUEUE, [])


def validate_queue() -> list[str]:
    st, out, seen = Store(), [], set()
    for it in load_queue():
        errs = validate_item(it)
        prev = st.get(it.get("id", ""))
        if it.get("id") in seen or (prev and prev["status"] in ("published", "rendered")):
            errs.append("duplicate id")
        seen.add(it.get("id"))
        out += [f"{it.get('id')}: {e}" for e in errs]
    return out


def current_slot() -> str:
    cfg = settings()
    now = datetime.now(ZoneInfo(cfg["timezone"]))
    mins = now.hour * 60 + now.minute
    def m(s):
        h, mm = map(int, s.split(":"))
        return h * 60 + mm
    return min(cfg["post_slots_local"], key=lambda s: abs(m(s) - mins))


def build_args(model_args: dict, it: dict, model: str) -> dict:
    args = dict(model_args)
    args["prompt"] = it["prompt"]
    dur = int(it.get("duration") or brand()["formats"][it["format"]].get("duration", 8))
    if "seedance" in model:
        args["duration"] = max(4, min(dur, 30))
    elif "kling" in model:
        args["duration"] = max(3, min(dur, 15))
    else:
        args["duration"] = dur
    return args


def _generate(it: dict, rec: dict, work: Path, dry_run: bool) -> Path:
    raw = work / "raw.mp4"
    if dry_run:
        edit._run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=720x1280:d=6:r=24",
                   "-f", "lavfi", "-i", "sine=f=440:d=6", "-shortest", str(raw)])
        rec.update(model="dry-run", cost_usd=0, generated_at=now_iso())
        return raw
    from .higgsfield import Higgsfield, HiggsfieldError, download
    cfg, st = settings(), Store()
    hf, h = Higgsfield(), cfg["higgsfield"]
    last_err = None
    for model, margs in [(h["primary_model"], h["primary_args"]), (h["fallback_model"], h["fallback_args"])]:
        args = build_args(margs, it, model)
        try:
            cost = hf.estimate(model, args)
            if cost > cfg["max_cost_per_video_usd"]:
                last_err = f"{model} estimate ${cost} over per-video cap"
                continue
            if st.spent_today_usd() + cost > cfg["daily_budget_usd"]:
                raise SystemExit(f"Daily budget ${cfg['daily_budget_usd']} would be exceeded.")
            rid, url = hf.generate_video(model, args, h["poll_timeout_s"], idem=f"{it['id']}-{model}")
            rec.update(model=model, model_args=args, hf_request_id=rid, hf_video_url=url,
                       cost_usd=cost, generated_at=now_iso())
            return download(url, raw)
        except HiggsfieldError as e:
            last_err = str(e)
    raise RuntimeError(f"all models failed: {last_err}")


def render_next(dry_run: bool = False) -> dict:
    """Make the next queued idea into a finished Reel in data/outbox/<id>/. Does NOT post."""
    st, queue = Store(), load_queue()
    if not queue:
        raise SystemExit("Queue is empty: write plans/queue.json first (see AGENT_PLAYBOOK.md).")
    it = queue[0]
    if errs := validate_item(it):
        raise SystemExit(f"Invalid plan item {it.get('id')}: {errs}")
    rec = {**{k: v for k, v in it.items() if not k.startswith("_")},
           "status": "generating", "created_at": now_iso(), "trial": bool(it.get("trial"))}
    st.upsert(rec)
    work = WORK / it["id"]
    work.mkdir(parents=True, exist_ok=True)
    try:
        raw = _generate(it, rec, work, dry_run)
        out = OUTBOX / it["id"]
        out.mkdir(parents=True, exist_ok=True)
        info = edit.finish(raw, out / "final.mp4", it.get("hook_text"))
        edit.cover_frame(out / "final.mp4", out / "cover.jpg", at=min(2.5, info["duration"] / 2))
        rec.update(duration_s=round(info["duration"], 2), status="rendered", rendered_at=now_iso())
        save_json(out / "meta.json", {k: rec.get(k) for k in (
            "id", "format", "hook_style", "concept", "hook_text", "caption", "trial", "rationale",
            "duration_s", "model", "cost_usd", "prompt")})
        st.upsert(rec)
        save_json(QUEUE, queue[1:])
        return rec
    except BaseException as e:
        rec.update(status="failed", error=str(e)[:800])
        st.upsert(rec)
        rest = queue[1:] + ([{**it, "_retried": True}] if not it.get("_retried") else [])
        save_json(QUEUE, rest)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


def render(n: int, dry_run: bool = False) -> list[dict]:
    done, errors = [], []
    for _ in range(n):
        if not load_queue():
            break
        try:
            done.append(render_next(dry_run))
        except SystemExit:
            raise
        except Exception as e:  # keep going: one bad idea shouldn't sink the batch
            errors.append(str(e)[:300])
    if errors:
        print(json.dumps({"render_errors": errors}, indent=2))
    return done


def finish_raw(pid: str, raw: Path, hook_text: str | None) -> tuple[Path, Path]:
    """Format an uploaded clip (e.g. made by hand in the Higgsfield app) into a finished Reel + cover."""
    out = OUTBOX / pid
    out.mkdir(parents=True, exist_ok=True)
    info = edit.finish(raw, out / "final.mp4", hook_text)
    edit.cover_frame(out / "final.mp4", out / "cover.jpg", at=min(2.5, info["duration"] / 2))
    return out / "final.mp4", out / "cover.jpg"


def publish(pid: str, video: Path, caption: str | None = None, trial: bool | None = None,
            cover: Path | None = None, raw: bool = False, hook_text: str | None = None) -> dict:
    """Post an approved video. Caption/trial overrides come from the Approval Board.
    raw=True: the file is an unedited clip; format it and burn in the hook text first."""
    if raw:
        video, cover = finish_raw(pid, video, hook_text)
    from .higgsfield import Higgsfield
    from .instagram import Instagram
    st = Store()
    rec = st.get(pid) or {"id": pid}
    if rec.get("status") == "published":
        raise SystemExit(f"{pid} is already published: {rec.get('permalink')}")
    if st.published_last_24h() >= 50:
        raise SystemExit("Safety cap: 50 posts / 24h.")
    caption = caption or rec.get("caption")
    if not caption:
        raise SystemExit("No caption.")
    trial = rec.get("trial", False) if trial is None else trial
    info = edit.probe(video)
    hf = Higgsfield()
    video_url = hf.upload(video, "video/mp4")
    cover_url = None
    if cover and cover.exists():
        cover_url = hf.upload(cover, "image/jpeg")
    pub = Instagram().post_reel(video_url, caption, cover_url, trial=trial)
    rec.update(status="published", published_at=now_iso(), slot=current_slot(), caption=caption,
               trial=trial, duration_s=rec.get("duration_s") or round(info["duration"], 2), **pub)
    st.upsert(rec)
    shutil.rmtree(OUTBOX / pid, ignore_errors=True)
    return rec

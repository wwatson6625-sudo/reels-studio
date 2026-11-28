"""Plan queue -> Higgsfield generation -> ffmpeg finish -> host -> Instagram publish."""
from __future__ import annotations

import re
import shutil
from datetime import datetime
from zoneinfo import ZoneInfo

from .common import PLANS, WORK, Store, brand, load_json, now_iso, save_json, settings
from . import edit

QUEUE = PLANS / "queue.json"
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
        if it.get("id") in seen or (st.get(it.get("id", "")) and st.get(it["id"])["status"] == "published"):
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


def produce_and_post(dry_run: bool = False) -> dict:
    """Take the next queued idea, make it, post it. One call = one Reel."""
    cfg, st = settings(), Store()
    queue = load_queue()
    if not queue:
        raise SystemExit("Queue is empty: the agent must write plans/queue.json first (see AGENT_PLAYBOOK.md).")
    it = queue[0]
    errs = validate_item(it)
    if errs:
        raise SystemExit(f"Invalid plan item {it.get('id')}: {errs}")
    if st.published_last_24h() >= 50:
        raise SystemExit("Self-imposed safety cap: 50 posts / 24h reached.")

    rec = {**it, "status": "generating", "slot": current_slot(), "created_at": now_iso(),
           "trial": bool(it.get("trial"))}
    st.upsert(rec)
    work = WORK / it["id"]
    work.mkdir(parents=True, exist_ok=True)
    try:
        if dry_run:
            raw = work / "raw.mp4"
            edit._run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=720x1280:d=6:r=24",
                       "-f", "lavfi", "-i", "sine=f=440:d=6", "-shortest", str(raw)])
            rec.update(model="dry-run", cost_usd=0)
        else:
            from .higgsfield import Higgsfield, HiggsfieldError, download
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
                        raise SystemExit(f"Daily budget ${cfg['daily_budget_usd']} would be exceeded; skipping.")
                    rid, url = hf.generate_video(model, args, h["poll_timeout_s"], idem=f"{it['id']}-{model}")
                    rec.update(model=model, model_args=args, hf_request_id=rid, cost_usd=cost,
                               generated_at=now_iso())
                    break
                except HiggsfieldError as e:
                    last_err = str(e)
            else:
                raise RuntimeError(f"all models failed: {last_err}")
            raw = download(url, work / "raw.mp4")

        final = work / "final.mp4"
        info = edit.finish(raw, final, it.get("hook_text"))
        cover = edit.cover_frame(final, work / "cover.jpg", at=min(2.5, info["duration"] / 2))
        rec.update(duration_s=round(info["duration"], 2), status="rendered")
        st.upsert(rec)

        if dry_run:
            keep = PLANS.parent / "data" / "dry-run"
            keep.mkdir(parents=True, exist_ok=True)
            shutil.copy(final, keep / f"{it['id']}.mp4")
            rec.update(status="dry_run_ok")
        else:
            from .higgsfield import Higgsfield
            from .instagram import Instagram
            hf = Higgsfield()
            video_url = hf.upload(final, "video/mp4")
            cover_url = hf.upload(cover, "image/jpeg")
            pub = Instagram().post_reel(video_url, it["caption"], cover_url, trial=rec["trial"])
            rec.update(status="published", published_at=now_iso(), **pub)
        st.upsert(rec)
        save_json(QUEUE, queue[1:])
        return rec
    except BaseException as e:
        rec.update(status="failed", error=str(e)[:800])
        st.upsert(rec)
        # move failed idea to the back once so a transient failure does not block the queue
        if not it.get("_retried"):
            save_json(QUEUE, queue[1:] + [{**it, "_retried": True}])
        else:
            save_json(QUEUE, queue[1:])
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)

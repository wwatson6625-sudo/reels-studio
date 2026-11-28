"""python -m studio <command>

  status                      account + queue + budget snapshot
  analyze                     pull insights, score posts, write data/learnings.md + data/report.json
  mix [N]                     recommended format mix for the next N videos (bandit)
  validate                    check plans/queue.json
  render [N] [--dry-run]      make the next N queued videos into data/outbox/<id>/ (no posting)
  publish ID FILE [--caption-file F] [--trial|--no-trial] [--cover FILE] [--raw [--hook TEXT]]
                              post an APPROVED video to Instagram (--raw: format an uploaded clip first)
  avatar PROMPT               generate a profile picture with Higgsfield SOUL
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .common import Store, brand, settings


def _opt(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv else default


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "status"
    if cmd == "validate":
        from .pipeline import load_queue, validate_queue
        errs = validate_queue()
        print("\n".join(errs) if errs else f"queue OK ({len(load_queue())} items)")
        return 1 if errs else 0
    if cmd == "render":
        from .pipeline import render
        n = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else settings()["posts_per_day"]
        recs = render(n, dry_run="--dry-run" in argv)
        print(json.dumps([{k: r.get(k) for k in ("id", "status", "model", "cost_usd", "duration_s")} for r in recs], indent=2))
        return 0 if recs else 1
    if cmd == "publish":
        from .pipeline import publish
        cap_file = _opt(argv, "--caption-file")
        trial = True if "--trial" in argv else False if "--no-trial" in argv else None
        cover = _opt(argv, "--cover")
        rec = publish(argv[1], Path(argv[2]), Path(cap_file).read_text().strip() if cap_file else None,
                      trial, Path(cover) if cover else None, raw="--raw" in argv, hook_text=_opt(argv, "--hook"))
        print(json.dumps({k: rec.get(k) for k in ("id", "status", "media_id", "permalink", "trial")}, indent=2))
        return 0
    if cmd == "analyze":
        from .analytics import refresh, write_learnings, write_report
        from .instagram import Instagram
        ig = Instagram()
        print(f"updated insights for {refresh(ig)} posts")
        print(write_learnings())
        write_report(ig)
        cmd, argv = "mix", ["mix", str(settings()["posts_per_day"])]
    if cmd == "mix":
        from .analytics import allocate, score_all
        n = int(argv[1]) if len(argv) > 1 else settings()["posts_per_day"]
        print("next format mix:", allocate(n, list(brand()["formats"]), score_all(), settings()["explore_share"]))
        return 0
    if cmd == "status":
        from .pipeline import load_queue
        st = Store()
        counts: dict = {}
        for p in st.posts:
            counts[p["status"]] = counts.get(p["status"], 0) + 1
        print(json.dumps({"posts": counts, "queue": len(load_queue()),
                          "spent_today_usd": round(st.spent_today_usd(), 2),
                          "published_24h": st.published_last_24h()}, indent=2))
        try:
            from .instagram import Instagram
            print(json.dumps(Instagram().account(), indent=2))
        except (SystemExit, Exception) as e:
            print(f"(instagram not reachable: {e})")
        return 0
    if cmd == "avatar":
        from .higgsfield import Higgsfield
        print(Higgsfield().generate_image("higgsfield-ai/soul/v2/standard", {"prompt": " ".join(argv[1:])}))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

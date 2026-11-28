"""python -m studio <command>

  status          account + queue + budget snapshot
  analyze         pull insights, score posts, write data/learnings.md, print next format mix
  mix [N]         recommended format mix for the next N posts (bandit)
  validate        check plans/queue.json
  post            make + publish the next queued Reel
  dry-run         full pipeline with a synthetic clip, no API calls or spend
  refresh-token   extend the Instagram long-lived token (prints new token; store it as a secret)
  avatar PROMPT   generate a profile picture with Higgsfield SOUL
"""
from __future__ import annotations

import json
import sys

from .common import Store, brand, settings


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "status"
    if cmd == "validate":
        from .pipeline import load_queue, validate_queue
        errs = validate_queue()
        print("\n".join(errs) if errs else f"queue OK ({len(load_queue())} items)")
        return 1 if errs else 0
    if cmd in ("post", "dry-run"):
        from .pipeline import produce_and_post
        rec = produce_and_post(dry_run=cmd == "dry-run")
        print(json.dumps({k: rec.get(k) for k in ("id", "status", "model", "cost_usd", "permalink", "trial")}, indent=2))
        return 0
    if cmd == "analyze":
        from .analytics import allocate, refresh, score_all, write_learnings
        from .instagram import Instagram
        print(f"updated insights for {refresh(Instagram())} posts")
        print(write_learnings())
        cmd, argv = "mix", ["mix", str(settings()["posts_per_day"] * 2)]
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
    if cmd == "refresh-token":
        from .instagram import Instagram
        print(json.dumps(Instagram().refresh_token()))
        return 0
    if cmd == "avatar":
        from .higgsfield import Higgsfield
        print(Higgsfield().generate_image("higgsfield-ai/soul/v2/standard", {"prompt": " ".join(argv[1:])}))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Shared paths, config loading, and the JSON state store (committed to git between runs)."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
PLANS = ROOT / "plans"
WORK = Path(os.environ.get("STUDIO_WORK", "/tmp/reels-studio-work"))
FONT = ROOT / "assets" / "fonts" / "InterDisplay-ExtraBold.otf"


def load_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text())


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def settings() -> dict:
    return load_json(CONFIG / "settings.json")


def brand() -> dict:
    return load_json(CONFIG / "brand.json")


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s)


# In the cloud environment, API keys are network secrets: the egress proxy injects the real
# Authorization header, so the code sends a placeholder. Locally, set the env vars instead.
PROXY_INJECTED = {"HF_API_KEY_ID": "proxy", "HF_API_KEY_SECRET": "injected", "IG_ACCESS_TOKEN": "proxy-injected"}


def env(name: str) -> str:
    v = os.environ.get(name, "").strip() or PROXY_INJECTED.get(name, "")
    if not v:
        v = str((load_json(CONFIG / "settings.json") or {}).get("ids", {}).get(name, ""))
    if not v:
        raise SystemExit(f"Missing {name}. See SETUP.md.")
    return v


class Store:
    """data/posts.json: one record per video, from idea to published + metrics."""

    path = DATA / "posts.json"

    def __init__(self):
        self.posts: list[dict] = load_json(self.path, [])

    def save(self):
        save_json(self.path, self.posts)

    def get(self, pid: str) -> dict | None:
        return next((p for p in self.posts if p["id"] == pid), None)

    def upsert(self, rec: dict):
        cur = self.get(rec["id"])
        if cur:
            cur.update(rec)
        else:
            self.posts.append(rec)
        self.save()

    def by_status(self, *statuses: str) -> list[dict]:
        return [p for p in self.posts if p.get("status") in statuses]

    def spent_today_usd(self) -> float:
        today = datetime.now(timezone.utc).date().isoformat()
        return sum(float(p.get("cost_usd") or 0) for p in self.posts
                   if (p.get("generated_at") or "").startswith(today))

    def published_last_24h(self) -> int:
        cutoff = time.time() - 86400
        return sum(1 for p in self.posts if p.get("published_at")
                   and parse_iso(p["published_at"]).timestamp() > cutoff)

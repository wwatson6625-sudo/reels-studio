"""Higgsfield API client (https://docs.higgsfield.ai): submit -> poll -> download, plus estimate and uploads."""
from __future__ import annotations

import random
import time
import uuid
from pathlib import Path

import requests

from .common import env

BASE = "https://api.higgsfield.ai"
TERMINAL = {"completed", "failed", "nsfw", "canceled"}


class HiggsfieldError(RuntimeError):
    pass


class Higgsfield:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers["Authorization"] = f"Key {env('HF_API_KEY_ID')}:{env('HF_API_KEY_SECRET')}"

    def _req(self, method: str, url: str, **kw) -> requests.Response:
        for attempt in range(6):
            r = self.s.request(method, url, timeout=60, **kw)
            if r.status_code in (429, 503):
                wait = float(r.headers.get("Retry-After", 2 ** attempt))
                time.sleep(wait + random.random())
                continue
            if r.status_code >= 400:
                raise HiggsfieldError(f"{method} {url} -> {r.status_code}: {r.text[:500]}")
            return r
        raise HiggsfieldError(f"{method} {url}: still rate limited after retries")

    def estimate(self, model: str, args: dict) -> float:
        r = self._req("POST", f"{BASE}/estimate/{model}", json=args)
        return float(r.json().get("usd", 0))

    def submit(self, model: str, args: dict, idempotency_key: str | None = None) -> dict:
        headers = {"Idempotency-Key": idempotency_key or str(uuid.uuid4())}
        return self._req("POST", f"{BASE}/{model}", json=args, headers=headers).json()

    def status(self, request_id: str) -> dict:
        return self._req("GET", f"{BASE}/requests/{request_id}/status").json()

    def wait(self, request_id: str, timeout_s: int = 1200) -> dict:
        delay, deadline = 5.0, time.time() + timeout_s
        while time.time() < deadline:
            st = self.status(request_id)
            if st.get("status") in TERMINAL:
                return st
            time.sleep(delay)
            delay = min(delay * 1.4, 30)
        raise HiggsfieldError(f"request {request_id} timed out")

    def generate_video(self, model: str, args: dict, timeout_s: int, idem: str) -> tuple[str, str]:
        """Returns (request_id, video_url). Raises on non-completed terminal state."""
        sub = self.submit(model, args, idem)
        rid = sub["request_id"]
        st = self.wait(rid, timeout_s)
        if st["status"] != "completed":
            raise HiggsfieldError(f"{model} ended {st['status']}: {st.get('error')}")
        url = (st.get("video") or {}).get("url")
        if not url:
            raise HiggsfieldError(f"no video url in response: {st}")
        return rid, url

    def generate_image(self, model: str, args: dict, timeout_s: int = 600) -> str:
        sub = self.submit(model, args)
        st = self.wait(sub["request_id"], timeout_s)
        if st["status"] != "completed":
            raise HiggsfieldError(f"{model} ended {st['status']}")
        return st["images"][0]["url"]

    def upload(self, path: Path, content_type: str = "video/mp4") -> str:
        """Upload a local file to Higgsfield storage; returns its public URL.
        Used to host the finished, edited Reel so Instagram can fetch it."""
        up = self._req("POST", f"{BASE}/files/generate-upload-url",
                       json={"content_type": content_type}).json()
        with open(path, "rb") as f:
            r = requests.put(up["upload_url"], data=f, headers=up["upload_headers"], timeout=300)
        if r.status_code >= 400:
            raise HiggsfieldError(f"upload failed {r.status_code}: {r.text[:300]}")
        return up["public_url"]


def download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    return dest

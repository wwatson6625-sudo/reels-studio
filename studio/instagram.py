"""Instagram API with Instagram Login (graph.instagram.com): publish Reels, read insights, refresh token."""
from __future__ import annotations

import json
import time

import requests

from .common import env, settings

HOST = "https://graph.instagram.com"
REEL_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
                "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate"]


class InstagramError(RuntimeError):
    pass


class Instagram:
    def __init__(self):
        self.v = settings()["instagram"]["api_version"]
        self.token = env("IG_ACCESS_TOKEN")
        self.user_id = env("IG_USER_ID")

    def _call(self, method: str, path: str, **params) -> dict:
        url = f"{HOST}/{self.v}/{path}" if not path.startswith("refresh") else f"{HOST}/{path}"
        headers = {"Authorization": f"Bearer {self.token}"}
        r = requests.request(method, url, headers=headers,
                             params=params if method == "GET" else None,
                             json=params if method == "POST" else None, timeout=60)
        data = r.json() if r.content else {}
        if r.status_code >= 400 or "error" in data:
            raise InstagramError(f"{method} {path}: {r.status_code} {json.dumps(data)[:600]}")
        return data

    # ---- publishing -------------------------------------------------------
    def publishing_usage(self) -> dict:
        return self._call("GET", f"{self.user_id}/content_publishing_limit", fields="quota_usage,config")

    def create_reel(self, video_url: str, caption: str, cover_url: str | None = None,
                    trial: bool = False) -> str:
        cfg = settings()["instagram"]
        body = {"media_type": "REELS", "video_url": video_url, "caption": caption,
                "share_to_feed": cfg["share_to_feed"], "is_ai_generated": cfg["is_ai_generated"]}
        if cover_url:
            body["cover_url"] = cover_url
        if trial:
            # shown to non-followers first; auto-graduates to followers if it performs
            body["trial_params"] = {"graduation_strategy": "SS_PERFORMANCE"}
        return self._call("POST", f"{self.user_id}/media", **body)["id"]

    def wait_container(self, container_id: str, timeout_s: int = 600) -> None:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            st = self._call("GET", container_id, fields="status_code,status")
            code = st.get("status_code")
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise InstagramError(f"container {container_id} {code}: {st.get('status')}")
            time.sleep(20)
        raise InstagramError(f"container {container_id} not ready after {timeout_s}s")

    def publish(self, container_id: str) -> dict:
        media_id = self._call("POST", f"{self.user_id}/media_publish", creation_id=container_id)["id"]
        meta = self._call("GET", media_id, fields="permalink,timestamp,media_product_type")
        return {"media_id": media_id, **meta}

    def post_reel(self, video_url: str, caption: str, cover_url: str | None = None, trial: bool = False) -> dict:
        cid = self.create_reel(video_url, caption, cover_url, trial)
        self.wait_container(cid)
        return self.publish(cid)

    # ---- analytics --------------------------------------------------------
    def reel_insights(self, media_id: str) -> dict:
        out: dict = {}
        # request together, fall back one by one if a metric is rejected for this media
        try:
            data = self._call("GET", f"{media_id}/insights", metric=",".join(REEL_METRICS))["data"]
        except InstagramError:
            data = []
            for m in REEL_METRICS:
                try:
                    data += self._call("GET", f"{media_id}/insights", metric=m)["data"]
                except InstagramError:
                    pass
        for d in data:
            val = d.get("values", [{}])[0].get("value") if d.get("values") else d.get("total_value", {}).get("value")
            out[d["name"]] = val
        return out

    def account(self) -> dict:
        return self._call("GET", "me", fields="user_id,username,followers_count,media_count")

    def refresh_token(self) -> dict:
        """Long-lived tokens last 60 days; refresh extends them. Returns {access_token, expires_in}."""
        r = requests.get(f"{HOST}/refresh_access_token",
                         params={"grant_type": "ig_refresh_token", "access_token": self.token}, timeout=60)
        r.raise_for_status()
        return r.json()

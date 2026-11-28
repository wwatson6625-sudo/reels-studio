"""Instagram Graph API: publish Reels, read insights.

Works with either login flavour (settings.instagram.host):
  graph.facebook.com  - Facebook Login, token starts with EAA (IG account linked to a Facebook Page)
  graph.instagram.com - Instagram Login, token starts with IGAA
"""
from __future__ import annotations

import json
import time

import requests

from .common import env, settings

REEL_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
                "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate"]


class InstagramError(RuntimeError):
    pass


class Instagram:
    def __init__(self):
        cfg = settings()["instagram"]
        self.v = cfg["api_version"]
        self.host = "https://" + cfg.get("host", "graph.facebook.com")
        self.token = env("IG_ACCESS_TOKEN")
        self.user_id = env("IG_USER_ID")

    def _call(self, method: str, path: str, **params) -> dict:
        url = f"{self.host}/{self.v}/{path}"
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

    def create_reel_upload(self, path, caption: str, trial: bool = False, thumb_offset_ms: int = 1500) -> str:
        """Resumable upload: send the local file straight to Meta (no public hosting needed).
        Needs the token saved for rupload.facebook.com as well as graph.facebook.com."""
        from pathlib import Path
        cfg = settings()["instagram"]
        body = {"media_type": "REELS", "upload_type": "resumable", "caption": caption,
                "share_to_feed": cfg["share_to_feed"], "is_ai_generated": cfg["is_ai_generated"],
                "thumb_offset": thumb_offset_ms}
        if trial:
            body["trial_params"] = {"graduation_strategy": "SS_PERFORMANCE"}
        res = self._call("POST", f"{self.user_id}/media", **body)
        cid, uri = res["id"], res.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{self.v}/{res['id']}"
        data = Path(path).read_bytes()
        r = requests.post(uri, data=data, timeout=600, headers={
            "Authorization": f"Bearer {self.token}", "offset": "0", "file_size": str(len(data))})
        out = r.json() if r.content else {}
        if r.status_code >= 400 or not out.get("success"):
            raise InstagramError(f"upload failed {r.status_code}: {json.dumps(out)[:400]}")
        return cid

    def post_reel_file(self, path, caption: str, trial: bool = False) -> dict:
        cid = self.create_reel_upload(path, caption, trial)
        self.wait_container(cid)
        return self.publish(cid)

    def wait_container(self, container_id: str, timeout_s: int = 600) -> None:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            st = self._call("GET", container_id, fields="status_code,status")
            code = st.get("status_code")
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise InstagramError(f"container {container_id} {code}: {st.get('status')}")
            time.sleep(10)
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
        return self._call("GET", self.user_id, fields="username,followers_count,media_count")

    def token_info(self) -> dict:
        """Which account the token can reach (sanity check during setup)."""
        return self._call("GET", self.user_id, fields="id,username,name")

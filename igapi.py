"""Minimal client for the Instagram API with Instagram Login (graph.instagram.com).

Stdlib only, so it runs the same on the laptop and in GitHub Actions.
The HTTP call is injectable (`transport`) so the tests never touch the network.

Docs: https://developers.facebook.com/docs/instagram-platform/content-publishing/
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

REEL_METRICS = ["views", "reach", "saved", "shares", "likes", "comments", "total_interactions", "ig_reels_avg_watch_time"]
POST_METRICS = ["views", "reach", "saved", "shares", "likes", "comments", "total_interactions", "follows", "profile_visits"]


class IgError(RuntimeError):
    pass


def urllib_transport(method: str, url: str, data: dict | None, timeout: int = 60) -> dict:
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            msg = json.loads(raw).get("error", {})
            text = f"{msg.get('type', 'Error')} {msg.get('code', '')}: {msg.get('message', raw)}"
        except ValueError:
            text = raw[:300]
        raise IgError(f"HTTP {e.code} {method} {url.split('?')[0]} → {text}") from None
    except urllib.error.URLError as e:
        raise IgError(f"network error {method} {url.split('?')[0]}: {e.reason}") from None


class Instagram:
    def __init__(self, token: str, user_id: str = "me", host: str = "https://graph.instagram.com",
                 version: str = "", transport=urllib_transport, sleep=time.sleep):
        if not token:
            raise IgError("IG_TOKEN is empty")
        self.token, self.user_id = token, user_id or "me"
        self.base = host.rstrip("/") + (f"/{version}" if version else "")
        self.host = host.rstrip("/")
        self.t, self.sleep = transport, sleep

    # -- low level -------------------------------------------------------
    def get(self, path: str, **params) -> dict:
        params["access_token"] = self.token
        return self.t("GET", f"{self.base}/{path}?{urllib.parse.urlencode(params)}", None)

    def post(self, path: str, **data) -> dict:
        data["access_token"] = self.token
        return self.t("POST", f"{self.base}/{path}", data)

    # -- account ---------------------------------------------------------
    @property
    def facebook_login(self) -> bool:
        """Token from Facebook Login (Page token, graph.facebook.com) instead of Instagram Login."""
        return "graph.facebook.com" in self.host

    def whoami(self) -> dict:
        if self.facebook_login:  # `me` is the Page here; ask the Instagram account itself
            me = self.get(self.user_id, fields="id,username,followers_count,media_count")
            me["user_id"] = me.get("id")
            return me
        return self.get("me", fields="user_id,username,account_type,followers_count,media_count")

    def refresh_token(self) -> dict:
        """New long-lived token, valid 60 days. The current one must be 24 h+ old.
        A Page token (Facebook Login) made from a long-lived user token never expires: nothing to do."""
        if self.facebook_login:
            return {"skipped": "page token does not expire"}
        url = f"{self.host}/refresh_access_token?" + urllib.parse.urlencode(
            {"grant_type": "ig_refresh_token", "access_token": self.token})
        return self.t("GET", url, None)

    def publishing_limit(self) -> dict:
        return self.get(f"{self.user_id}/content_publishing_limit", fields="quota_usage,config")

    # -- publishing ------------------------------------------------------
    def wait_ready(self, container_id: str, timeout_s: int = 600, every_s: int = 5) -> None:
        waited = 0
        while True:
            st = self.get(container_id, fields="status_code,status").get("status_code")
            if st == "FINISHED":
                return
            if st in ("ERROR", "EXPIRED"):
                info = self.get(container_id, fields="status").get("status", "")
                raise IgError(f"container {container_id} {st}: {info}")
            if waited >= timeout_s:
                raise IgError(f"container {container_id} not ready after {timeout_s}s (last: {st})")
            self.sleep(every_s)
            waited += every_s

    def _publish(self, container_id: str) -> dict:
        media_id = self.post(f"{self.user_id}/media_publish", creation_id=container_id)["id"]
        try:
            link = self.get(media_id, fields="permalink").get("permalink")
        except IgError:
            link = None
        return {"media_id": media_id, "permalink": link}

    def publish_carousel(self, image_urls: list[str], caption: str) -> dict:
        if not 2 <= len(image_urls) <= 10:
            raise IgError(f"a carousel needs 2–10 images, got {len(image_urls)}")
        children = []
        for url in image_urls:
            cid = self.post(f"{self.user_id}/media", image_url=url, is_carousel_item="true")["id"]
            children.append(cid)
        for cid in children:
            self.wait_ready(cid, timeout_s=180)
        parent = self.post(f"{self.user_id}/media", media_type="CAROUSEL", children=",".join(children), caption=caption)["id"]
        self.wait_ready(parent, timeout_s=180)
        return self._publish(parent)

    def publish_image(self, image_url: str, caption: str) -> dict:
        cid = self.post(f"{self.user_id}/media", image_url=image_url, caption=caption)["id"]
        self.wait_ready(cid, timeout_s=180)
        return self._publish(cid)

    def publish_reel(self, video_url: str, caption: str, cover_url: str | None = None, share_to_feed: bool = False,
                     trial: str | None = None, ai_label: bool = False) -> dict:
        # Moustafa 2026-12-02: Reels only in the Reels tab; the posts grid is for carousels and images.
        # 2026-12-09: also the fallback when the resumable upload answers ProcessingFailedError (Instagram fetches the URL itself).
        data = {"media_type": "REELS", "video_url": video_url, "caption": caption,
                "share_to_feed": "true" if share_to_feed else "false"}
        if cover_url:
            data["cover_url"] = cover_url
        if trial: data["trial_params"] = json.dumps({"graduation_strategy": trial})
        if ai_label: data["is_ai_generated"] = "true"
        try:
            cid = self.post(f"{self.user_id}/media", **data)["id"]
        except IgError as e:
            if not ai_label or "is_ai_generated" not in str(e): raise
            data.pop("is_ai_generated"); self.label_error = str(e)[:200]
            cid = self.post(f"{self.user_id}/media", **data)["id"]
        self.wait_ready(cid, timeout_s=900, every_s=10)
        return self._publish(cid)

    def publish_story_file(self, path: str) -> dict:
        """Post a local video as a Story (resumable upload, Facebook Login tokens). Stories have no caption."""
        return self._upload_and_publish(path, media_type="STORIES")

    def _upload_and_publish(self, path: str, **params) -> dict:
        import os
        cid = self.post(f"{self.user_id}/media", upload_type="resumable", **params)["id"]
        version = self.base.rstrip("/").rsplit("/", 1)[-1] if self.base != self.host else "v21.0"
        req = urllib.request.Request(f"https://rupload.facebook.com/ig-api-upload/{version}/{cid}", method="POST",
                                     data=open(path, "rb").read(),
                                     headers={"Authorization": f"OAuth {self.token}", "offset": "0", "file_size": str(os.path.getsize(path))})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                res = json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            raise IgError(f"upload failed HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from None
        if not res.get("success"):
            raise IgError(f"upload failed: {res}")
        self.wait_ready(cid, timeout_s=900, every_s=10)
        return self._publish(cid)

    def publish_reel_file(self, path: str, caption: str, share_to_feed: bool = False, thumb_offset_ms: int = 1500,
                          trial: str | None = None, ai_label: bool = False) -> dict:
        """Upload a local video straight to Instagram (resumable upload): no public URL needed.
        Facebook Login tokens only (graph.facebook.com).
        trial: "MANUAL" or "SS_PERFORMANCE" = Trial Reel, shown to non-followers first (trial_params, API since 2025-12-03).
        ai_label: is_ai_generated=true (Instagram's "AI info" label). If Instagram rejects the label field, the Reel
        is created without it and the error is noted (a label problem never blocks a post)."""
        import os
        size = os.path.getsize(path)
        params = dict(media_type="REELS", upload_type="resumable", caption=caption,
                      share_to_feed="true" if share_to_feed else "false", thumb_offset=str(thumb_offset_ms))
        if trial: params["trial_params"] = json.dumps({"graduation_strategy": trial})
        if ai_label: params["is_ai_generated"] = "true"
        try:
            cid = self.post(f"{self.user_id}/media", **params)["id"]
        except IgError as e:
            if not ai_label or "is_ai_generated" not in str(e): raise
            params.pop("is_ai_generated"); self.label_error = str(e)[:200]
            cid = self.post(f"{self.user_id}/media", **params)["id"]
        version = self.base.rstrip("/").rsplit("/", 1)[-1] if self.base != self.host else "v21.0"
        req = urllib.request.Request(f"https://rupload.facebook.com/ig-api-upload/{version}/{cid}", method="POST",
                                     data=open(path, "rb").read(),
                                     headers={"Authorization": f"OAuth {self.token}", "offset": "0", "file_size": str(size)})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                res = json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            raise IgError(f"upload failed HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from None
        if not res.get("success"):
            raise IgError(f"upload failed: {res}")
        self.wait_ready(cid, timeout_s=900, every_s=10)
        return self._publish(cid)

    # -- numbers ---------------------------------------------------------
    def list_media(self, limit: int = 50) -> list[dict]:
        """Every post on the account, ours and the older ones, newest first."""
        fields = "id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count"
        out, after = [], None
        while len(out) < limit:
            params = {"fields": fields, "limit": min(50, limit - len(out))}
            if after:
                params["after"] = after
            page = self.get(f"{self.user_id}/media", **params)
            out += page.get("data", [])
            after = page.get("paging", {}).get("cursors", {}).get("after")
            if not after or not page.get("paging", {}).get("next"):
                break
        return out[:limit]

    def comments(self, media_id: str, limit: int = 50) -> list[dict]:
        """Comment texts only (no usernames are requested or stored)."""
        return self.get(f"{media_id}/comments", fields="text,timestamp,like_count", limit=limit).get("data", [])

    def account_insights(self, days: int = 7) -> dict:
        until = int(time.time())
        since = until - days * 86400
        out = {}
        for m in ["reach", "views", "accounts_engaged", "total_interactions", "profile_links_taps", "follows_and_unfollows"]:
            try:
                rows = self.get(f"{self.user_id}/insights", metric=m, period="day", metric_type="total_value",
                                since=since, until=until).get("data", [])
                for r in rows:
                    tv = r.get("total_value", {})
                    out[r["name"]] = tv.get("value") if not tv.get("breakdowns") else tv
            except IgError as e:
                out.setdefault("_errors", {})[m] = str(e)[:200]
        return out

    def demographics(self) -> dict:
        """Followers by country, city, age, gender (needs 100+ followers)."""
        out = {}
        for b in ["country", "city", "age", "gender"]:
            try:
                rows = self.get(f"{self.user_id}/insights", metric="follower_demographics", period="lifetime",
                                timeframe="this_month", breakdown=b, metric_type="total_value").get("data", [])
                res = rows[0]["total_value"]["breakdowns"][0]["results"] if rows else []
                out[b] = {",".join(r["dimension_values"]): r["value"] for r in res}
            except (IgError, KeyError, IndexError) as e:
                out.setdefault("_errors", {})[b] = str(e)[:200]
        return out

    def online_followers(self) -> dict:
        """Followers online per hour (may be unavailable on newer API versions)."""
        try:
            rows = self.get(f"{self.user_id}/insights", metric="online_followers", period="lifetime").get("data", [])
            vals = rows[0]["values"] if rows else []
            return vals[-1].get("value", {}) if vals else {}
        except (IgError, KeyError, IndexError) as e:
            return {"_error": str(e)[:200]}

    def media_insights(self, media_id: str, kind: str) -> dict:
        metrics = REEL_METRICS if kind == "reel" else POST_METRICS
        try:
            rows = self.get(f"{media_id}/insights", metric=",".join(metrics)).get("data", [])
        except IgError:
            rows = []  # one unsupported metric fails the whole call: ask one by one
            for m in metrics:
                try:
                    rows += self.get(f"{media_id}/insights", metric=m).get("data", [])
                except IgError:
                    pass
        out = {}
        for r in rows:
            vals = r.get("values") or [{}]
            out[r.get("name")] = r.get("total_value", {}).get("value", vals[0].get("value"))
        return out

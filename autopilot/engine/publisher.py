"""Optional official-platform publishing adapters.

All publishing is disabled unless PUBLISH_ENABLED=true and the required
account-owner-authorised OAuth credentials are supplied as GitHub secrets.
"""
import os
import time
from pathlib import Path
from urllib.parse import urljoin

import requests

HTTP = requests.Session()
HTTP.headers["User-Agent"] = "ViolinPrinceAutopilot/0.1"


class PublishError(RuntimeError):
    pass


def require(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise PublishError("Missing configured publishing value: " + name)
    return value


def make_caption(plan):
    parts = [str(plan.get("hook") or plan.get("title") or "A violin-led visual story")]
    desc = str(plan.get("description") or "").strip()
    if desc:
        parts.append(desc)
    tags = plan.get("hashtags") or []
    if isinstance(tags, str):
        tags = tags.split()
    clean = []
    for tag in tags:
        value = str(tag).strip().replace(" ", "")
        if value:
            clean.append(value if value.startswith("#") else "#" + value)
    if clean:
        parts.append(" ".join(clean[:12]))
    sources = plan.get("sources") or []
    if sources:
        parts.append("Research references: " + " ".join(str(x) for x in sources[:3]))
    return "\n\n".join(parts)[:2100]


def youtube_upload(video_path: Path, plan: dict):
    client_id = require("YOUTUBE_CLIENT_ID")
    client_secret = require("YOUTUBE_CLIENT_SECRET")
    refresh_token = require("YOUTUBE_REFRESH_TOKEN")

    token = HTTP.post(
        "https://oauth2.googleapis.com/token",
        data={"client_id": client_id, "client_secret": client_secret,
              "refresh_token": refresh_token, "grant_type": "refresh_token"},
        timeout=30,
    )
    token.raise_for_status()
    access_token = token.json().get("access_token")
    if not access_token:
        raise PublishError("Google OAuth refresh did not return an access token.")

    metadata = plan.get("publish_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}

    title = str(metadata.get("title") or plan.get("title") or "Violin Prince")[:100]
    description = str(metadata.get("description") or make_caption(plan))[:5000]
    raw_tags = metadata.get("tags")
    if raw_tags is None:
        raw_tags = plan.get("hashtags") or []
    tags = raw_tags if isinstance(raw_tags, list) else str(raw_tags or "").split()
    category_id = str(metadata.get("category_id") or metadata.get("categoryId") or "10")
    language = str(metadata.get("default_language") or metadata.get("defaultLanguage") or "en")
    audience = metadata.get("made_for_kids", plan.get("made_for_kids", False))
    if not isinstance(audience, bool):
        raise PublishError("YouTube made-for-kids classification must be an explicit boolean.")
    synthetic = plan.get("contains_synthetic_media")
    if synthetic is None:
        synthetic = metadata.get("contains_synthetic_media", True)
    if not isinstance(synthetic, bool):
        raise PublishError("YouTube synthetic-media declaration must be an explicit boolean.")
    privacy = os.environ.get("YOUTUBE_PRIVACY_STATUS", "").strip()
    if not privacy:
        privacy = str(metadata.get("privacy_status") or "private").strip().lower()
    if privacy not in {"public", "unlisted", "private"}:
        raise PublishError("YouTube privacy status must be public, unlisted, or private.")

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": [str(x).lstrip("#").replace(" ", "")[:30] for x in tags[:30]],
            "categoryId": category_id,
            "defaultLanguage": language,
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": audience,
            "containsSyntheticMedia": synthetic,
        },
    }
    publish_at = os.environ.get("YOUTUBE_PUBLISH_AT", "").strip()
    if publish_at:
        body["status"]["privacyStatus"] = "private"
        body["status"]["publishAt"] = publish_at

    size = video_path.stat().st_size
    init = HTTP.post(
        "https://www.googleapis.com/upload/youtube/v3/videos",
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={
            "Authorization": "Bearer " + access_token,
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(size),
            "X-Upload-Content-Type": "video/mp4",
        },
        json=body,
        timeout=45,
    )
    init.raise_for_status()
    upload_url = init.headers.get("Location")
    if not upload_url:
        raise PublishError("YouTube did not return a resumable upload URL.")
    with video_path.open("rb") as handle:
        uploaded = HTTP.put(
            upload_url,
            headers={"Content-Type": "video/mp4", "Content-Length": str(size)},
            data=handle,
            timeout=600,
        )
    uploaded.raise_for_status()
    upload_payload = uploaded.json()
    video_id = str(upload_payload.get("id") or "").strip()
    if not video_id:
        raise PublishError("YouTube upload response did not contain a video ID.")

    # Read the video back from YouTube before recording a successful public receipt.
    # This verifies the exact title, the expected connected channel (when supplied),
    # and the actual visibility rather than trusting only the insert response.
    details_response = HTTP.get(
        "https://www.googleapis.com/youtube/v3/videos",
        params={"part": "snippet,status", "id": video_id},
        headers={"Authorization": "Bearer " + access_token},
        timeout=45,
    )
    details_response.raise_for_status()
    details_payload = details_response.json()
    items = details_payload.get("items") or []
    item = next(
        (entry for entry in items if isinstance(entry, dict) and entry.get("id") == video_id),
        None,
    )
    if item is None:
        raise PublishError("YouTube accepted the upload but did not return its video details for verification.")
    snippet = item.get("snippet") or {}
    status = item.get("status") or {}
    actual_title = str(snippet.get("title") or "")
    actual_channel = str(snippet.get("channelId") or "")
    returned_privacy = str(status.get("privacyStatus") or "").strip().lower()
    expected_channel = os.environ.get("YOUTUBE_EXPECTED_CHANNEL_ID", "").strip()
    if actual_title != title:
        raise PublishError("YouTube read-back title does not match the approved publication title.")
    if expected_channel and actual_channel != expected_channel:
        raise PublishError("YouTube read-back channel ID does not match the protected Violin Prince channel.")
    if returned_privacy != privacy:
        raise PublishError("YouTube read-back privacy does not match the requested publication visibility.")
    return {
        "platform": "youtube",
        "ok": True,
        "id": video_id,
        "url": "https://www.youtube.com/watch?v=" + video_id,
        "privacy_status": returned_privacy,
        "channel_id": actual_channel,
        "title": actual_title,
    }


def instagram_publish(video_url: str, plan: dict):
    version = require("META_API_VERSION")
    user_id = require("INSTAGRAM_USER_ID")
    token = require("INSTAGRAM_ACCESS_TOKEN")
    base = "https://graph.facebook.com/" + version + "/"
    caption = make_caption(plan)

    created = HTTP.post(
        urljoin(base, user_id + "/media"),
        data={"media_type": "REELS", "video_url": video_url,
              "caption": caption, "share_to_feed": "true", "access_token": token},
        timeout=60,
    )
    created.raise_for_status()
    container_id = created.json().get("id")
    if not container_id:
        raise PublishError("Instagram did not return a media-container ID.")

    deadline = time.time() + 360
    status = "IN_PROGRESS"
    while time.time() < deadline:
        check = HTTP.get(
            urljoin(base, container_id),
            params={"fields": "status_code,status", "access_token": token},
            timeout=30,
        )
        check.raise_for_status()
        payload = check.json()
        status = payload.get("status_code", "")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise PublishError("Instagram media processing ended with status " + str(status))
        time.sleep(15)
    if status != "FINISHED":
        raise PublishError("Instagram media processing did not finish before timeout.")

    published = HTTP.post(
        urljoin(base, user_id + "/media_publish"),
        data={"creation_id": container_id, "access_token": token},
        timeout=60,
    )
    published.raise_for_status()
    media_id = published.json().get("id")
    return {"platform": "instagram", "ok": True, "id": media_id}


def facebook_publish(video_url: str, plan: dict):
    version = require("META_API_VERSION")
    page_id = require("FACEBOOK_PAGE_ID")
    token = require("FACEBOOK_PAGE_ACCESS_TOKEN")
    base = "https://graph.facebook.com/" + version + "/"
    title = str(plan.get("title") or "Violin Prince")[:95]
    description = make_caption(plan)

    started = HTTP.post(
        urljoin(base, page_id + "/video_reels"),
        params={"upload_phase": "start", "access_token": token},
        timeout=45,
    )
    started.raise_for_status()
    video_id = started.json().get("video_id")
    if not video_id:
        raise PublishError("Facebook did not return a Reels video ID.")

    transfer = HTTP.post(
        "https://rupload.facebook.com/video-upload/" + version + "/" + video_id,
        headers={"Authorization": "OAuth " + token, "file_url": video_url},
        timeout=300,
    )
    transfer.raise_for_status()
    if transfer.json().get("success") is not True:
        raise PublishError("Facebook did not confirm the hosted-video transfer.")

    finished = HTTP.post(
        urljoin(base, page_id + "/video_reels"),
        params={"upload_phase": "finish", "video_id": video_id,
                "video_state": "PUBLISHED", "title": title,
                "description": description, "access_token": token},
        timeout=90,
    )
    finished.raise_for_status()
    if finished.json().get("success") is not True:
        raise PublishError("Facebook did not confirm Reel publication.")
    return {"platform": "facebook", "ok": True, "id": video_id}


def publish_all(video_path: Path, media_url: str, plan: dict):
    """Publish only to explicitly selected destinations."""
    if os.environ.get("PUBLISH_ENABLED", "false").lower() != "true":
        return {"enabled": False, "results": [], "message": "Publishing is disabled; draft only."}

    destinations = [
        item.strip().lower()
        for item in os.environ.get("PUBLISH_DESTINATIONS", "youtube,instagram,facebook").split(",")
        if item.strip()
    ]
    results = []
    failures = []
    for destination in destinations:
        try:
            if destination == "youtube":
                result = youtube_upload(video_path, plan)
            elif destination == "instagram":
                result = instagram_publish(media_url, plan)
            elif destination == "facebook":
                result = facebook_publish(media_url, plan)
            else:
                raise PublishError("Unknown publishing destination: " + destination)
            results.append(result)
        except Exception as exc:
            failures.append({"platform": destination, "error": str(exc)[:500]})

    return {"enabled": True, "results": results, "failures": failures,
            "all_succeeded": bool(destinations) and not failures and len(results) == len(destinations)}

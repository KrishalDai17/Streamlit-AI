"""YouTube Data API v3 OAuth 2.0 integration with strict manual-approval guardrails."""

from __future__ import annotations

import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import config
from database.db import Database, get_db, utc_now_iso

logger = logging.getLogger("moneystories.youtube")

YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


class YouTubeUploadError(RuntimeError):
    """Raised when YouTube OAuth or upload prerequisites/policies fail."""


def get_youtube_status() -> dict[str, Any]:
    """Check whether Google client secrets and OAuth token exist and are valid."""
    secrets_exists = config.YOUTUBE_CLIENT_SECRETS.is_file()
    token_exists = config.YOUTUBE_TOKEN_FILE.is_file()
    channel_title = ""
    connected = False
    message = ""

    if not secrets_exists:
        message = (
            f"OAuth client secrets not found at {config.YOUTUBE_CLIENT_SECRETS}. "
            "Upload your Google Cloud Desktop OAuth JSON in Settings, or use the Manual YouTube Studio fallback."
        )
        return {
            "secrets_configured": False,
            "token_present": False,
            "connected": False,
            "channel_title": "",
            "message": message,
        }

    if not token_exists:
        message = "client_secrets.json is present. Click 'Connect YouTube Channel (OAuth 2.0)' to authorize."
        return {
            "secrets_configured": True,
            "token_present": False,
            "connected": False,
            "channel_title": "",
            "message": message,
        }

    try:
        creds = _load_credentials(allow_interactive=False)
        if creds and creds.valid:
            connected = True
            channel_title = _fetch_channel_title(creds) or "Connected Channel"
            message = f"Connected to YouTube channel: {channel_title}"
        else:
            message = "OAuth token expired or invalid. Reconnect your channel in Settings."
    except Exception as exc:
        message = f"YouTube OAuth status check failed: {exc}"

    return {
        "secrets_configured": secrets_exists,
        "token_present": token_exists,
        "connected": connected,
        "channel_title": channel_title,
        "message": message,
    }


def _load_credentials(allow_interactive: bool = False) -> Any:
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise YouTubeUploadError(
            "Google API packages missing. Run: pip install google-api-python-client google-auth-oauthlib"
        ) from exc

    creds = None
    if config.YOUTUBE_TOKEN_FILE.is_file():
        creds = Credentials.from_authorized_user_file(str(config.YOUTUBE_TOKEN_FILE), YOUTUBE_SCOPES)

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        config.YOUTUBE_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        config.YOUTUBE_TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        return creds

    if creds and creds.valid:
        return creds

    if not allow_interactive:
        return None

    if not config.YOUTUBE_CLIENT_SECRETS.is_file():
        raise YouTubeUploadError(
            f"Missing {config.YOUTUBE_CLIENT_SECRETS}. Download Desktop App OAuth 2.0 JSON from Google Cloud Console."
        )

    flow = InstalledAppFlow.from_client_secrets_file(
        str(config.YOUTUBE_CLIENT_SECRETS), YOUTUBE_SCOPES
    )
    creds = flow.run_local_server(port=0)
    config.YOUTUBE_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.YOUTUBE_TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return creds


def connect_youtube_channel() -> dict[str, Any]:
    """Run browser-based OAuth 2.0 authorization (never asks for password)."""
    creds = _load_credentials(allow_interactive=True)
    if not creds or not creds.valid:
        raise YouTubeUploadError("YouTube OAuth authorization did not complete.")
    channel = _fetch_channel_title(creds) or "YouTube Channel"
    return {"connected": True, "channel_title": channel}


def disconnect_youtube_channel() -> None:
    """Remove stored OAuth token without touching client_secrets.json."""
    if config.YOUTUBE_TOKEN_FILE.is_file():
        config.YOUTUBE_TOKEN_FILE.unlink()


def _fetch_channel_title(creds: Any) -> str:
    try:
        from googleapiclient.discovery import build

        youtube = build("youtube", "v3", credentials=creds)
        resp = youtube.channels().list(part="snippet", mine=True).execute()
        items = resp.get("items", [])
        if items:
            return str(items[0].get("snippet", {}).get("title", ""))
    except Exception as exc:
        logger.debug("Could not fetch YouTube channel title: %s", exc)
    return ""


def upload_approved_video(
    video_id: int,
    privacy_status: str = "private",
    scheduled_iso_utc: str = "",
    confirmed_by_user: bool = False,
    db: Database | None = None,
) -> dict[str, Any]:
    """
    Upload an APPROVED Short via YouTube Data API v3.
    Strict safety checks:
    - Never uploads unless confirmed_by_user=True
    - Never uploads unless video['status'] == 'approved'
    - Defaults to 'private'
    """
    if not confirmed_by_user:
        raise YouTubeUploadError("Explicit final user confirmation is required before uploading.")

    database = db or get_db()
    video = database.get_video(video_id)
    if not video:
        raise YouTubeUploadError(f"Video #{video_id} not found in database.")
    if video.get("status") != "approved":
        raise YouTubeUploadError(
            f"Safety block: Video #{video_id} has status '{video.get('status')}'. "
            "Only manually approved videos can be uploaded to YouTube."
        )

    mp4_path = Path(str(video.get("video_path", "")))
    if not mp4_path.is_file():
        raise YouTubeUploadError(f"Approved video file missing on disk: {mp4_path}")

    creds = _load_credentials(allow_interactive=True)
    if not creds or not creds.valid:
        raise YouTubeUploadError("YouTube OAuth credentials are invalid or disconnected.")

    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    clean_privacy = privacy_status if privacy_status in {"private", "unlisted", "public"} else "private"
    hashtags = [h.lstrip("#") for h in (video.get("hashtags") or []) if str(h).strip()]
    tags = ["Shorts", "BusinessStories", "MoneyStories", "HindiShorts"] + hashtags
    tags = list(dict.fromkeys(tags))[:15]

    body: dict[str, Any] = {
        "snippet": {
            "title": str(video.get("title", "MoneyStories AI Short"))[:100],
            "description": str(video.get("description", ""))[:4900],
            "tags": tags,
            "categoryId": "27",  # Education
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi",
        },
        "status": {
            "privacyStatus": clean_privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    if scheduled_iso_utc.strip():
        # YouTube API requires privacyStatus='private' when scheduling publishAt
        body["status"]["privacyStatus"] = "private"
        body["status"]["publishAt"] = scheduled_iso_utc.strip()

    try:
        youtube = build("youtube", "v3", credentials=creds)
        media = MediaFileUpload(str(mp4_path), chunksize=1024 * 1024, resumable=True, mimetype="video/mp4")
        request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
        response = None
        while response is None:
            _, response = request.next_chunk()

        yt_id = str(response.get("id", ""))
        yt_url = f"https://www.youtube.com/shorts/{yt_id}" if yt_id else ""

        dest_mp4 = config.PUBLISHED_DIR / mp4_path.name
        if mp4_path.resolve() != dest_mp4.resolve():
            shutil.move(str(mp4_path), str(dest_mp4))

        database.update_video(
            video_id,
            {
                "status": "published",
                "video_path": str(dest_mp4),
                "youtube_video_id": yt_id,
                "youtube_url": yt_url,
                "youtube_privacy": body["status"]["privacyStatus"],
                "scheduled_for": scheduled_iso_utc.strip(),
                "upload_status": "uploaded",
                "published_at": utc_now_iso(),
            },
        )
        database.add_log(
            message=f"Uploaded video #{video_id} to YouTube ({body['status']['privacyStatus']}): {yt_url}",
            level="INFO",
            stage="youtube",
            video_id=video_id,
        )
        return {"youtube_video_id": yt_id, "youtube_url": yt_url, "video_path": str(dest_mp4)}
    except HttpError as exc:
        database.add_log(
            message=f"YouTube upload HTTP error for video #{video_id}: {exc}",
            level="ERROR",
            stage="youtube",
            video_id=video_id,
        )
        raise YouTubeUploadError(f"YouTube API rejected upload: {exc}") from exc


def export_manual_studio_package(video: dict[str, Any]) -> Path:
    """Create a manual YouTube Studio upload text sheet alongside the approved MP4."""
    mp4_path = Path(str(video.get("video_path", "")))
    out_txt = mp4_path.with_suffix(".youtube_studio.txt")
    hashtags_str = " ".join(video.get("hashtags") or [])
    content = (
        f"TITLE:\n{video.get('title', '')}\n\n"
        f"DESCRIPTION:\n{video.get('description', '')}\n\n"
        f"HASHTAGS:\n{hashtags_str}\n\n"
        f"VIDEO FILE:\n{mp4_path}\n\n"
        f"RECOMMENDED VISIBILITY:\nPrivate (review in YouTube Studio before setting Public)\n\n"
        f"GENERATED AT:\n{datetime.now(timezone.utc).isoformat()}\n"
    )
    out_txt.write_text(content, encoding="utf-8")
    return out_txt

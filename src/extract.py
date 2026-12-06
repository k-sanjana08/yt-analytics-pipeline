import os
import json
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()
HANDLES = [
    h.strip() if h.strip().startswith("@") else "@" + h.strip()
    for h in os.getenv("CHANNEL_HANDLES", "").split(",")
    if h.strip()
]
BASE_URL = "https://www.googleapis.com/youtube/v3"
RAW_DIR = Path("data/raw")


def check_config():
    """Stop early with a clear message if .env is not filled in properly."""
    if not API_KEY or "paste" in API_KEY.lower() or not API_KEY.startswith("AIza"):
        raise SystemExit(
            "YOUTUBE_API_KEY in .env is missing or still a placeholder. "
            "Paste your real key (it starts with AIza)."
        )
    if not HANDLES or any("yourhandle" in h.lower() for h in HANDLES):
        raise SystemExit(
            "CHANNEL_HANDLES in .env is empty or still has a placeholder handle."
        )


def api_get(endpoint, params):
    """Call a YouTube API endpoint and return the JSON response."""
    params = {**params, "key": API_KEY}
    response = requests.get(f"{BASE_URL}/{endpoint}", params=params, timeout=30)
    if not response.ok:
        try:
            message = response.json()["error"]["message"]
        except Exception:
            message = response.text[:200]
        raise RuntimeError(f"HTTP {response.status_code}: {message}")
    return response.json()


def get_channel_info(handle):
    """Get channel details and the uploads playlist ID."""
    data = api_get("channels", {
        "part": "snippet,statistics,contentDetails",
        "forHandle": handle,
    })
    if not data.get("items"):
        raise ValueError(f"No channel found for handle {handle}")
    return data["items"][0]


def get_all_video_ids(playlist_id):
    """Loop through every page of the uploads playlist."""
    video_ids = []
    page_token = None

    while True:
        params = {
            "part": "contentDetails",
            "playlistId": playlist_id,
            "maxResults": 50,
        }
        if page_token:
            params["pageToken"] = page_token

        data = api_get("playlistItems", params)
        video_ids += [item["contentDetails"]["videoId"] for item in data["items"]]

        page_token = data.get("nextPageToken")
        if not page_token:
            break

    return video_ids


def get_video_details(video_ids):
    """Fetch details and stats for videos, 50 per request."""
    videos = []
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        data = api_get("videos", {
            "part": "snippet,contentDetails,statistics",
            "id": ",".join(batch),
        })
        videos += data["items"]
    return videos


def extract_channel(handle):
    """Run the full extraction for one channel."""
    channel = get_channel_info(handle)
    uploads_id = channel["contentDetails"]["relatedPlaylists"]["uploads"]
    video_ids = get_all_video_ids(uploads_id)
    videos = get_video_details(video_ids)
    return {"handle": handle, "channel": channel, "videos": videos}


def main():
    check_config()

    results = []
    failed = []

    for handle in HANDLES:
        try:
            print(f"Fetching {handle}...")
            data = extract_channel(handle)
            print(f"  -> {len(data['videos'])} videos")
            results.append(data)
        except Exception as e:
            print(f"  !! Failed for {handle}: {e}")
            failed.append(handle)

    if not results:
        raise SystemExit("No channels were fetched. Check your API key and handles.")

    snapshot = {
        "snapshot_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "channels": results,
    }

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RAW_DIR / f"snapshot_{snapshot['snapshot_date']}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False)

    total = sum(len(r["videos"]) for r in results)
    print(f"\nSaved {total} videos from {len(results)} channels to {out_path}")
    if failed:
        print(f"Failed channels: {', '.join(failed)}")


if __name__ == "__main__":
    main()
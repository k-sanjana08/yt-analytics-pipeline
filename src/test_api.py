import os
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()
HANDLES = [h.strip() for h in os.getenv("CHANNEL_HANDLES", "").split(",") if h.strip()]

if not API_KEY or "paste" in API_KEY.lower():
    raise SystemExit("YOUTUBE_API_KEY in .env is missing or still a placeholder.")
if not HANDLES:
    raise SystemExit("CHANNEL_HANDLES in .env is empty.")

# Test the first handle in the list
HANDLE = HANDLES[0] if HANDLES[0].startswith("@") else "@" + HANDLES[0]

url = "https://www.googleapis.com/youtube/v3/channels"
params = {
    "part": "snippet,statistics,contentDetails",
    "forHandle": HANDLE,
    "key": API_KEY,
}

response = requests.get(url, params=params, timeout=30)

if not response.ok:
    try:
        message = response.json()["error"]["message"]
    except Exception:
        message = response.text[:200]
    raise SystemExit(f"HTTP {response.status_code}: {message}")

data = response.json()

if not data.get("items"):
    raise SystemExit(f"No channel found for handle {HANDLE}. Check the spelling.")

channel = data["items"][0]
print("Handle:", HANDLE)
print("Channel:", channel["snippet"]["title"])
print("Channel ID:", channel["id"])
print("Total videos:", channel["statistics"].get("videoCount"))
print("Uploads playlist:", channel["contentDetails"]["relatedPlaylists"]["uploads"])
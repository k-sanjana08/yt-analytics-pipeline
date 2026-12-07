import json
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw")
OUT_DIR = Path("data/processed")


def latest_snapshot():
    """Return the path of the newest raw snapshot."""
    files = sorted(RAW_DIR.glob("snapshot_*.json"))
    if not files:
        raise SystemExit("No snapshot found. Run: python src\\extract.py first.")
    return files[-1]


def build_tables(snapshot):
    """Flatten the nested JSON into two raw tables."""
    snap_date = snapshot["snapshot_date"]
    channels, videos = [], []

    for item in snapshot["channels"]:
        c = item["channel"]
        s = c.get("statistics", {})
        channels.append({
            "snapshot_date": snap_date,
            "channel_id": c["id"],
            "handle": item["handle"],
            "channel_title": c["snippet"]["title"],
            "subscriber_count": s.get("subscriberCount"),
            "video_count": s.get("videoCount"),
            "total_views": s.get("viewCount"),
        })

        for v in item["videos"]:
            sn = v.get("snippet", {})
            st = v.get("statistics", {})
            videos.append({
                "snapshot_date": snap_date,
                "video_id": v["id"],
                "channel_id": c["id"],
                "title": sn.get("title"),
                "published_at": sn.get("publishedAt"),
                "category_id": sn.get("categoryId"),
                "tag_count": len(sn.get("tags", [])),
                "duration_iso": v.get("contentDetails", {}).get("duration"),
                "view_count": st.get("viewCount"),
                "like_count": st.get("likeCount"),
                "comment_count": st.get("commentCount"),
            })

    return pd.DataFrame(channels), pd.DataFrame(videos)


def clean(channels, videos):
    """Fix types, remove bad rows, and add analysis columns."""
    # Numbers arrive from the API as text
    for col in ["subscriber_count", "video_count", "total_views"]:
        channels[col] = pd.to_numeric(channels[col], errors="coerce")
    for col in ["view_count", "like_count", "comment_count"]:
        videos[col] = pd.to_numeric(videos[col], errors="coerce")

    # Remove duplicates and rows missing key fields
    videos = videos.drop_duplicates(subset="video_id")
    videos = videos.dropna(subset=["title", "published_at"]).copy()

    # Dates and durations
    videos["published_at"] = pd.to_datetime(videos["published_at"], utc=True)
    videos["duration_seconds"] = (
        pd.to_timedelta(videos["duration_iso"], errors="coerce").dt.total_seconds()
    )
    videos = videos.drop(columns=["duration_iso"])

    # Time features
    snap_ts = pd.Timestamp(videos["snapshot_date"].iloc[0], tz="UTC")
    videos["publish_year"] = videos["published_at"].dt.year
    videos["publish_dow"] = videos["published_at"].dt.day_name()
    videos["publish_hour"] = videos["published_at"].dt.hour
    videos["days_since_publish"] = (
        (snap_ts - videos["published_at"]).dt.days.clip(lower=1)
    )

    # Title features
    videos["title_length"] = videos["title"].str.len()
    videos["title_word_count"] = videos["title"].str.split().str.len()
    videos["title_has_number"] = videos["title"].str.contains(r"\d", regex=True)
    videos["title_has_question"] = videos["title"].str.contains(r"\?", regex=True)

    # Format feature (Shorts can be up to 3 minutes)
    videos["is_short"] = videos["duration_seconds"] <= 180

    # Performance metrics
    videos["views_per_day"] = (videos["view_count"] / videos["days_since_publish"]).round(2)
    safe_views = videos["view_count"].where(videos["view_count"] > 0)
    videos["engagement_rate"] = (
        (videos["like_count"] + videos["comment_count"]) / safe_views
    ).round(5)

    return channels, videos


def quality_checks(channels, videos):
    """Fail loudly if the data looks wrong."""
    assert videos["video_id"].is_unique, "Duplicate video IDs found"
    assert (videos["view_count"].dropna() >= 0).all(), "Negative view counts found"
    assert videos["channel_id"].isin(channels["channel_id"]).all(), "Orphan videos found"
    print("Quality checks passed")


def main():
    path = latest_snapshot()
    print(f"Reading {path}")
    with open(path, encoding="utf-8") as f:
        snapshot = json.load(f)

    channels, videos = build_tables(snapshot)
    channels, videos = clean(channels, videos)
    quality_checks(channels, videos)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    channels.to_csv(OUT_DIR / "channels.csv", index=False)
    videos.to_csv(OUT_DIR / "videos.csv", index=False)

    # Quick summary per channel
    summary = (
        videos.merge(channels[["channel_id", "handle"]], on="channel_id")
        .groupby("handle")
        .agg(
            videos=("video_id", "count"),
            median_views=("view_count", "median"),
            median_minutes=("duration_seconds", lambda s: round(s.median() / 60, 1)),
            median_engagement=("engagement_rate", "median"),
        )
    )
    print("\n", summary)
    print(f"\nSaved {len(channels)} channels and {len(videos)} videos to {OUT_DIR}/")


if __name__ == "__main__":
    main()
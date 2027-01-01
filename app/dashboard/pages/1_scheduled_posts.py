import sys
import os
import json

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import streamlit as st
from db import get_scheduled_posts, get_all_jobs, get_youtube_uploads
from services.youtube_upload_worker import to_local

css_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "style.css")
if os.path.exists(css_path):
    with open(css_path) as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

st.title("Scheduled Posts")

items = get_scheduled_posts()
youtube_uploads = get_youtube_uploads(["queued", "uploading", "scheduled"])

for upload in youtube_uploads:
    with st.container(border=True):
        col1, col2, col3 = st.columns([2, 3, 2])
        with col1:
            st.markdown("**YouTube** — Uploaded video")
            st.caption("Manage it on the YouTube Upload page")
        with col2:
            st.text(upload.title)
        with col3:
            st.write(f"📅 {to_local(upload.publish_at).strftime('%b %d, %Y — %I:%M %p')}")
            if upload.status != "scheduled":
                st.caption("Still uploading to YouTube")

if not items and youtube_uploads:
    st.stop()

if not items:
    st.info("No approved, scheduled posts yet. Approve and schedule posts from the main App page first.")
    st.stop()

jobs = {job.id: job.file_name for job in get_all_jobs()}

TYPE_LABELS = {
    "facebook_post": "Facebook",
    "linkedin_post": "LinkedIn",
    "x_post": "X (Twitter)",
    "threads_post": "Threads",
    "news_article": "News Article",
    "reel_idea": "Instagram Reel",
    "youtube_idea": "YouTube",
}

for item in items:
    data = json.loads(item.content)
    preview = (data.get("text") or data.get("headline") or data.get("hook")
               or data.get("title") or data.get("seo_title") or "(no preview)")

    with st.container(border=True):
        col1, col2, col3 = st.columns([2, 3, 2])
        with col1:
            st.markdown(f"**{TYPE_LABELS.get(item.content_type, item.content_type)}** — Caption {item.item_index}")
            st.caption(f"From job #{item.job_id} — {jobs.get(item.job_id, 'unknown file')}")
        with col2:
            st.write(preview[:150] + ("..." if len(preview) > 150 else ""))
        with col3:
            st.write(f"📅 {item.scheduled_at.strftime('%b %d, %Y — %I:%M %p')}")
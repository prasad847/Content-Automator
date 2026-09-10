import sys
import os
import json
import html as html_lib
from datetime import datetime, date, time as dtime

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
st.set_page_config(
    page_title="Content Studio",
    layout="wide",
    initial_sidebar_state="expanded",
)
from services.transcription_service import transcribe_audio
from services.content_service import (
    regenerate_single_item, generate_hook, generate_video_caption,
    generate_facebook_posts, generate_linkedin_posts, generate_x_posts, generate_threads_posts,
    generate_news_article, generate_reel_ideas, generate_youtube_ideas,
    SCRIPT_FORMATS, DEFAULT_SCRIPT_FORMAT
)
from services.image_service import generate_image
from services.image_compose_service import compose_hook_on_image
from services.pdf_service import generate_approved_content_pdf, generate_staged_platform_pdf, TYPE_LABELS
from services.publisher_service import PUBLISHERS, publish_item, is_platform_connected
from services.scheduler_service import start_scheduler
from db import (
    get_all_jobs, get_transcript_text, get_content_items,
    update_content_item_status, update_content_item_text,
    regenerate_content_item, get_approved_items,
    approve_post_and_advance, save_hook, approve_hook_and_advance,
    save_image, approve_image_and_complete, update_publish_flags,
    save_final_composition, approve_final, approve_and_schedule, cancel_schedule,
    mark_content_item_failed,
    create_job, save_transcript, save_content_items, update_job_status, log_event,
    reset_and_regenerate_item,
    save_script_format, approve_script_and_advance,
    save_caption, approve_caption_and_advance, reset_video_item_to_script,
    skip_hook_and_advance, skip_image_and_complete, revisit_stage
)
# Video upload is out of scope for this version:
# from db import save_video, approve_video_and_advance

start_scheduler()

css_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "style.css")
if os.path.exists(css_path):
    with open(css_path) as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

STORAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploaded_audio")
os.makedirs(STORAGE_DIR, exist_ok=True)

# Video upload is out of scope for this version - see VIDEO_STAGE_STEPS below.
# VIDEO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploaded_videos")
# os.makedirs(VIDEO_DIR, exist_ok=True)

STAGED_TYPES = ("facebook_post", "linkedin_post", "x_post", "threads_post")

# Types where the user shoots a video against the generated script, then uploads it and
# carries on through caption + thumbnail. A longer pipeline than STAGED_TYPES, but it
# reuses the same hook and image stages at the end.
VIDEO_TYPES = ("reel_idea", "youtube_idea")

VIDEO_STAGE_STEPS = ["Script", "Caption", "Hook", "Thumbnail", "Done"]
VIDEO_STAGE_ORDER = {"script": 0, "caption": 1, "hook": 2, "image": 3, "complete": 4}

# Video upload is out of scope for this version - Reels and YouTube are drafting only,
# with no publishing, so there is nothing for an uploaded file to feed into.
# VIDEO_STAGE_STEPS = ["Script", "Video", "Caption", "Hook", "Thumbnail", "Done"]
# VIDEO_STAGE_ORDER = {"script": 0, "video": 1, "caption": 2, "hook": 3, "image": 4, "complete": 5}
# VIDEO_UPLOAD_EXTENSIONS = ["mp4", "mov", "m4v", "avi", "mkv", "webm"]

# One generator per platform, keyed by content_type - used both to generate every
# platform's content on a fresh upload, and to backfill a single platform later for a
# job that predates it (see CONTENT_GENERATORS.items() below and render_generate_backfill_tab).
CONTENT_GENERATORS = {
    "facebook_post": generate_facebook_posts,
    "linkedin_post": generate_linkedin_posts,
    "x_post": generate_x_posts,
    "threads_post": generate_threads_posts,
    "news_article": generate_news_article,
    "reel_idea": generate_reel_ideas,
    "youtube_idea": generate_youtube_ideas,
}

# Fixed display order for platform tabs, independent of DB/query ordering - the tab
# bar's brand-mark icons (see style.css "PLATFORM TABS") are positioned by nth-child,
# so this order must stay in sync with those icon rules.
PLATFORM_ORDER = (
    "facebook_post", "linkedin_post", "news_article",
    "reel_idea", "x_post", "youtube_idea", "threads_post",
)

PLATFORM_META = {
    "facebook_post": {
        "label": "Facebook", "color": "#1877F2",
        "svg": "<svg viewBox='0 0 24 24' width='22' height='22'><circle cx='12' cy='12' r='12' fill='#1877F2'/>"
               "<text x='12' y='17' font-family='Arial,sans-serif' font-weight='700' font-size='15' "
               "fill='#fff' text-anchor='middle'>f</text></svg>",
    },
    "linkedin_post": {
        "label": "LinkedIn", "color": "#0A66C2",
        "svg": "<svg viewBox='0 0 24 24' width='22' height='22'><rect width='24' height='24' rx='5' fill='#0A66C2'/>"
               "<text x='12' y='16.5' font-family='Arial,sans-serif' font-weight='700' font-size='11' "
               "fill='#fff' text-anchor='middle'>in</text></svg>",
    },
    "x_post": {
        "label": "X (Twitter)", "color": "#111111",
        "svg": "<svg viewBox='0 0 24 24' width='22' height='22'><rect width='24' height='24' rx='5' fill='#111111'/>"
               "<text x='12' y='17' font-family='Arial,sans-serif' font-weight='700' font-size='13' "
               "fill='#fff' text-anchor='middle'>X</text></svg>",
    },
    "news_article": {
        "label": "News Article", "color": "#4B5563",
        "svg": "<svg viewBox='0 0 24 24' width='22' height='22'><rect x='3' y='2' width='18' height='20' rx='2' "
               "fill='none' stroke='#4B5563' stroke-width='2'/>"
               "<line x1='7' y1='7' x2='17' y2='7' stroke='#4B5563' stroke-width='1.8'/>"
               "<line x1='7' y1='12' x2='17' y2='12' stroke='#4B5563' stroke-width='1.8'/>"
               "<line x1='7' y1='17' x2='13' y2='17' stroke='#4B5563' stroke-width='1.8'/></svg>",
    },
    "reel_idea": {
        "label": "Instagram Reels", "color": "#C13584",
        "svg": "<svg viewBox='0 0 24 24' width='22' height='22'><rect x='2' y='2' width='20' height='20' rx='6' "
               "fill='none' stroke='#C13584' stroke-width='2'/>"
               "<circle cx='12' cy='12' r='5' fill='none' stroke='#C13584' stroke-width='2'/>"
               "<circle cx='17.5' cy='6.5' r='1.4' fill='#C13584'/></svg>",
    },
    "youtube_idea": {
        "label": "YouTube", "color": "#FF0000",
        "svg": "<svg viewBox='0 0 24 24' width='22' height='22'><rect x='1' y='4' width='22' height='16' rx='5' "
               "fill='#FF0000'/><polygon points='10,8.5 17,12 10,15.5' fill='#fff'/></svg>",
    },
    "threads_post": {
        "label": "Threads", "color": "#000000",
        "svg": "<svg viewBox='0 0 24 24' width='22' height='22'><circle cx='12' cy='12' r='12' fill='#000'/>"
               "<text x='12' y='16.5' font-family='Arial,sans-serif' font-weight='700' font-size='13' "
               "fill='#fff' text-anchor='middle'>@</text></svg>",
    },
}

STAGE_STEPS = ["Post", "Hook", "Image", "Done"]


def badge(text, kind):
    return f'<span class="badge badge-{kind}"><span class="badge-dot"></span>{text}</span>'


def skipped_stages(item):
    """Which optional stages this item was pushed past, for the stage tracker."""
    passed_over = []
    if item.hook_status == "skipped":
        passed_over.append("hook")
    if item.image_status == "skipped":
        passed_over.append("image")
    return passed_over


def render_skip_button(item_id, label, on_skip, help_text, key_suffix):
    """The Skip control shared by the hook and image stages.

    Skipping is offered on every platform and in both pipelines, so the wording and the
    reassurance that it can be undone live in one place.
    """
    if st.button(label, key=f"skip_{key_suffix}_{item_id}", use_container_width=True):
        on_skip()
        st.rerun()
    st.caption(help_text)


def save_audio_locally(uploaded_file):
    dest_path = os.path.join(STORAGE_DIR, uploaded_file.name)
    with open(dest_path, "wb") as f:
        f.write(uploaded_file.getvalue())
    return dest_path


def render_stage_tracker(current_stage, steps=None, stage_order=None, skipped=None):
    """Connected-line stepper for whichever pipeline the item is on.

    Text platforms run Post -> Hook -> Image -> Done; video platforms run the longer
    Script -> Video -> Caption -> Hook -> Thumbnail -> Done. Both are driven from the
    same renderer by passing the step labels and their stage->index mapping.

    `skipped` names stages the user chose to pass over. They read as a dash rather than
    a tick, so a post published without a hook doesn't look like one that had a hook
    written and approved.
    """
    steps = steps or STAGE_STEPS
    stage_order = stage_order or {"post": 0, "hook": 1, "image": 2, "complete": 3}
    current_index = stage_order.get(current_stage, 0)
    skipped_indexes = {stage_order[s] for s in (skipped or ()) if s in stage_order}

    steps_html = []
    for i, step_name in enumerate(steps):
        if i in skipped_indexes and i < current_index:
            circle, css_class = "–", "upcoming"
        elif i < current_index:
            circle, css_class = "✓", "done"
        elif i == current_index:
            circle, css_class = str(i + 1), "active"
        else:
            circle, css_class = str(i + 1), "upcoming"

        line_class = "done" if i < current_index else "upcoming"
        connector = f'<div class="stepper-line {line_class}"></div>' if i > 0 else ""
        steps_html.append(
            f'{connector}<div class="stepper-step">'
            f'<div class="stepper-circle {css_class}">{circle}</div>'
            f'<div class="stepper-label {css_class}">{html_lib.escape(step_name)}</div>'
            f'</div>'
        )

    st.markdown(f'<div class="stepper-track">{"".join(steps_html)}</div>', unsafe_allow_html=True)


def render_accept_regenerate_edit(item_id, current_value, on_save, on_regenerate, on_accept,
                                   height=100, area_label="Content", show_instructions=False,
                                   instructions_placeholder=""):
    """Generic 3-button pattern: Accept (green) / Regenerate (purple) / Edit -> Save & Accept (blue).

    If show_instructions is True, an optional instructions box is rendered above the button
    row, and its value (or "" if left blank) is passed to on_regenerate so the same Regenerate
    button covers both "regenerate as-is" and "regenerate with instructions"."""
    editing_key = f"editing_{item_id}"
    if editing_key not in st.session_state:
        st.session_state[editing_key] = False

    if not st.session_state[editing_key]:
        st.write(current_value)
        instructions = ""
        if show_instructions:
            instructions = st.text_area(
                "Instructions for regeneration (optional)",
                placeholder=instructions_placeholder,
                key=f"instructions_{item_id}", height=70
            )
        c1, c2, c3 = st.columns(3)
        with c1:
            with st.container(key=f"accept-btn-{item_id}"):
                if st.button("Accept", key=f"acceptbtn_{item_id}", use_container_width=True):
                    on_accept()
                    st.rerun()
        with c2:
            with st.container(key=f"regen-btn-{item_id}"):
                if st.button("Regenerate", key=f"regenbtn_{item_id}", use_container_width=True):
                    if show_instructions:
                        on_regenerate(instructions)
                    else:
                        on_regenerate()
                    st.rerun()
        with c3:
            if st.button("Edit", key=f"editbtn_{item_id}", use_container_width=True):
                st.session_state[editing_key] = True
                st.rerun()
    else:
        new_value = st.text_area(area_label, value=current_value, height=height, key=f"editarea_{item_id}")
        with st.container(key=f"edit-btn-{item_id}"):
            if st.button("Save & Accept", key=f"saveacceptbtn_{item_id}", use_container_width=True):
                on_save(new_value)
                on_accept()
                st.session_state[editing_key] = False
                st.rerun()


# ============ TOP ROW: upload / instructions / job select (bordered, equal-height boxes) ============
jobs = get_all_jobs()
job_labels = [f"Job #{job.id} — {job.file_name} ({job.status})" for job in jobs] if jobs else []

col_upload, col_instructions, col_jobselect = st.columns(
    3,
    gap="small"
)

with col_upload:
    with st.container(border=True, key="topbox-audio"):
        st.markdown("**🎙️ Content audio**")
        content_audio = st.file_uploader("Content audio", type=["mp3", "wav", "m4a"],
                                          key="content_audio", label_visibility="collapsed")


with col_instructions:
    with st.container(border=True, key="topbox-instructions"):
        st.markdown("**📝 Instructions**")
        instructions_text_input = st.text_area("Instructions", key="instructions_text_input",
                                                height=68, label_visibility="collapsed",
                                                placeholder="e.g. 3 educational, 2 motivational")
        char_count = len(instructions_text_input) if instructions_text_input else 0
        st.markdown(f"<div class='char-counter'>{char_count} / 500</div>", unsafe_allow_html=True)

with col_jobselect:
    with st.container(border=True, key="topbox-job"):
        st.markdown("**📂 Job**")
        if jobs:
            selected_label = st.selectbox("Select a job", job_labels, label_visibility="collapsed")
            selected_job = jobs[job_labels.index(selected_label)]
        else:
            st.caption("No jobs yet.")
            selected_job = None

if content_audio is not None:
    if st.button("⚡ Process this upload", type="primary"):
        instructions_text = instructions_text_input.strip() if instructions_text_input else None

        with st.spinner("Saving and transcribing..."):
            content_local_path = save_audio_locally(content_audio)
            drive_file_id = "local_" + content_audio.name
            job = create_job(drive_file_id=drive_file_id, file_name=content_audio.name, instructions=instructions_text)

            try:
                text = transcribe_audio(content_local_path)
                save_transcript(job.id, text)
                log_event(job.id, "transcription", "success")
            except Exception as e:
                log_event(job.id, "transcription", "failed", str(e))
                st.error(f"Transcription failed: {e}")
                st.stop()

        update_job_status(job.id, "generating")
        progress = st.progress(0)
        for i, (content_type, generator_function) in enumerate(CONTENT_GENERATORS.items()):
            try:
                result = generator_function(text, instructions=instructions_text)
                save_content_items(job.id, content_type, result)
                log_event(job.id, content_type, "success")
            except Exception as e:
                log_event(job.id, content_type, "failed", str(e))
            progress.progress((i + 1) / len(CONTENT_GENERATORS))

        update_job_status(job.id, "awaiting_approval")
        st.success(f"Job #{job.id} complete! Select it above to review.")
        st.rerun()

if not jobs:
    st.stop()

st.markdown("<hr class='tight-divider'>", unsafe_allow_html=True)

# ============ Transcript + PDF button, grouped into a single row ============
with st.container(border=True, key="transcript-pdf-row"):
    col_transcript, col_pdf_btn = st.columns(
        [7, 1],
        gap="small"
    )
    with col_transcript:
        with st.expander("View transcript"):
            transcript_text = get_transcript_text(selected_job.id)
            st.write(transcript_text if transcript_text else "No transcript yet.")

    with col_pdf_btn:
        approved_items = get_approved_items(selected_job.id)
        if approved_items:
            pdf_bytes = generate_approved_content_pdf(selected_job, approved_items)
            with st.container(key="pdf-download-btn"):
                st.download_button(f"📄 PDF ({len(approved_items)})", data=pdf_bytes,
                                    file_name=f"job_{selected_job.id}_approved_content.pdf",
                                    mime="application/pdf", use_container_width=True)
        else:
            st.caption("No approved items yet")

content_items = get_content_items(selected_job.id)
if not content_items:
    st.warning("No content generated yet for this job.")
    st.stop()

items_by_type = {}
for item in content_items:
    items_by_type.setdefault(item.content_type, []).append(item)

# Always show every platform tab in its fixed order, whether or not this particular job
# has generated that platform's content yet (e.g. a job created before a new platform,
# like Threads, was added) - a missing one renders as an on-demand "generate" prompt
# instead of disappearing (see render_generate_backfill_tab below).
content_types_present = list(PLATFORM_ORDER)

# Native st.tabs labels can't render HTML/SVG, so tabs carry plain text here;
# the matching brand-mark icon is layered in visually via CSS (see style.css).
tab_labels = [PLATFORM_META.get(ct, {}).get('label', ct) for ct in content_types_present]
tabs = st.tabs(tab_labels)
transcript_text = get_transcript_text(selected_job.id)


def render_platform_banner(content_type):
    meta = PLATFORM_META.get(content_type, {"label": content_type, "color": "#666666", "svg": ""})
    st.markdown(
        f"<div class='platform-banner' style='background:{meta['color']}1A; color:{meta['color']};'>"
        f"<span class='platform-banner-icon'>{meta['svg']}</span>{meta['label']}</div>",
        unsafe_allow_html=True
    )


def render_generate_backfill_tab(content_type, job_id):
    """Shown for a platform tab this job hasn't generated content for yet - typically a
    job created before that platform was added (e.g. Threads). Backfills just this one
    platform on demand instead of requiring the whole audio file to be reprocessed."""
    render_platform_banner(content_type)
    label = PLATFORM_META.get(content_type, {}).get("label", content_type)
    st.info(f"No {label} content generated yet for this job.")
    if st.button(f"⚡ Generate {label} posts", key=f"backfill_{content_type}_{job_id}"):
        with st.spinner(f"Generating {label} posts..."):
            try:
                result = CONTENT_GENERATORS[content_type](transcript_text)
                save_content_items(job_id, content_type, result)
                log_event(job_id, content_type, "success")
            except Exception as e:
                log_event(job_id, content_type, "failed", str(e))
                st.error(f"{label} generation failed. Try again.")
                with st.expander("Technical details"):
                    st.code(str(e))
                st.stop()
        st.rerun()


def render_download_button(content_type, items):
    """Per-tab Download button - same design/behavior as the original Facebook PDF button,
    reused for every platform. Staged platforms (Facebook/LinkedIn/X) export the full
    text+hook+image pipeline for posts that reached "complete"; the rest export whatever's
    been approved, in whatever shape that content type stores (article, hook+script, etc.)."""
    if content_type in STAGED_TYPES:
        platform_label = TYPE_LABELS.get(content_type, content_type)
        short_label = PLATFORM_META.get(content_type, {}).get("label", content_type)
        complete_items = [i for i in items if i.stage == "complete"]
        if complete_items:
            pdf_bytes = generate_staged_platform_pdf(selected_job, complete_items, platform_label)
            file_slug = "facebook_posts" if content_type == "facebook_post" else content_type
            with st.container(key=f"pdf-download-btn-{content_type}"):
                st.download_button(
                    f"📄 Download {short_label} PDF ({len(complete_items)}) - posts, hooks & images",
                    data=pdf_bytes,
                    file_name=f"job_{selected_job.id}_{file_slug}.pdf",
                    mime="application/pdf",
                )
        else:
            st.caption(f"No fully approved {short_label} posts yet (post + hook + image) to export.")
        return

    label = PLATFORM_META.get(content_type, {}).get("label", content_type)
    approved_items = [i for i in items if i.status == "approved"]
    if not approved_items:
        st.caption(f"No approved {label} items yet to export.")
        return

    pdf_bytes = generate_approved_content_pdf(selected_job, approved_items)
    suffix = {"reel_idea": "hooks & scripts", "youtube_idea": "titles & scripts"}.get(content_type, "content")
    with st.container(key=f"pdf-download-btn-{content_type}"):
        st.download_button(
            f"📄 Download {label} PDF ({len(approved_items)}) - {suffix}",
            data=pdf_bytes,
            file_name=f"job_{selected_job.id}_{content_type}.pdf",
            mime="application/pdf",
        )


def render_tab(content_type, items):
    render_platform_banner(content_type)

    with st.container(key=f"platform-section-{content_type}"):
        # Tracked by item_index (stable across regeneration) rather than item.id, because
        # regenerate_content_item() deletes the old row and inserts a new one with a new id -
        # tracking by id would silently snap the selection back to Caption 1 on every regenerate.
        selection_key = f"selected_item_{content_type}"
        if selection_key not in st.session_state:
            st.session_state[selection_key] = items[0].item_index
        selected_item = next((i for i in items if i.item_index == st.session_state[selection_key]), items[0])

        # Top action row - PDF export on the left, Reset (for staged platforms, the selected
        # caption) pinned to the extreme right of the same line, both above the caption cards.
        top_left, top_right = st.columns([5, 1], gap="small")
        with top_left:
            render_download_button(content_type, items)
        resettable = content_type in STAGED_TYPES + VIDEO_TYPES
        with top_right:
            if resettable:
                reset_confirm_key = f"confirm_reset_{selected_item.id}"
                with st.container(key=f"reset-btn-wrap-{selected_item.id}"):
                    if st.button("🔄 Reset", key=f"reset_btn_{selected_item.id}"):
                        st.session_state[reset_confirm_key] = True
                        st.rerun()

        if resettable and st.session_state.get(f"confirm_reset_{selected_item.id}"):
            if content_type in VIDEO_TYPES:
                st.warning(
                    "This discards this idea's script, uploaded video, caption, and thumbnail, "
                    "and generates a brand new idea in its place. This cannot be undone. Continue?"
                )
                reset_label = "Yes, reset this idea"
            else:
                st.warning(
                    "This discards this post's current text, hook, and image, and generates a "
                    "brand new post in its place. This cannot be undone. Continue?"
                )
                reset_label = "Yes, reset this post"

            rc1, rc2 = st.columns(2)
            with rc1:
                if st.button(reset_label, key=f"reset_yes_{selected_item.id}", type="primary",
                             use_container_width=True):
                    with st.spinner("Generating..."):
                        new_content = regenerate_single_item(
                            content_type, transcript_text,
                            script_format=selected_item.script_format,
                        )
                        reset_and_regenerate_item(selected_item.id, new_content)
                    st.session_state[f"confirm_reset_{selected_item.id}"] = False
                    st.rerun()
            with rc2:
                if st.button("Cancel", key=f"reset_cancel_{selected_item.id}", use_container_width=True):
                    st.session_state[f"confirm_reset_{selected_item.id}"] = False
                    st.rerun()

        list_col, detail_col = st.columns([1.15, 4.25], gap="small")

        with list_col:
            for item in items:
                is_selected = st.session_state[selection_key] == item.item_index
                with st.container(border=True, key=f"postcard-{item.id}"):
                    if is_selected:
                        st.markdown("<span class='tile-selected-marker'></span>", unsafe_allow_html=True)
                    status_kind = "approved" if item.status == "approved" else "draft"
                    if content_type in STAGED_TYPES + VIDEO_TYPES and item.stage == "complete":
                        status_kind = "complete"
                    # Video items are ideas to shoot, not captions to post, so the tile
                    # is labelled for what it actually is.
                    tile_noun = "Idea" if content_type in VIDEO_TYPES else "Caption"
                    st.markdown(
                        f"<span class='post-title'>{tile_noun} {item.item_index}</span> {badge(item.status, status_kind)}",
                        unsafe_allow_html=True
                    )
                    if content_type in STAGED_TYPES:
                        st.caption(f"Stage: {item.stage}")
                    elif content_type in VIDEO_TYPES:
                        st.caption(f"Stage: {video_stage(item)}")
                        # Video upload is out of scope for this version:
                        # if item.video_path:
                        #     st.caption("🎬 video uploaded")
                    if item.scheduled_at:
                        st.caption(f"📅 {item.scheduled_at.strftime('%b %d, %I:%M %p')}")
                    # Invisible button absolutely positioned over the whole card (see
                    # style.css "TILE SELECT OVERLAY") so a click anywhere on the tile
                    # selects it, without a separate visible Select control.
                    with st.container(key=f"tilebtn-wrap-{item.id}"):
                        if st.button(f"Select {tile_noun} {item.item_index}", key=f"pick_{item.id}",
                                     use_container_width=True):
                            st.session_state[selection_key] = item.item_index
                            st.rerun()

        data = json.loads(selected_item.content)

        with detail_col:
            with st.container(border=True, key=f"detailcard-{selected_item.id}"):
                detail_noun = "Idea" if content_type in VIDEO_TYPES else "Caption"
                st.markdown(
                    f"<span class='post-title'>{detail_noun} {selected_item.item_index}</span> "
                    f"<span class='post-version'>v{selected_item.version}</span>",
                    unsafe_allow_html=True
                )
                if content_type in STAGED_TYPES:
                    render_stage_tracker(selected_item.stage, skipped=skipped_stages(selected_item))
                    st.divider()
                    render_staged_detail(selected_item, content_type, data)
                elif content_type in VIDEO_TYPES:
                    render_stage_tracker(video_stage(selected_item),
                                         VIDEO_STAGE_STEPS, VIDEO_STAGE_ORDER,
                                         skipped=skipped_stages(selected_item))
                    st.divider()
                    render_video_detail(selected_item, content_type, data)
                else:
                    render_simple_detail(selected_item, content_type, data)


def render_staged_detail(item, content_type, data):
    if item.stage == "post":
        render_accept_regenerate_edit(
            item_id=f"post_{item.id}",
            current_value=data.get("text", ""),
            on_save=lambda new_val: update_content_item_text(item.id, {"text": new_val}),
            on_regenerate=lambda: regenerate_content_item(
                item.id, regenerate_single_item(content_type, transcript_text, previous_text=data.get("text", ""))
            ),
            on_accept=lambda: approve_post_and_advance(item.id),
            height=100, area_label="Post text"
        )

    elif item.stage == "hook":
        st.text_area("Approved post", value=data.get("text", ""), height=80, disabled=True, key=f"locked_text_{item.id}")

        if not item.hook_content:
            initial_hook_instructions = st.text_area(
                "Instructions for the hook (optional)",
                placeholder="Tell the AI what tone or angle you want. Example: curiosity-driven, "
                            "focus on the biggest takeaway, keep it under 8 words. Leave blank for a "
                            "default hook.",
                key=f"initial_hook_instructions_{item.id}", height=70
            )
            gh1, gh2 = st.columns(2)
            with gh1:
                if st.button("Generate hook", key=f"gen_hook_{item.id}", use_container_width=True):
                    with st.spinner("Generating hook..."):
                        try:
                            hook_text = generate_hook(data.get("text", ""), instructions=initial_hook_instructions or None)
                            save_hook(item.id, hook_text)
                        except Exception as e:
                            st.error("Hook generation failed. Try again.")
                            with st.expander("Technical details"):
                                st.code(str(e))
                            st.stop()
                    st.rerun()
            with gh2:
                render_skip_button(
                    item.id, "Skip hook",
                    lambda: skip_hook_and_advance(item.id),
                    "Publishes without a hook line. You can add one later from the final step.",
                    "hook",
                )
        else:
            st.caption(f"Version {item.hook_version}")

            def regenerate_hook(instructions):
                with st.spinner("Regenerating hook..."):
                    try:
                        new_hook = generate_hook(data.get("text", ""), instructions=instructions or None,
                                                  previous_hook=item.hook_content)
                        save_hook(item.id, new_hook)
                    except Exception as e:
                        st.error("Hook generation failed. Try again.")
                        with st.expander("Technical details"):
                            st.code(str(e))
                        st.stop()

            render_accept_regenerate_edit(
                item_id=f"hook_{item.id}",
                current_value=item.hook_content,
                on_save=lambda new_val: save_hook(item.id, new_val),
                on_regenerate=regenerate_hook,
                on_accept=lambda: approve_hook_and_advance(item.id),
                height=60, area_label="Hook",
                show_instructions=True,
                instructions_placeholder="Tell the AI what you want changed. Example: Make it more "
                                          "emotional, shorter, more curiosity-driven, or professional. "
                                          "Leave blank to regenerate as-is."
            )
            render_skip_button(
                item.id, "Skip hook",
                lambda: skip_hook_and_advance(item.id),
                "Discards this hook and publishes without one.",
                "hook_existing",
            )

    elif item.stage == "image":
        st.text_area("Approved post", value=data.get("text", ""), height=80, disabled=True, key=f"locked_text_{item.id}")
        st.text_area("Approved hook", value=item.hook_content or "", height=50, disabled=True, key=f"locked_hook_{item.id}")

        if not item.image_path:
            initial_image_instructions = st.text_area(
                "Instructions for the image (optional)",
                placeholder="Tell the AI what you want. Example: dark background, show a laptop, "
                            "minimalist style. Leave blank for a default image.",
                key=f"initial_img_instructions_{item.id}", height=70
            )
            gi1, gi2 = st.columns(2)
            with gi1:
                if st.button("Generate image", key=f"gen_img_{item.id}", use_container_width=True):
                    with st.spinner("Generating image..."):
                        try:
                            image_path = generate_image(data.get("text", ""), item.hook_content,
                                                          initial_image_instructions or None)
                            save_image(item.id, image_path)
                        except Exception as e:
                            st.error("Image generation failed. Try again or modify your instructions.")
                            with st.expander("Technical details"):
                                st.code(str(e))
                            st.stop()
                    st.rerun()
            with gi2:
                render_skip_button(
                    item.id, "Skip image",
                    lambda: skip_image_and_complete(item.id),
                    "Publishes as a text-only post. You can add an image later from the final step.",
                    "image",
                )
        else:
            st.caption(f"Version {item.image_version}")
            st.image(item.image_path, width=280)

            img_instructions_key = f"img_instructions_{item.id}"
            img_instructions_reset_key = f"{img_instructions_key}_reset"
            # Widget values can't be written after the widget's been instantiated this run,
            # so a pending clear from the previous run is applied here, before the text_area
            # below is created.
            if st.session_state.get(img_instructions_reset_key):
                st.session_state[img_instructions_key] = ""
                st.session_state[img_instructions_reset_key] = False

            image_instructions = st.text_area(
                "Instructions for image regeneration (optional)",
                placeholder="Tell the AI what you want changed. Example: Make it more professional, "
                            "use a darker background, show a person working on a laptop, remove "
                            "unnecessary objects, make it more realistic. Leave blank to regenerate as-is.",
                key=img_instructions_key, height=70
            )

            c1, c2 = st.columns(2)
            with c1:
                with st.container(key=f"regen-btn-img-{item.id}"):
                    if st.button("Regenerate", key=f"regen_img_{item.id}", use_container_width=True):
                        with st.spinner("Regenerating image..."):
                            try:
                                image_path = generate_image(data.get("text", ""), item.hook_content,
                                                              image_instructions or None)
                                save_image(item.id, image_path)
                            except Exception as e:
                                st.error("Image generation failed. Try again or modify your instructions.")
                                with st.expander("Technical details"):
                                    st.code(str(e))
                                st.stop()
                        st.session_state[img_instructions_reset_key] = True
                        st.rerun()
            with c2:
                with st.container(key=f"accept-btn-img-{item.id}"):
                    if st.button("Accept Image", key=f"approve_img_{item.id}", use_container_width=True):
                        approve_image_and_complete(item.id)
                        st.rerun()
            render_skip_button(
                item.id, "Skip image",
                lambda: skip_image_and_complete(item.id),
                "Discards this image and publishes as a text-only post.",
                "image_existing",
            )

    elif item.stage == "complete":
        # Publishable platforms get the richer publish-mode preview further down, so the
        # plain read-only recap is only for types that stop at approve/schedule.
        if content_type not in PUBLISHERS:
            st.text_area("Final post", value=data.get("text", ""), height=80, disabled=True, key=f"final_text_{item.id}")
            st.text_area("Final hook", value=item.hook_content or "", height=50, disabled=True, key=f"final_hook_{item.id}")
            st.divider()

        st.markdown("#### Publish with")

        has_image = bool(item.image_path)
        has_hook = bool(item.hook_content)

        # Only offer combinations the item actually has the pieces for: a skipped image
        # rules out both image modes, and a skipped hook rules out compositing.
        publish_options = []
        if has_image and has_hook:
            publish_options.append("Post + Hook on Image")
        if has_image:
            publish_options.append("Post + Image")
        publish_options.append("Only Post")

        if len(publish_options) == 1:
            publish_mode = publish_options[0]
            missing = [name for name, absent in (("hook", not has_hook), ("image", not has_image)) if absent]
            st.caption(f"Publishing as text only - this post has no {' or '.join(missing)}.")
        else:
            publish_mode = st.radio(
                "Choose how the post should look when published",
                publish_options,
                index=0 if (item.hook_on_image and len(publish_options) > 1) else min(1, len(publish_options) - 1),
                key=f"publish_mode_{item.id}"
            )

        # Anything skipped can still be added: skipping is a shortcut, not a dead end.
        add_back = [s for s in ("hook", "image") if s in skipped_stages(item)]
        if add_back:
            ab_cols = st.columns(len(add_back))
            for col, stage_name in zip(ab_cols, add_back):
                with col:
                    noun = "hook" if stage_name == "hook" else "image"
                    if st.button(f"Add a {noun} after all", key=f"unskip_{stage_name}_{item.id}",
                                 use_container_width=True):
                        revisit_stage(item.id, stage_name)
                        st.rerun()

        want_hook_on_image = publish_mode == "Post + Hook on Image"
        want_text_only = publish_mode == "Only Post"

        if want_hook_on_image != item.hook_on_image:
            save_final_composition(item.id, item.final_image_path, want_hook_on_image)
            st.rerun()

        if want_hook_on_image:
            if item.final_image_path:
                st.markdown("**Preview: hook on image + post**")
                st.image(item.final_image_path, width=320)
            else:
                st.info("Not composed yet. Generate a preview of the hook placed on the image below.")
                if item.image_path:
                    st.image(item.image_path, width=320)
            st.markdown(f"**Post:** {data.get('text', '')}")

            compose_instructions = st.text_area(
                "Instructions for hook + image",
                placeholder="Put the hook at the top, use large bold text, keep the person visible, "
                            "use a clean professional layout.",
                key=f"compose_instructions_{item.id}", height=70
            )
            if st.button("Generate Hook + Image", key=f"compose_btn_{item.id}"):
                with st.spinner("Placing hook on image..."):
                    try:
                        composed_path = compose_hook_on_image(item.image_path, item.hook_content, compose_instructions)
                        save_final_composition(item.id, composed_path, True)
                    except Exception as e:
                        st.error("Could not place the hook on the image. Try again or adjust your instructions.")
                        with st.expander("Technical details"):
                            st.code(str(e))
                        st.stop()
                st.rerun()
        elif want_text_only:
            st.markdown("**Preview: post only**")
            st.markdown(f"**Post:** {data.get('text', '')}")
        else:
            st.markdown("**Preview: image + post**")
            if item.image_path:
                st.image(item.image_path, width=320)
            st.markdown(f"**Post:** {data.get('text', '')}")

        st.divider()
        st.markdown("#### Final Approval")

        publish_image = None if want_text_only else (
            item.final_image_path if (want_hook_on_image and item.final_image_path) else item.image_path
        )
        publish_blocked = want_hook_on_image and not item.final_image_path

        platform_label = PLATFORM_META.get(content_type, {}).get("label", "the platform")

        if item.final_status == "published":
            st.success(f"✅ Successfully published to {platform_label}.")
        elif item.final_status == "scheduled":
            when_str = item.scheduled_at.strftime("%b %d, %Y at %I:%M %p") if item.scheduled_at else "an unset time"
            st.info(f"📅 Approved and scheduled - will publish automatically on {when_str}.")
            with st.container(key=f"cancel-schedule-btn-{item.id}"):
                if st.button("Cancel schedule", key=f"cancel_schedule_{item.id}"):
                    cancel_schedule(item.id)
                    st.rerun()
        else:
            if item.final_status == "final_approved":
                st.info("✅ Approved - ready to publish or schedule.")
            st.caption("Approving is your explicit sign-off on this final version.")

            schedule_open_key = f"show_schedule_picker_{item.id}"
            if schedule_open_key not in st.session_state:
                st.session_state[schedule_open_key] = False

            pc1, pc2, pc3 = st.columns(3)
            with pc1:
                # Any content_type with a publisher registered gets a Publish button;
                # the rest are approve/schedule only.
                if content_type in PUBLISHERS:
                    platform_connected = is_platform_connected(content_type)
                    publish_disabled = publish_blocked or not platform_connected
                    with st.container(key=f"pillbtn-publish-{item.id}"):
                        if st.button(f"🚀  Approve & Publish to {platform_label}", key=f"publish_now_{item.id}",
                                     disabled=publish_disabled, use_container_width=True):
                            with st.spinner(f"Publishing to {platform_label}..."):
                                approve_final(item.id)
                                # Hook text is never duplicated as a separate caption - it's either
                                # burned into the image (hook-on-image mode) or left off entirely.
                                update_publish_flags(item.id, True, False, bool(publish_image))
                                # item is the in-memory object loaded before this click; update_publish_flags
                                # wrote to the DB via its own session, so mirror those flags here too or
                                # publish_item would read the stale pre-click values off `item`.
                                item.publish_include_text = True
                                item.publish_include_hook = False
                                item.publish_include_image = bool(publish_image)
                                item.hook_on_image = want_hook_on_image
                                try:
                                    post_url = publish_item(item)
                                    st.success(f"Successfully published to {platform_label}.")
                                    st.markdown(f"[View post]({post_url})")
                                except Exception as e:
                                    mark_content_item_failed(item.id, str(e))
                                    st.error(f"{platform_label} publishing failed.")
                                    with st.expander("Technical details"):
                                        st.code(str(e))
                            st.rerun()
                    if publish_blocked:
                        st.caption("Generate the hook + image preview above first.")
                    elif not platform_connected:
                        st.caption(f"Connect {platform_label} on the Connections page first.")
            with pc2:
                with st.container(key=f"pillbtn-schedule-{item.id}"):
                    if st.button("✅  Approve & Schedule Date & Time", key=f"schedule_toggle_{item.id}",
                                 disabled=publish_blocked, use_container_width=True):
                        st.session_state[schedule_open_key] = not st.session_state[schedule_open_key]
                        st.rerun()
                if publish_blocked:
                    st.caption("Generate the hook + image preview above first.")
            with pc3:
                with st.container(key=f"pillbtn-group-{item.id}"):
                    # Placeholder only - group scheduling isn't implemented yet.
                    if st.button("🗓️  Schedule in Group (Coming Soon)", key=f"schedule_group_{item.id}",
                                 use_container_width=True):
                        st.info("Scheduling in a group is coming soon.")

            if st.session_state[schedule_open_key]:
                st.markdown("###### Choose when to publish")
                sc1, sc2, sc3, sc4 = st.columns([2, 2, 1, 1])
                with sc1:
                    sched_date = st.date_input("Date", value=date.today(), min_value=date.today(),
                                                key=f"final_sched_date_{item.id}")
                with sc2:
                    sched_time = st.time_input("Time", value=dtime(9, 0), key=f"final_sched_time_{item.id}")
                with sc3:
                    st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
                    if st.button("Confirm", key=f"confirm_schedule_{item.id}", type="primary", use_container_width=True):
                        scheduled_dt = datetime.combine(sched_date, sched_time)
                        approve_and_schedule(item.id, scheduled_dt)
                        update_publish_flags(item.id, True, False, bool(publish_image))
                        st.session_state[schedule_open_key] = False
                        st.rerun()
                with sc4:
                    st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
                    if st.button("Cancel", key=f"cancel_schedule_picker_{item.id}", use_container_width=True):
                        st.session_state[schedule_open_key] = False
                        st.rerun()

            if item.final_status == "failed" and item.error_message:
                with st.expander("Last publish error"):
                    st.code(item.error_message)


def video_stage(item):
    """The item's stage on the video pipeline.

    Two legacy values are mapped rather than rewriting historical rows:
    "post" is the column default from before this pipeline existed, so it reads as the
    start, "script"; and "video" is the upload stage that this version drops, so any
    item left sitting there continues from "caption" instead of a stage that no longer
    renders.
    """
    if item.stage in ("post", None):
        return "script"
    if item.stage == "video":
        return "caption"
    return item.stage


def script_headline(content_type, data):
    """The one-line label above a script: the Reel's hook, or the YouTube title."""
    if content_type == "youtube_idea":
        return data.get("title") or data.get("seo_title", "")
    return data.get("hook", "")


# Video upload is out of scope for this version:
# def save_video_locally(uploaded_file, item_id):
#     """Store an uploaded video under the item's id, so re-uploading replaces cleanly
#     rather than accumulating files that differ only by the browser's filename."""
#     extension = os.path.splitext(uploaded_file.name)[1].lower() or ".mp4"
#     dest_path = os.path.join(VIDEO_DIR, f"item_{item_id}{extension}")
#     with open(dest_path, "wb") as f:
#         f.write(uploaded_file.getvalue())
#     return dest_path


def render_video_detail(item, content_type, data):
    """Instagram Reels / YouTube: script -> caption -> hook -> thumbnail -> done.

    Scoped to drafting in this version: the script is written here, then the caption and
    thumbnail that would accompany the video. Shooting/uploading the video and publishing
    it are both commented out below rather than removed.
    """
    stage = video_stage(item)
    headline = script_headline(content_type, data)
    headline_label = "Title" if content_type == "youtube_idea" else "Hook"
    platform_label = PLATFORM_META.get(content_type, {}).get("label", content_type)

    # ---------- 1. Script ----------
    if stage == "script":
        formats = SCRIPT_FORMATS.get(content_type, {})
        current_format = item.script_format or DEFAULT_SCRIPT_FORMAT.get(content_type)

        if len(formats) > 1:
            format_keys = list(formats)
            chosen_format = st.radio(
                "Script length",
                format_keys,
                index=format_keys.index(current_format) if current_format in format_keys else 0,
                format_func=lambda k: formats[k]["label"],
                horizontal=True,
                key=f"vid_format_{item.id}",
            )
            if chosen_format != current_format:
                save_script_format(item.id, chosen_format)
                st.rerun()
            st.caption(
                "Changing the length only affects the next regeneration - the script below "
                "was written for the length it was generated at."
            )
        else:
            chosen_format = current_format
            only_format = next(iter(formats.values()), None)
            if only_format:
                st.caption(f"Script length: {only_format['label']}")

        editing_key = f"editing_script_{item.id}"
        if editing_key not in st.session_state:
            st.session_state[editing_key] = False

        if not st.session_state[editing_key]:
            st.markdown(f"**{headline_label}:** {headline}")
            st.markdown("**Script:**")
            st.write(data.get("script", ""))

            word_count = len(data.get("script", "").split())
            st.caption(f"{word_count} words - roughly {max(1, round(word_count / 150 * 60))}s spoken")

            script_instructions = st.text_area(
                "Instructions for regeneration (optional)",
                placeholder="Tell the AI what to change. Example: punchier opening, focus on the "
                            "second story, less jargon. Leave blank to regenerate as-is.",
                key=f"vid_script_instr_{item.id}", height=70
            )

            c1, c2, c3 = st.columns(3)
            with c1:
                with st.container(key=f"accept-btn-{item.id}"):
                    if st.button("Accept Script", key=f"vid_accept_script_{item.id}",
                                 use_container_width=True):
                        approve_script_and_advance(item.id)
                        st.rerun()
            with c2:
                with st.container(key=f"regen-btn-{item.id}"):
                    if st.button("Regenerate", key=f"vid_regen_script_{item.id}",
                                 use_container_width=True):
                        with st.spinner("Regenerating script..."):
                            new_content = regenerate_single_item(
                                content_type, transcript_text,
                                previous_text=data.get("script", ""),
                                instructions=script_instructions or None,
                                script_format=chosen_format,
                            )
                            regenerate_content_item(item.id, new_content)
                        st.rerun()
            with c3:
                if st.button("Edit", key=f"vid_edit_script_{item.id}", use_container_width=True):
                    st.session_state[editing_key] = True
                    st.rerun()
        else:
            new_headline = st.text_input(headline_label, value=headline, key=f"vid_headline_{item.id}")
            new_script = st.text_area("Script", value=data.get("script", ""), height=260,
                                      key=f"vid_scriptarea_{item.id}")
            edited = ({"title": new_headline, "script": new_script}
                      if content_type == "youtube_idea"
                      else {"hook": new_headline, "script": new_script})
            with st.container(key=f"edit-btn-{item.id}"):
                if st.button("Save & Accept", key=f"vid_save_script_{item.id}",
                             use_container_width=True):
                    update_content_item_text(item.id, edited)
                    approve_script_and_advance(item.id)
                    st.session_state[editing_key] = False
                    st.rerun()

    # ---------- 2. Video upload: OUT OF SCOPE for this version ----------
    # Reels and YouTube are drafting only here - script, caption, hook, thumbnail -
    # with no publishing, so there is nothing for an uploaded video to feed into.
    # Uncomment this block (and save_video / approve_video_and_advance in db.py, the
    # import in this file, VIDEO_DIR, VIDEO_UPLOAD_EXTENSIONS, save_video_locally, and
    # the Video entry in VIDEO_STAGE_STEPS/ORDER) to restore it.
#     # ---------- 2. Video upload ----------
#     elif stage == "video":
#         st.markdown(f"**{headline_label}:** {headline}")
#         with st.expander("Approved script - shoot against this", expanded=not item.video_path):
#             st.write(data.get("script", ""))
#
#         st.markdown("#### Upload your video")
#         st.caption(
#             f"Shoot the video yourself using the script above, then upload the file here. "
#             f"Accepted formats: {', '.join(VIDEO_UPLOAD_EXTENSIONS)}."
#         )
#
#         uploaded = st.file_uploader(
#             "Video file", type=VIDEO_UPLOAD_EXTENSIONS,
#             key=f"vid_upload_{item.id}", label_visibility="collapsed"
#         )
#         if uploaded is not None:
#             # Streamlit hands back the same file object on every rerun, so this guards
#             # against rewriting the file (and resetting the caption) on each interaction.
#             upload_marker = f"vid_uploaded_marker_{item.id}"
#             marker = f"{uploaded.name}:{uploaded.size}"
#             if st.session_state.get(upload_marker) != marker:
#                 with st.spinner("Saving video..."):
#                     path = save_video_locally(uploaded, item.id)
#                     save_video(item.id, path)
#                 st.session_state[upload_marker] = marker
#                 st.rerun()
#
#         if item.video_path and os.path.exists(item.video_path):
#             size_mb = os.path.getsize(item.video_path) / (1024 * 1024)
#             st.video(item.video_path)
#             st.caption(f"{os.path.basename(item.video_path)} - {size_mb:.1f} MB")
#
#             c1, c2 = st.columns(2)
#             with c1:
#                 with st.container(key=f"accept-btn-vid-{item.id}"):
#                     if st.button("Accept Video", key=f"vid_accept_video_{item.id}",
#                                  use_container_width=True):
#                         approve_video_and_advance(item.id)
#                         st.rerun()
#             with c2:
#                 if st.button("Back to script", key=f"vid_back_script_{item.id}",
#                              use_container_width=True):
#                     reset_video_item_to_script(item.id)
#                     st.session_state.pop(f"vid_uploaded_marker_{item.id}", None)
#                     st.rerun()
#         elif item.video_path:
#             st.error("The saved video file is missing from disk. Upload it again.")
#
    # ---------- 3. Caption ----------
    elif stage == "caption":
        st.markdown(f"**{headline_label}:** {headline}")
        # Video preview is out of scope for this version:
        # if item.video_path and os.path.exists(item.video_path):
        #     st.video(item.video_path)
        with st.expander("Approved script"):
            st.write(data.get("script", ""))
        st.divider()

        caption_noun = "description" if content_type == "youtube_idea" else "caption"

        if not item.caption_content:
            initial_caption_instructions = st.text_area(
                f"Instructions for the {caption_noun} (optional)",
                placeholder="Tell the AI what tone or angle you want. Example: keep it casual, "
                            "lead with the biggest takeaway, no emojis. Leave blank for a default.",
                key=f"vid_init_caption_instr_{item.id}", height=70
            )
            if st.button(f"Generate {caption_noun}", key=f"vid_gen_caption_{item.id}"):
                with st.spinner(f"Writing {caption_noun}..."):
                    try:
                        caption_text = generate_video_caption(
                            content_type, data.get("script", ""), headline,
                            instructions=initial_caption_instructions or None,
                        )
                        save_caption(item.id, caption_text)
                    except Exception as e:
                        st.error(f"Could not write the {caption_noun}. Try again.")
                        with st.expander("Technical details"):
                            st.code(str(e))
                        st.stop()
                st.rerun()
        else:
            st.caption(f"Version {item.caption_version}")

            def regenerate_caption(instructions):
                with st.spinner(f"Rewriting {caption_noun}..."):
                    try:
                        new_caption = generate_video_caption(
                            content_type, data.get("script", ""), headline,
                            instructions=instructions or None,
                            previous_caption=item.caption_content,
                        )
                        save_caption(item.id, new_caption)
                    except Exception as e:
                        st.error(f"Could not rewrite the {caption_noun}. Try again.")
                        with st.expander("Technical details"):
                            st.code(str(e))
                        st.stop()

            render_accept_regenerate_edit(
                item_id=f"caption_{item.id}",
                current_value=item.caption_content,
                on_save=lambda new_val: save_caption(item.id, new_val),
                on_regenerate=regenerate_caption,
                on_accept=lambda: approve_caption_and_advance(item.id),
                height=200, area_label=caption_noun.capitalize(),
                show_instructions=True,
                instructions_placeholder="Tell the AI what you want changed. Example: shorter, "
                                          "more hashtags, stronger opening line. Leave blank to "
                                          "regenerate as-is.",
            )

    # ---------- 4. Thumbnail hook text ----------
    elif stage == "hook":
        st.caption("This is the text that will be placed on the thumbnail.")
        st.text_area(f"Approved {'description' if content_type == 'youtube_idea' else 'caption'}",
                     value=item.caption_content or "", height=110, disabled=True,
                     key=f"vid_locked_caption_{item.id}")

        # The hook is written from the caption rather than the script: it has to work as
        # a few words on an image, and the caption is already the distilled version.
        hook_source = item.caption_content or data.get("script", "")

        if not item.hook_content:
            initial_hook_instructions = st.text_area(
                "Instructions for the thumbnail text (optional)",
                placeholder="Example: 3-5 words, all caps, curiosity-driven. Leave blank for a default.",
                key=f"vid_init_hook_instr_{item.id}", height=70
            )
            vh1, vh2 = st.columns(2)
            with vh1:
                if st.button("Generate thumbnail text", key=f"vid_gen_hook_{item.id}",
                             use_container_width=True):
                    with st.spinner("Writing thumbnail text..."):
                        try:
                            save_hook(item.id, generate_hook(
                                hook_source, instructions=initial_hook_instructions or None))
                        except Exception as e:
                            st.error("Hook generation failed. Try again.")
                            with st.expander("Technical details"):
                                st.code(str(e))
                            st.stop()
                    st.rerun()
            with vh2:
                render_skip_button(
                    item.id, "Skip thumbnail text",
                    lambda: skip_hook_and_advance(item.id),
                    "Leaves the thumbnail without text on it.",
                    "vidhook",
                )
        else:
            st.caption(f"Version {item.hook_version}")

            def regenerate_video_hook(instructions):
                with st.spinner("Rewriting thumbnail text..."):
                    try:
                        save_hook(item.id, generate_hook(
                            hook_source, instructions=instructions or None,
                            previous_hook=item.hook_content))
                    except Exception as e:
                        st.error("Hook generation failed. Try again.")
                        with st.expander("Technical details"):
                            st.code(str(e))
                        st.stop()

            render_accept_regenerate_edit(
                item_id=f"vidhook_{item.id}",
                current_value=item.hook_content,
                on_save=lambda new_val: save_hook(item.id, new_val),
                on_regenerate=regenerate_video_hook,
                on_accept=lambda: approve_hook_and_advance(item.id),
                height=60, area_label="Thumbnail text",
                show_instructions=True,
                instructions_placeholder="Example: shorter, bolder, more curiosity. Leave blank "
                                          "to regenerate as-is.",
            )
            render_skip_button(
                item.id, "Skip thumbnail text",
                lambda: skip_hook_and_advance(item.id),
                "Discards this text and leaves the thumbnail plain.",
                "vidhook_existing",
            )

    # ---------- 5. Thumbnail image ----------
    elif stage == "image":
        st.text_area("Thumbnail text", value=item.hook_content or "", height=50, disabled=True,
                     key=f"vid_locked_hook_{item.id}")

        image_source = item.caption_content or data.get("script", "")

        if not item.image_path:
            initial_image_instructions = st.text_area(
                "Instructions for the thumbnail image (optional)",
                placeholder="Example: bold colours, high contrast, a person's face on the right, "
                            "space at the top for text. Leave blank for a default.",
                key=f"vid_init_img_instr_{item.id}", height=70
            )
            vi1, vi2 = st.columns(2)
            with vi1:
                if st.button("Generate thumbnail", key=f"vid_gen_img_{item.id}",
                             use_container_width=True):
                    with st.spinner("Generating thumbnail..."):
                        try:
                            save_image(item.id, generate_image(
                                image_source, item.hook_content, initial_image_instructions or None))
                        except Exception as e:
                            st.error("Thumbnail generation failed. Try again or adjust your instructions.")
                            with st.expander("Technical details"):
                                st.code(str(e))
                            st.stop()
                    st.rerun()
            with vi2:
                render_skip_button(
                    item.id, "Skip thumbnail",
                    lambda: skip_image_and_complete(item.id),
                    "Publishes without a custom thumbnail - the platform picks a frame from the video.",
                    "vidimage",
                )
        else:
            st.caption(f"Version {item.image_version}")
            st.image(item.image_path, width=320)

            image_instructions = st.text_area(
                "Instructions for regeneration (optional)",
                placeholder="Example: brighter, less busy, leave room at the top for the text. "
                            "Leave blank to regenerate as-is.",
                key=f"vid_img_instr_{item.id}", height=70
            )

            c1, c2 = st.columns(2)
            with c1:
                with st.container(key=f"regen-btn-img-{item.id}"):
                    if st.button("Regenerate", key=f"vid_regen_img_{item.id}",
                                 use_container_width=True):
                        with st.spinner("Regenerating thumbnail..."):
                            try:
                                save_image(item.id, generate_image(
                                    image_source, item.hook_content, image_instructions or None))
                            except Exception as e:
                                st.error("Thumbnail generation failed. Try again.")
                                with st.expander("Technical details"):
                                    st.code(str(e))
                                st.stop()
                        st.rerun()
            with c2:
                with st.container(key=f"accept-btn-img-{item.id}"):
                    if st.button("Accept Thumbnail", key=f"vid_approve_img_{item.id}",
                                 use_container_width=True):
                        approve_image_and_complete(item.id)
                        st.rerun()
            render_skip_button(
                item.id, "Skip thumbnail",
                lambda: skip_image_and_complete(item.id),
                "Discards this thumbnail - the platform picks a frame from the video instead.",
                "vidimage_existing",
            )

    # ---------- 6. Complete ----------
    elif stage == "complete":
        caption_noun = "Description" if content_type == "youtube_idea" else "Caption"

        st.markdown("#### Thumbnail")

        has_thumb = bool(item.image_path)
        has_thumb_text = bool(item.hook_content)

        if not has_thumb:
            st.caption(
                "No custom thumbnail on this video - the platform will pick a frame from it."
            )
            want_text_on_thumb = False
        elif not has_thumb_text:
            st.caption("Plain thumbnail - no text was written for it.")
            want_text_on_thumb = False
        else:
            thumb_mode = st.radio(
                "How the thumbnail should look",
                ["Thumbnail + text", "Plain thumbnail"],
                index=0 if item.hook_on_image else 1,
                key=f"vid_thumb_mode_{item.id}",
            )
            want_text_on_thumb = thumb_mode == "Thumbnail + text"

        if want_text_on_thumb != item.hook_on_image:
            save_final_composition(item.id, item.final_image_path, want_text_on_thumb)
            st.rerun()

        # Skipping is a shortcut, not a dead end - either piece can still be added.
        vid_add_back = [s for s in ("hook", "image") if s in skipped_stages(item)]
        if vid_add_back:
            vb_cols = st.columns(len(vid_add_back))
            for col, stage_name in zip(vb_cols, vid_add_back):
                with col:
                    noun = "thumbnail text" if stage_name == "hook" else "thumbnail"
                    if st.button(f"Add a {noun} after all", key=f"vid_unskip_{stage_name}_{item.id}",
                                 use_container_width=True):
                        revisit_stage(item.id, stage_name)
                        st.rerun()

        if want_text_on_thumb:
            if item.final_image_path:
                st.image(item.final_image_path, width=320)
            else:
                st.info("Not composed yet. Generate the thumbnail with its text below.")
                if item.image_path:
                    st.image(item.image_path, width=320)

            compose_instructions = st.text_area(
                "Instructions for text placement",
                placeholder="Put the text at the top, large and bold, keep the subject visible.",
                key=f"vid_compose_instr_{item.id}", height=70
            )
            if st.button("Generate Thumbnail + Text", key=f"vid_compose_btn_{item.id}"):
                with st.spinner("Placing text on thumbnail..."):
                    try:
                        composed = compose_hook_on_image(
                            item.image_path, item.hook_content, compose_instructions)
                        save_final_composition(item.id, composed, True)
                    except Exception as e:
                        st.error("Could not place the text on the thumbnail. Try again.")
                        with st.expander("Technical details"):
                            st.code(str(e))
                        st.stop()
                st.rerun()
        elif item.image_path:
            st.image(item.image_path, width=320)

        # ---------- Publishing: OUT OF SCOPE for this version ----------
        # Reels and YouTube are scoped to drafting only. There is no publisher for
        # either platform, so final approval and scheduling would mark an item ready
        # for something that can never run. The caption and thumbnail above are the
        # deliverable; export them with the Download PDF button on this tab.
        st.divider()
        st.markdown(f"**{caption_noun}:**")
        st.write(item.caption_content or "")
        st.divider()
        st.info(
            f"Drafting complete. Publishing to {platform_label} isn't part of this "
            "version - use Download PDF above to hand off the script, caption and thumbnail."
        )

        # --- Original publishing block, kept verbatim for restoration ---
        #         st.divider()
        #         st.markdown("#### Final video")
        #         if item.video_path and os.path.exists(item.video_path):
        #             st.video(item.video_path)
        #         else:
        #             st.error("The video file is missing from disk. Re-upload it from the video stage.")
        #
        #         st.markdown(f"**{caption_noun}:**")
        #         st.write(item.caption_content or "")
        #
        #         st.divider()
        #         st.markdown("#### Final Approval")
        #
        #         publish_blocked = want_text_on_thumb and not item.final_image_path
        #
        #         if item.final_status == "published":
        #             st.success(f"✅ Published to {platform_label}.")
        #         elif item.final_status == "scheduled":
        #             when_str = (item.scheduled_at.strftime("%b %d, %Y at %I:%M %p")
        #                         if item.scheduled_at else "an unset time")
        #             st.info(f"📅 Approved and scheduled for {when_str}.")
        #             with st.container(key=f"cancel-schedule-btn-{item.id}"):
        #                 if st.button("Cancel schedule", key=f"vid_cancel_sched_{item.id}"):
        #                     cancel_schedule(item.id)
        #                     st.rerun()
        #         else:
        #             if item.final_status == "final_approved":
        #                 st.info("✅ Approved - ready to publish once the platform is connected.")
        #
        #             # No publisher exists for Reels or YouTube yet, so this mirrors the News Article
        #             # flow: approval and scheduling are real, the external upload is not wired up.
        #             st.caption(
        #                 f"{platform_label} publishing isn't connected yet. Approving marks the video, "
        #                 f"{caption_noun.lower()} and thumbnail as final so they're ready to post."
        #             )
        #
        #             schedule_open_key = f"vid_show_sched_{item.id}"
        #             if schedule_open_key not in st.session_state:
        #                 st.session_state[schedule_open_key] = False
        #
        #             pc1, pc2 = st.columns(2)
        #             with pc1:
        #                 with st.container(key=f"accept-btn-final-{item.id}"):
        #                     if st.button("✅  Approve", key=f"vid_approve_final_{item.id}",
        #                                  disabled=publish_blocked, use_container_width=True):
        #                         approve_final(item.id)
        #                         st.rerun()
        #             with pc2:
        #                 with st.container(key=f"pillbtn-schedule-{item.id}"):
        #                     if st.button("📅  Approve & Schedule", key=f"vid_sched_toggle_{item.id}",
        #                                  disabled=publish_blocked, use_container_width=True):
        #                         st.session_state[schedule_open_key] = not st.session_state[schedule_open_key]
        #                         st.rerun()
        #
        #             if publish_blocked:
        #                 st.caption("Generate the thumbnail with its text above first.")
        #
        #             if st.session_state[schedule_open_key] and not publish_blocked:
        #                 sc1, sc2, sc3 = st.columns([2, 2, 1])
        #                 with sc1:
        #                     sched_date = st.date_input("Date", value=date.today(), min_value=date.today(),
        #                                                 key=f"vid_sched_date_{item.id}")
        #                 with sc2:
        #                     sched_time = st.time_input("Time", value=dtime(9, 0),
        #                                                 key=f"vid_sched_time_{item.id}")
        #                 with sc3:
        #                     st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        #                     if st.button("Confirm", key=f"vid_sched_confirm_{item.id}",
        #                                  use_container_width=True):
        #                         approve_and_schedule(item.id, datetime.combine(sched_date, sched_time))
        #                         st.session_state[schedule_open_key] = False
        #                         st.rerun()


def render_simple_detail(item, content_type, data):
    if content_type == "news_article":
        preview = f"**{data.get('headline', '')}**\n\n{data.get('body', '')}"
    elif content_type == "reel_idea":
        preview = f"**Hook:** {data.get('hook', '')}\n\n**Script:** {data.get('script', '')}"
    elif content_type == "youtube_idea":
        # Falls back to the older "seo_title" key for items generated before the
        # schema was simplified down to just title + script.
        title = data.get("title") or data.get("seo_title", "")
        preview = f"**Title:** {title}\n\n**Script:** {data.get('script', '')}"
    else:
        preview = str(data)

    editing_key = f"editing_simple_{item.id}"
    if editing_key not in st.session_state:
        st.session_state[editing_key] = False

    if not st.session_state[editing_key]:
        st.markdown(preview)
        c1, c2, c3 = st.columns(3)
        with c1:
            with st.container(key=f"accept-btn-{item.id}"):
                if st.button("Accept", key=f"acceptbtn_{item.id}", use_container_width=True):
                    update_content_item_status(item.id, "approved")
                    st.rerun()
        with c2:
            with st.container(key=f"regen-btn-{item.id}"):
                if st.button("Regenerate", key=f"regenbtn_{item.id}", use_container_width=True):
                    with st.spinner("Regenerating..."):
                        new_content = regenerate_single_item(content_type, transcript_text, previous_text=preview)
                        regenerate_content_item(item.id, new_content)
                    st.rerun()
        with c3:
            if st.button("Edit", key=f"editbtn_{item.id}", use_container_width=True):
                st.session_state[editing_key] = True
                st.rerun()
    else:
        if content_type == "news_article":
            new_headline = st.text_input("Headline", value=data.get("headline", ""), key=f"headline_{item.id}")
            new_body = st.text_area("Body", value=data.get("body", ""), height=200, key=f"body_{item.id}")
            edited_data = {"headline": new_headline, "body": new_body}
        elif content_type == "reel_idea":
            new_hook = st.text_input("Hook", value=data.get("hook", ""), key=f"hook_{item.id}")
            new_script = st.text_area("Script", value=data.get("script", ""), height=160, key=f"script_{item.id}")
            edited_data = {"hook": new_hook, "script": new_script}
        elif content_type == "youtube_idea":
            new_title = st.text_input("Title", value=data.get("title") or data.get("seo_title", ""), key=f"title_{item.id}")
            new_script = st.text_area("Script", value=data.get("script", ""), height=160, key=f"yt_script_{item.id}")
            edited_data = {"title": new_title, "script": new_script}
        else:
            edited_data = data

        with st.container(key=f"edit-btn-{item.id}"):
            if st.button("Save & Accept", key=f"saveacceptbtn_{item.id}", use_container_width=True):
                update_content_item_text(item.id, edited_data)
                update_content_item_status(item.id, "approved")
                st.session_state[editing_key] = False
                st.rerun()

    # News Article is the one "simple" type that still gets a schedule step, mirroring the
    # Facebook/LinkedIn/X "Approve & Schedule" workflow - the actual external publish stays
    # disabled until a News Article integration exists (services/scheduler_service.py only
    # picks up due items whose content_type has a publisher registered in PUBLISHERS).
    if content_type == "news_article" and not st.session_state[editing_key] and item.status == "approved":
        st.divider()
        st.markdown("#### Schedule")

        if item.final_status == "scheduled":
            when_str = item.scheduled_at.strftime("%b %d, %Y at %I:%M %p") if item.scheduled_at else "an unset time"
            st.info(f"📅 Scheduled - will be marked ready to publish on {when_str} once News Article "
                    f"publishing is connected.")
            with st.container(key=f"cancel-schedule-btn-{item.id}"):
                if st.button("Cancel schedule", key=f"cancel_schedule_{item.id}"):
                    cancel_schedule(item.id)
                    st.rerun()
        else:
            st.caption("Publishing isn't connected yet for News Article - this only marks when it "
                       "should go out once it is.")
            sc1, sc2, sc3 = st.columns([2, 2, 1])
            with sc1:
                sched_date = st.date_input("Date", value=date.today(), min_value=date.today(),
                                            key=f"news_sched_date_{item.id}")
            with sc2:
                sched_time = st.time_input("Time", value=dtime(9, 0), key=f"news_sched_time_{item.id}")
            with sc3:
                st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
                if st.button("Schedule", key=f"news_schedule_btn_{item.id}", use_container_width=True):
                    scheduled_dt = datetime.combine(sched_date, sched_time)
                    approve_and_schedule(item.id, scheduled_dt)
                    st.rerun()


for tab, content_type in zip(tabs, content_types_present):
    with tab:
        if content_type not in items_by_type:
            render_generate_backfill_tab(content_type, selected_job.id)
        else:
            render_tab(content_type, items_by_type[content_type])
import os
import json
import re
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

client = Groq()
MODEL = "openai/gpt-oss-120b"

SYSTEM_PROMPT = (
    "You are a social media content strategist. You will be given a transcript "
    "of a talk or podcast episode. Generate content based ONLY on what's actually "
    "said in the transcript - don't invent facts, names, or statistics not present "
    "in it. Respond with ONLY valid JSON. No markdown formatting, no code fences, "
    "no explanation or preamble - just the raw JSON object."
)


# Long-form output (a full 8-12 minute YouTube script is 1200-1800 words, roughly
# 2000-2500 tokens) overruns the default budget and comes back as truncated JSON, which
# fails to parse on every retry. Those calls pass LONG_FORM_MAX_TOKENS instead.
DEFAULT_MAX_TOKENS = 4000
LONG_FORM_MAX_TOKENS = 8000


def _call_model(user_prompt, max_tokens=DEFAULT_MAX_TOKENS):
    response = client.chat.completions.create(
        model=MODEL,
        max_tokens=max_tokens,
        temperature=1.0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ]
    )
    return response.choices[0].message.content


def _parse_json(raw_text):
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1]
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    cleaned = cleaned.strip()
    cleaned = re.sub(r",\s*([\]}])", r"\1", cleaned)
    return json.loads(cleaned)


def _call_model_with_retry(prompt, max_attempts=3, max_tokens=DEFAULT_MAX_TOKENS):
    last_error = None
    for attempt in range(1, max_attempts + 1):
        raw_text = _call_model(prompt, max_tokens=max_tokens)
        try:
            return _parse_json(raw_text)
        except json.JSONDecodeError as e:
            last_error = e
            print(f"    (attempt {attempt}/{max_attempts}) JSON parse failed, retrying...")
    raise last_error


def _instruction_note(instructions):
    """Build a prompt fragment from optional client instructions."""
    if not instructions:
        return ""
    return (
        "\n\nSPECIFIC INSTRUCTIONS FROM THE CLIENT (follow these precisely - "
        "e.g. tone, category ratios, focus areas): " + instructions
    )


def generate_facebook_posts(transcript_text, instructions=None):
    prompt = (
        "Based on this transcript, write 5 completely distinct Facebook posts. "
        "Each MUST use a different angle - for example: "
        "1) a bold opinion/hot take, 2) a personal story or anecdote style, "
        "3) a practical tip or how-to, 4) a question that sparks discussion, "
        "5) a surprising fact or statistic from the transcript. "
        "Do not reuse the same opening line or sentence structure across posts. "
        "Conversational, 80-150 words each."
        + _instruction_note(instructions) +
        "\n\nTranscript:\n" + transcript_text + "\n\n"
        "Respond with ONLY this JSON structure:\n"
        '{"posts": [{"text": "..."}, {"text": "..."}, {"text": "..."}, {"text": "..."}, {"text": "..."}]}'
    )
    result = _call_model_with_retry(prompt)
    return result.get("posts", [])


def generate_linkedin_posts(transcript_text, instructions=None):
    prompt = (
        "Based on this transcript, write 5 distinct LinkedIn posts. "
        "Professional tone, insight-driven, 100-200 words, ending with a question to engage readers."
        + _instruction_note(instructions) +
        "\n\nTranscript:\n" + transcript_text + "\n\n"
        "Respond with ONLY this JSON structure:\n"
        '{"posts": [{"text": "..."}, {"text": "..."}, {"text": "..."}, {"text": "..."}, {"text": "..."}]}'
    )
    result = _call_model_with_retry(prompt)
    return result.get("posts", [])


def generate_x_posts(transcript_text, instructions=None):
    prompt = (
        "Based on this transcript, write 5 completely distinct X (Twitter) posts. "
        "Each MUST use a different style - for example: "
        "1) a bold one-liner, 2) a mini-thread style with a colon and list, "
        "3) a question, 4) a contrarian take, 5) a quote-style insight from the talk. "
        "Do not reuse the same opening words or structure across posts. "
        "Each under 280 characters, punchy."
        + _instruction_note(instructions) +
        "\n\nTranscript:\n" + transcript_text + "\n\n"
        "Respond with ONLY this JSON structure:\n"
        '{"posts": [{"text": "..."}, {"text": "..."}, {"text": "..."}, {"text": "..."}, {"text": "..."}]}'
    )
    result = _call_model_with_retry(prompt)
    return result.get("posts", [])


def generate_threads_posts(transcript_text, instructions=None):
    prompt = (
        "Based on this transcript, write 5 completely distinct Threads posts. "
        "Each MUST use a different style - for example: "
        "1) a bold one-liner, 2) a short numbered-list style insight, "
        "3) a question that invites replies, 4) a relatable, conversational take, "
        "5) a quick behind-the-scenes note from the talk. "
        "Do not reuse the same opening words or structure across posts. "
        "Each under 500 characters, casual and conversational."
        + _instruction_note(instructions) +
        "\n\nTranscript:\n" + transcript_text + "\n\n"
        "Respond with ONLY this JSON structure:\n"
        '{"posts": [{"text": "..."}, {"text": "..."}, {"text": "..."}, {"text": "..."}, {"text": "..."}]}'
    )
    result = _call_model_with_retry(prompt)
    return result.get("posts", [])


def generate_news_article(transcript_text, instructions=None):
    prompt = (
        "Based on this transcript, write 1 news-style article summarizing "
        "the key points. Third person, 300-500 words, include a headline."
        + _instruction_note(instructions) +
        "\n\nTranscript:\n" + transcript_text + "\n\n"
        "Respond with ONLY this JSON structure:\n"
        '{"headline": "...", "body": "..."}'
    )
    result = _call_model_with_retry(prompt)
    return [result]


# Script length targets per platform format. Word counts are derived from an average
# speaking pace of roughly 150 words per minute, so the script the user reads out lands
# close to the runtime the format actually expects.
SCRIPT_FORMATS = {
    "reel_idea": {
        "short": {
            "label": "Short (up to 30s)",
            "brief": "a SHORT Instagram Reel of about 20-30 seconds. Write roughly 55-80 "
                     "words of spoken script - one single idea, delivered fast, no preamble. "
                     "Get to the point in the first sentence.",
        },
        "long": {
            "label": "Long (up to 90s)",
            "brief": "a LONGER Instagram Reel of about 60-90 seconds. Write roughly 150-220 "
                     "words of spoken script - room for a setup, two or three supporting "
                     "beats, and a closing line, but keep the pace tight throughout.",
        },
    },
    "youtube_idea": {
        "full": {
            "label": "Full-length (8-12 min)",
            "brief": "a FULL-LENGTH YouTube video of about 8-12 minutes. Write roughly "
                     "1200-1800 words of spoken script, structured with a cold-open hook, "
                     "an intro that states what the viewer will learn, three to five main "
                     "sections with clear verbal transitions between them, and an outro "
                     "with a call to action. Write it as spoken narration, not bullet notes.",
        },
    },
}

DEFAULT_SCRIPT_FORMAT = {"reel_idea": "short", "youtube_idea": "full"}


def script_format_brief(content_type, script_format):
    """The length instruction for a content type + format, falling back to its default."""
    formats = SCRIPT_FORMATS.get(content_type, {})
    chosen = formats.get(script_format) or formats.get(DEFAULT_SCRIPT_FORMAT.get(content_type, ""))
    return chosen["brief"] if chosen else ""


def generate_reel_ideas(transcript_text, instructions=None, script_format="short"):
    prompt = (
        "Based on this transcript, generate exactly 5 Instagram Reel ideas. The user will "
        "take these and shoot the actual video themselves, so each needs only: a hook "
        "(first 3 seconds, scroll-stopping) and a complete script.\n\n"
        "Each script must be written for "
        + script_format_brief("reel_idea", script_format)
        + _instruction_note(instructions) +
        "\n\nTranscript:\n" + transcript_text + "\n\n"
        "Respond with ONLY this JSON structure:\n"
        '{"reels": [{"hook": "...", "script": "..."}]}\n'
        '(Provide exactly 5 items in the "reels" array.)'
    )
    # Five long-format reel scripts approach the default budget, so they get the
    # long-form one too rather than risking a truncated response.
    budget = LONG_FORM_MAX_TOKENS if script_format == "long" else DEFAULT_MAX_TOKENS
    result = _call_model_with_retry(prompt, max_tokens=budget)
    return result.get("reels", [])


def generate_youtube_ideas(transcript_text, instructions=None, script_format="full", count=5):
    """Generate YouTube ideas one call per video.

    Five full-length scripts in a single response run to well over 10,000 tokens, which
    truncates the JSON mid-string and fails every retry. Asking for one video at a time
    keeps each response comfortably inside the budget; previously used titles are passed
    back in so the set stays varied despite being generated independently.
    """
    videos = []
    used_titles = []

    for _ in range(count):
        avoid_note = ""
        if used_titles:
            avoid_note = (
                "\n\nThese video ideas have already been written, so pick a clearly "
                "different angle and topic from all of them:\n- " + "\n- ".join(used_titles)
            )

        prompt = (
            "Based on this transcript, generate 1 YouTube video idea. The user will take "
            "this and shoot the actual video themselves, so it needs only: an SEO-optimized "
            "title and a complete script.\n\n"
            "The script must be written for "
            + script_format_brief("youtube_idea", script_format)
            + _instruction_note(instructions) + avoid_note +
            "\n\nTranscript:\n" + transcript_text + "\n\n"
            "Respond with ONLY this JSON structure:\n"
            '{"title": "...", "script": "..."}'
        )
        video = _call_model_with_retry(prompt, max_tokens=LONG_FORM_MAX_TOKENS)
        if video.get("title"):
            used_titles.append(video["title"])
        videos.append(video)

    return videos


def generate_video_caption(content_type, script_text, title_or_hook="",
                           instructions=None, previous_caption=None):
    """Write the caption/description that accompanies an already-shot video.

    Instagram and YouTube want very different things here - a Reel caption is short and
    conversational with hashtags, a YouTube description is longer, front-loads the value
    for search, and carries chapters - so the two get separate briefs.
    """
    briefs = {
        "reel_idea": (
            "Write ONE Instagram Reel caption for this video. Conversational and punchy, "
            "under 125 words so it isn't truncated in the feed. Open with a line that makes "
            "someone stop scrolling, then add context. End with a question or call to action, "
            "then 5-10 relevant hashtags on their own line."
        ),
        "youtube_idea": (
            "Write ONE YouTube video description for this video. First two lines must work "
            "standalone as the search snippet and state the value clearly. Then 100-200 words "
            "expanding on what the video covers, then a short list of 5-8 relevant tags/keywords "
            "on their own line prefixed with #."
        ),
    }

    brief = briefs.get(content_type, briefs["reel_idea"])

    avoid_repeat_note = ""
    if previous_caption:
        avoid_repeat_note = (
            "\n\nIMPORTANT: The previous caption was:\n\"" + previous_caption + "\"\n"
            "Write a meaningfully different one - a different opening line, angle, and "
            "structure. Do not just swap a few words."
        )

    context = f"Title/hook: {title_or_hook}\n\n" if title_or_hook else ""

    prompt = (
        brief
        + _instruction_note(instructions) + avoid_repeat_note +
        "\n\nThe video was shot from this script:\n" + context + script_text + "\n\n"
        "Respond with ONLY this JSON structure:\n"
        '{"caption": "..."}'
    )
    result = _call_model_with_retry(prompt)
    return result.get("caption", "")


def regenerate_single_item(content_type, transcript_text, previous_text=None, instructions=None,
                           script_format=None):
    avoid_repeat_note = ""
    if previous_text:
        avoid_repeat_note = (
            "\n\nIMPORTANT: The previous version was:\n\"" + previous_text + "\"\n"
            "Write something meaningfully different - a different angle, opening line, "
            "and structure. Do not just tweak a few words."
        )

    note = _instruction_note(instructions) + avoid_repeat_note

    prompts = {
        "facebook_post": (
            "Based on this transcript, write 1 Facebook post. "
            "Conversational, 80-150 words." + note +
            "\n\nTranscript:\n" + transcript_text +
            "\n\nRespond with ONLY this JSON structure:\n"
            '{"text": "..."}'
        ),
        "linkedin_post": (
            "Based on this transcript, write 1 LinkedIn post. "
            "Professional tone, insight-driven, 100-200 words, ending with a question." + note +
            "\n\nTranscript:\n" + transcript_text +
            "\n\nRespond with ONLY this JSON structure:\n"
            '{"text": "..."}'
        ),
        "x_post": (
            "Based on this transcript, write 1 X (Twitter) post. "
            "Under 280 characters, punchy, one specific idea." + note +
            "\n\nTranscript:\n" + transcript_text +
            "\n\nRespond with ONLY this JSON structure:\n"
            '{"text": "..."}'
        ),
        "threads_post": (
            "Based on this transcript, write 1 Threads post. "
            "Casual, conversational tone, under 500 characters, one specific idea." + note +
            "\n\nTranscript:\n" + transcript_text +
            "\n\nRespond with ONLY this JSON structure:\n"
            '{"text": "..."}'
        ),
        "news_article": (
            "Based on this transcript, write 1 news-style article. "
            "Third person, 300-500 words, include a headline." + note +
            "\n\nTranscript:\n" + transcript_text +
            "\n\nRespond with ONLY this JSON structure:\n"
            '{"headline": "...", "body": "..."}'
        ),
        "reel_idea": (
            "Based on this transcript, generate 1 Instagram Reel idea with a hook "
            "and a complete script. The script must be written for "
            + script_format_brief("reel_idea", script_format) + note +
            "\n\nTranscript:\n" + transcript_text +
            "\n\nRespond with ONLY this JSON structure:\n"
            '{"hook": "...", "script": "..."}'
        ),
        "youtube_idea": (
            "Based on this transcript, generate 1 YouTube video idea with an SEO title "
            "and a complete script. The script must be written for "
            + script_format_brief("youtube_idea", script_format) + note +
            "\n\nTranscript:\n" + transcript_text +
            "\n\nRespond with ONLY this JSON structure:\n"
            '{"title": "...", "script": "..."}'
        ),
    }

    prompt = prompts.get(content_type)
    if not prompt:
        raise ValueError(f"Unknown content_type: {content_type}")

    # A single full-length YouTube script, or a long reel script, needs the bigger budget
    # for the same reason the batch generators do.
    long_form = content_type == "youtube_idea" or (
        content_type == "reel_idea" and script_format == "long"
    )
    return _call_model_with_retry(
        prompt, max_tokens=LONG_FORM_MAX_TOKENS if long_form else DEFAULT_MAX_TOKENS
    )


def generate_hook(approved_post_text, instructions=None, previous_hook=None):
    """Generate a short, scroll-stopping hook line for an already-approved post."""
    note = _instruction_note(instructions)

    avoid_repeat_note = ""
    if previous_hook:
        avoid_repeat_note = (
            "\n\nIMPORTANT: The previous hook was: \"" + previous_hook + "\"\n"
            "Write a genuinely different hook - different angle, different opening word, "
            "different structure (e.g. switch between a question, a bold statement, a number/stat, "
            "or a curiosity gap). Do not just reorder or swap a word or two."
        )

    prompt = (
        "Based on this approved social media post, write ONE short, scroll-stopping "
        "hook line (under 15 words) that could be used as an opening line, headline, "
        "or attention-grabber to accompany this post."
        + note + avoid_repeat_note +
        "\n\nApproved post:\n" + approved_post_text + "\n\n"
        "Respond with ONLY this JSON structure:\n"
        '{"hook": "..."}'
    )
    result = _call_model_with_retry(prompt)
    return result.get("hook", "")
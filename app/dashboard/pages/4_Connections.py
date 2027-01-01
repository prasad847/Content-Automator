import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import streamlit as st

from db import connection_status, delete_connection
from services import facebook_service, linkedin_service, x_service, threads_service, youtube_service
from services.oauth_state import save_state
from config import OAUTH_SERVER_PORT, LINKEDIN_AUTHOR_MODE, PUBLIC_MEDIA_BASE_URL

css_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "style.css")
if os.path.exists(css_path):
    with open(css_path) as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

st.title("Connections")
st.caption(
    "Connecting an account lets the dashboard publish to it directly. Each Connect button "
    "opens the platform's login dialog, which redirects back to the local OAuth server."
)


def render_platform(platform, label, icon, service, build_login_url, setup_hint,
                    auto_refreshes=False):
    """One card per platform. They differ only in how the login URL is built, so
    everything else - status, disconnect, the not-configured warning - is shared."""
    st.subheader(f"{icon} {label}")

    status = connection_status(platform)
    if auto_refreshes:
        # The access token is short-lived but renewed on demand, so its expiry says
        # nothing about whether the connection still works.
        status = dict(status, expired=False, expires_at=None)

    if not service.is_configured():
        st.warning(f"{label} credentials are not set yet.")
        st.caption(setup_hint)
        st.divider()
        return

    if status["connected"] and status["expired"]:
        st.error(
            f"Connection expired on {status['expires_at']:%b %d, %Y}. "
            "Reconnect to resume publishing."
        )
    elif status["connected"]:
        name = status["account_name"] or status["page_id"]
        st.success(f"Connected — {name}")
        if status["expires_at"]:
            st.caption(f"Token valid until {status['expires_at']:%b %d, %Y}.")
    else:
        st.warning("Not connected.")

    col1, col2 = st.columns([1, 1])
    with col1:
        st.link_button(
            f"Reconnect {label}" if status["connected"] else f"Connect {label}",
            build_login_url(),
            use_container_width=True,
        )
    with col2:
        if status["connected"]:
            if st.button(f"Disconnect {label}", key=f"disconnect_{platform}", use_container_width=True):
                delete_connection(platform)
                st.rerun()

    st.caption("After approving, come back here and refresh to see the updated status.")
    st.divider()


def linkedin_login_url():
    """Mint a state token, persist it for the callback to verify, then build the URL."""
    state = linkedin_service.generate_state()
    save_state("linkedin", state)
    return linkedin_service.get_login_url(state)


def x_login_url():
    """X additionally needs PKCE: the verifier is stored with the state, because the
    callback has to send it back on the token exchange and cannot re-derive it."""
    state = x_service.generate_state()
    code_verifier, code_challenge = x_service.generate_pkce_pair()
    save_state("x", state, extra={"code_verifier": code_verifier})
    return x_service.get_login_url(state, code_challenge)


def threads_login_url():
    state = threads_service.generate_state()
    save_state("threads", state)
    return threads_service.get_login_url(state)


def youtube_login_url():
    state = youtube_service.generate_state()
    save_state("youtube", state)
    return youtube_service.get_login_url(state)


st.info(
    f"The OAuth callback server must be running on port {OAUTH_SERVER_PORT} for these "
    "buttons to work. Start it in a second terminal with `python run_oauth_server.py` "
    "from the `app` folder."
)

render_platform(
    "facebook", "Facebook", "📘", facebook_service,
    facebook_service.get_login_url,
    "Add FACEBOOK_APP_ID and FACEBOOK_APP_SECRET to .env, then restart Streamlit.",
)

render_platform(
    "linkedin", "LinkedIn", "💼", linkedin_service,
    linkedin_login_url,
    "Add LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET to .env, then restart Streamlit. "
    "Create the app at developer.linkedin.com and add the redirect URL "
    f"http://localhost:{OAUTH_SERVER_PORT}/linkedin/callback to its Auth tab.",
)

render_platform(
    "x", "X (Twitter)", "✖️", x_service,
    x_login_url,
    "Add X_CLIENT_ID (and X_CLIENT_SECRET, if the app is a confidential client) to .env, "
    "then restart Streamlit. Create the app at developer.x.com, turn on OAuth 2.0 with "
    "PKCE, and add the callback URL "
    f"http://localhost:{OAUTH_SERVER_PORT}/x/callback",
)

render_platform(
    "threads", "Threads", "🧵", threads_service,
    threads_login_url,
    "Add THREADS_APP_ID and THREADS_APP_SECRET to .env, then restart Streamlit. Create "
    "the app at developers.facebook.com with the Threads API use case, and add the "
    f"redirect URI http://localhost:{OAUTH_SERVER_PORT}/threads/callback",
)

render_platform(
    "youtube", "YouTube", "▶️", youtube_service,
    youtube_login_url,
    "Add YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET to .env, then restart Streamlit. In "
    "Google Cloud, enable the YouTube Data API v3, create a Web application OAuth client, "
    f"and add the redirect URI http://localhost:{OAUTH_SERVER_PORT}/youtube/callback",
    auto_refreshes=True,
)

if not PUBLIC_MEDIA_BASE_URL:
    st.caption(
        "Threads publishes text only right now. Its API fetches images by URL rather than "
        "accepting an upload, so an image can only be attached once PUBLIC_MEDIA_BASE_URL "
        "in .env points at a public address serving app/generated_images. Facebook, "
        "LinkedIn and X all take the image bytes directly and are unaffected."
    )

if LINKEDIN_AUTHOR_MODE == "organization":
    st.caption(
        "LINKEDIN_AUTHOR_MODE is set to `organization`, so posts publish to the Company "
        "Page in LINKEDIN_ORGANIZATION_ID. This needs the Community Management API "
        "product approved on the LinkedIn app."
    )
else:
    st.caption(
        "LINKEDIN_AUTHOR_MODE is set to `member`, so posts publish to the personal feed "
        "of whoever connects. Switch it to `organization` to post as a Company Page."
    )

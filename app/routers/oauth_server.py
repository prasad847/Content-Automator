"""Single OAuth callback server for every connected platform.

Both Facebook and LinkedIn need a public URL to redirect back to after login, and both
redirect URIs point at the same host and port, so one process serves both.

Run it from the `app` directory, alongside Streamlit:

    python run_oauth_server.py

or equivalently:

    uvicorn routers.oauth_server:app --port 8000 --reload
"""

import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from routers.facebook import router as facebook_router
from routers.linkedin import router as linkedin_router
from routers.x import router as x_router
from routers.threads import router as threads_router
from routers.youtube import router as youtube_router

app = FastAPI(title="Content Automator OAuth Callbacks")
app.include_router(facebook_router)
app.include_router(linkedin_router)
app.include_router(x_router)
app.include_router(threads_router)
app.include_router(youtube_router)

# Threads (and Instagram) fetch images by URL rather than accepting an upload, so a
# generated image has to be reachable from the internet before it can be attached.
# Serving the folder here means the tunnel already needed for the OAuth callback also
# exposes the images - no second tunnel, and no separate host to run.
# Set PUBLIC_MEDIA_BASE_URL to <tunnel>/media to switch image posting on.
GENERATED_IMAGES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "generated_images"
)
os.makedirs(GENERATED_IMAGES_DIR, exist_ok=True)
app.mount("/media", StaticFiles(directory=GENERATED_IMAGES_DIR), name="media")


@app.get("/", response_class=HTMLResponse)
def index():
    """Landing page, so hitting the port in a browser confirms the server is up."""
    return (
        "<h3>Content Automator OAuth callback server</h3>"
        "<p>Running. Waiting for a login redirect.</p>"
        "<ul><li><code>/facebook/callback</code></li>"
        "<li><code>/linkedin/callback</code></li>"
        "<li><code>/x/callback</code></li>"
        "<li><code>/threads/callback</code></li>"
        "<li><code>/youtube/callback</code></li></ul>"
    )


@app.get("/health")
def health():
    return {"status": "ok"}

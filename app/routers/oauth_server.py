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

from routers.facebook import router as facebook_router
from routers.linkedin import router as linkedin_router

app = FastAPI(title="Content Automator OAuth Callbacks")
app.include_router(facebook_router)
app.include_router(linkedin_router)


@app.get("/", response_class=HTMLResponse)
def index():
    """Landing page, so hitting the port in a browser confirms the server is up."""
    return (
        "<h3>Content Automator OAuth callback server</h3>"
        "<p>Running. Waiting for a login redirect.</p>"
        "<ul><li><code>/facebook/callback</code></li>"
        "<li><code>/linkedin/callback</code></li></ul>"
    )


@app.get("/health")
def health():
    return {"status": "ok"}

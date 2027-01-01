"""Launcher for the OAuth callback server.

Run this in a second terminal while Streamlit is running:

    python run_oauth_server.py

The port must match the one in FACEBOOK/LINKEDIN redirect URIs and in the app settings
on developers.facebook.com / developer.linkedin.com - if they differ, the login will
complete at the provider and then fail to come back here.
"""

import uvicorn

from config import OAUTH_SERVER_PORT

if __name__ == "__main__":
    print(f"OAuth callback server on http://localhost:{OAUTH_SERVER_PORT}")
    print(f"  Facebook: http://localhost:{OAUTH_SERVER_PORT}/facebook/callback")
    print(f"  LinkedIn: http://localhost:{OAUTH_SERVER_PORT}/linkedin/callback")
    print(f"  YouTube:  http://localhost:{OAUTH_SERVER_PORT}/youtube/callback")
    uvicorn.run("routers.oauth_server:app", host="0.0.0.0", port=OAUTH_SERVER_PORT, reload=False)

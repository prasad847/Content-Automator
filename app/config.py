from dotenv import load_dotenv
import os

load_dotenv()

# --- Facebook ---
FACEBOOK_APP_ID = os.getenv("FACEBOOK_APP_ID")
FACEBOOK_APP_SECRET = os.getenv("FACEBOOK_APP_SECRET")
# FACEBOOK_REDIRECT_URI is the new name; REDIRECT_URI is the original one and is kept
# as a fallback so existing .env files keep working without an edit.
FACEBOOK_REDIRECT_URI = os.getenv("FACEBOOK_REDIRECT_URI") or os.getenv("REDIRECT_URI")
REDIRECT_URI = FACEBOOK_REDIRECT_URI  # backwards-compatible alias
GRAPH_VERSION = os.getenv("GRAPH_VERSION", "v23.0")

# --- LinkedIn ---
LINKEDIN_CLIENT_ID = os.getenv("LINKEDIN_CLIENT_ID")
LINKEDIN_CLIENT_SECRET = os.getenv("LINKEDIN_CLIENT_SECRET")
LINKEDIN_REDIRECT_URI = os.getenv("LINKEDIN_REDIRECT_URI", "http://localhost:8000/linkedin/callback")
# LinkedIn's REST APIs are date-versioned (YYYYMM): every /rest/* call must send this
# as the LinkedIn-Version header. LinkedIn keeps roughly a 12-month rolling window of
# active versions, so this needs bumping about once a year - an expired value fails
# every call with 426 NONEXISTENT_VERSION. Only versions already released are valid,
# so don't set it to a future month.
LINKEDIN_API_VERSION = os.getenv("LINKEDIN_API_VERSION", "202608")
# "member" posts as the logged-in person (self-serve: Share on LinkedIn product).
# "organization" posts as a Company Page and needs the Community Management API,
# plus LINKEDIN_ORGANIZATION_ID set to the numeric Page ID.
LINKEDIN_AUTHOR_MODE = os.getenv("LINKEDIN_AUTHOR_MODE", "member")
LINKEDIN_ORGANIZATION_ID = os.getenv("LINKEDIN_ORGANIZATION_ID")

# --- X (Twitter) ---
# X uses OAuth 2.0 with PKCE. A "confidential" app also sends the client secret on the
# token exchange; a "public" app sends only the client id. Leave the secret blank if the
# app was created as public.
X_CLIENT_ID = os.getenv("X_CLIENT_ID")
X_CLIENT_SECRET = os.getenv("X_CLIENT_SECRET")
X_REDIRECT_URI = os.getenv("X_REDIRECT_URI", "http://localhost:8000/x/callback")

# --- Threads (Meta) ---
THREADS_APP_ID = os.getenv("THREADS_APP_ID")
THREADS_APP_SECRET = os.getenv("THREADS_APP_SECRET")
THREADS_REDIRECT_URI = os.getenv("THREADS_REDIRECT_URI", "http://localhost:8000/threads/callback")

# --- YouTube (Google OAuth, "Web application" client) ---
# Separate from the Drive service account, which cannot upload to a person's channel.
YOUTUBE_CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REDIRECT_URI = os.getenv("YOUTUBE_REDIRECT_URI", "http://localhost:8000/youtube/callback")

# Threads and Instagram cannot be sent image bytes - their publishing APIs take a
# publicly reachable image URL instead. Set this to the public base URL of somewhere
# that serves app/generated_images, and image posts start working; leave it blank and
# those platforms publish text only.
PUBLIC_MEDIA_BASE_URL = os.getenv("PUBLIC_MEDIA_BASE_URL", "").rstrip("/")

# --- OAuth callback server ---
OAUTH_SERVER_PORT = int(os.getenv("OAUTH_SERVER_PORT", "8000"))

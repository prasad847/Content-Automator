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

# --- OAuth callback server ---
OAUTH_SERVER_PORT = int(os.getenv("OAUTH_SERVER_PORT", "8000"))

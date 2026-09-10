"""Shared store for OAuth `state` values (CSRF protection).

The Connect button is rendered by Streamlit but the OAuth callback is handled by the
FastAPI server - two separate processes - so the state token minted when the login URL
is built cannot simply be held in memory. It's written to a small JSON file next to the
app instead, and the callback consumes it from there.

Entries are single-use and time-limited: consume_state() deletes the entry it matches,
so a replayed callback URL fails the second time.
"""

import json
import os
import time

STATE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".oauth_state.json")
STATE_TTL_SECONDS = 600  # a login the user never finished expires after 10 minutes


def _load():
    if not os.path.exists(STATE_FILE):
        return {}
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (ValueError, OSError):
        # A truncated or hand-edited file shouldn't block logins - start over.
        return {}


def _save(data):
    with open(STATE_FILE, "w") as f:
        json.dump(data, f)


def _prune(data):
    cutoff = time.time() - STATE_TTL_SECONDS
    return {k: v for k, v in data.items() if v.get("created_at", 0) > cutoff}


def save_state(platform, state, extra=None):
    """Record a state token. `extra` carries anything the callback will need that was
    only known when the login URL was built - X's PKCE code verifier, for instance,
    which the token exchange has to send back and cannot re-derive."""
    data = _prune(_load())
    data[state] = {"platform": platform, "created_at": time.time(), "extra": extra or {}}
    _save(data)


def consume_state(platform, state):
    """Return the stored entry if this state was issued for this platform and hasn't
    been used yet, otherwise None. Truthy/falsy either way, so callers that only need
    a yes/no can test it directly."""
    if not state:
        return None

    data = _prune(_load())
    entry = data.pop(state, None)
    _save(data)

    if not entry or entry.get("platform") != platform:
        return None
    return entry

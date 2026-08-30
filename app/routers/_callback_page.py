"""Shared HTML for the browser tab the user lands on after an OAuth redirect.

The callback server has no styling of its own, so these two helpers keep the success
and failure pages looking deliberate rather than like a raw framework response.
"""

import html as html_lib

_SHELL = """
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>{title}</title>
  <style>
    body {{ margin: 0; min-height: 100vh; display: flex; align-items: center;
           justify-content: center; background: #f4f6f8;
           font-family: -apple-system, "Segoe UI", Roboto, sans-serif; }}
    .card {{ background: #fff; padding: 40px 48px; border-radius: 14px; max-width: 520px;
            box-shadow: 0 6px 24px rgba(0,0,0,.08); text-align: center; }}
    .badge {{ font-size: 44px; line-height: 1; margin-bottom: 12px; }}
    h1 {{ font-size: 21px; margin: 0 0 10px; color: #111827; }}
    p {{ font-size: 15px; color: #4b5563; margin: 0 0 8px; line-height: 1.55; }}
    code {{ display: block; margin-top: 16px; padding: 12px; background: #f3f4f6;
           border-radius: 8px; font-size: 12px; color: #b91c1c; text-align: left;
           white-space: pre-wrap; word-break: break-word; }}
    .accent {{ height: 4px; border-radius: 4px; width: 56px; margin: 20px auto 0;
              background: {accent}; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">{badge}</div>
    <h1>{heading}</h1>
    {body}
    <div class="accent"></div>
  </div>
</body>
</html>
"""


def success_page(platform_label, account_name, accent="#16a34a"):
    body = (
        f"<p>Connected as <strong>{html_lib.escape(str(account_name))}</strong>.</p>"
        "<p>You can close this tab and go back to the dashboard. "
        "Refresh the Connections page to see the updated status.</p>"
    )
    return _SHELL.format(
        title=f"{platform_label} connected",
        badge="&#10003;",
        heading=f"{platform_label} connected",
        body=body,
        accent=accent,
    )


def error_page(platform_label, message, detail=None):
    body = f"<p>{html_lib.escape(str(message))}</p>"
    if detail:
        body += f"<code>{html_lib.escape(str(detail))}</code>"
    return _SHELL.format(
        title=f"{platform_label} connection failed",
        badge="&#9888;",
        heading=f"{platform_label} connection failed",
        body=body,
        accent="#dc2626",
    )

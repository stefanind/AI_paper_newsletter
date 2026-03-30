#!/usr/bin/env python3

import re
from html import escape
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from config import CONFIG
from db import add_subscriber, init_db


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _render_page(message: str = "", error: str = "") -> bytes:
    message_html = ""
    if message:
        message_html = (
            f'<div style="margin-bottom:16px;padding:14px 16px;border-radius:16px;'
            f'background:#dcfce7;color:#166534;font-weight:700;">{escape(message)}</div>'
        )

    error_html = ""
    if error:
        error_html = (
            f'<div style="margin-bottom:16px;padding:14px 16px;border-radius:16px;'
            f'background:#fee2e2;color:#991b1b;font-weight:700;">{escape(error)}</div>'
        )

    subscribe_hint = ""
    if CONFIG["public_base_url"]:
        public_url = escape(CONFIG["public_base_url"])
        subscribe_hint = (
            f'<p style="margin:16px 0 0;font-size:12px;color:#64748b;">'
            f'Public signup URL: <a href="{public_url}" style="color:#0f172a;">{public_url}</a></p>'
        )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{escape(CONFIG["newsletter_name"])} signup</title>
  <style>
    @media (max-width: 840px) {{
      .signup-grid {{
        grid-template-columns: 1fr !important;
      }}
      .hero-title {{
        font-size: 32px !important;
      }}
    }}
  </style>
</head>
<body style="margin:0;min-height:100vh;background:
  radial-gradient(circle at top left,#fde68a 0%,#f8fafc 34%,#dbeafe 100%);
  font-family:'Avenir Next','Segoe UI',sans-serif;color:#0f172a;">
  <div style="max-width:980px;margin:0 auto;padding:36px 18px 56px;">
    <div class="signup-grid" style="display:grid;grid-template-columns:1.15fr 0.85fr;gap:18px;">
      <section style="background:#0f172a;color:#ffffff;border-radius:28px;padding:34px;box-shadow:0 22px 50px rgba(15,23,42,0.18);">
        <div style="font-size:11px;font-weight:900;letter-spacing:0.18em;text-transform:uppercase;color:#93c5fd;">
          Mondays and Thursdays
        </div>
        <h1 class="hero-title" style="margin:14px 0 12px;font-size:40px;line-height:1.02;">
          {escape(CONFIG["newsletter_name"])}
        </h1>
        <p style="margin:0;font-size:18px;line-height:1.6;color:#cbd5e1;max-width:560px;">
          A high-signal AI paper briefing that filters the flood down to the handful of papers that genuinely matter.
        </p>
        <div style="margin-top:22px;display:flex;gap:12px;flex-wrap:wrap;">
          <span style="background:#1e293b;color:#f8fafc;padding:10px 14px;border-radius:999px;font-size:13px;font-weight:800;">Research that actually matters</span>
          <span style="background:#1e293b;color:#f8fafc;padding:10px 14px;border-radius:999px;font-size:13px;font-weight:800;">Links and summaries included</span>
          <span style="background:#1e293b;color:#f8fafc;padding:10px 14px;border-radius:999px;font-size:13px;font-weight:800;">Deep dives for breakout papers</span>
        </div>
      </section>

      <section style="background:#ffffff;border-radius:28px;padding:30px;border:1px solid #dbe4f0;
                       box-shadow:0 18px 40px rgba(37,99,235,0.08);">
        <div style="font-size:12px;font-weight:900;letter-spacing:0.12em;text-transform:uppercase;color:#64748b;">
          Join the list
        </div>
        <h2 style="margin:10px 0 8px;font-size:28px;line-height:1.1;">
          Get the next edition
        </h2>
        <p style="margin:0 0 18px;font-size:14px;line-height:1.6;color:#475569;">
          Enter your email and you will get new editions every Monday and Thursday.
        </p>
        {message_html}
        {error_html}
        <form method="post" action="/subscribe">
          <label style="display:block;font-size:12px;font-weight:800;color:#475569;margin-bottom:6px;">Name</label>
          <input type="text" name="name" placeholder="Optional"
                 style="width:100%;box-sizing:border-box;padding:14px 16px;border-radius:16px;
                        border:1px solid #cbd5e1;font-size:14px;margin-bottom:14px;">
          <label style="display:block;font-size:12px;font-weight:800;color:#475569;margin-bottom:6px;">Email</label>
          <input type="email" name="email" placeholder="you@example.com" required
                 style="width:100%;box-sizing:border-box;padding:14px 16px;border-radius:16px;
                        border:1px solid #cbd5e1;font-size:14px;margin-bottom:16px;">
          <button type="submit"
                  style="width:100%;padding:14px 16px;border:none;border-radius:16px;
                         background:linear-gradient(135deg,#0f172a 0%,#2563eb 100%);
                         color:#ffffff;font-size:15px;font-weight:900;cursor:pointer;">
            Subscribe
          </button>
        </form>
        {subscribe_hint}
      </section>
    </div>
  </div>
</body>
</html>"""
    return html.encode("utf-8")


def app(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/")

    if path == "/healthz":
        start_response("200 OK", [("Content-Type", "text/plain; charset=utf-8")])
        return [b"ok"]

    if method == "GET" and path == "/":
        start_response("200 OK", [("Content-Type", "text/html; charset=utf-8")])
        return [_render_page()]

    if method == "POST" and path == "/subscribe":
        content_length = int(environ.get("CONTENT_LENGTH") or 0)
        body = environ["wsgi.input"].read(content_length).decode("utf-8")
        form = parse_qs(body)

        email = form.get("email", [""])[0].strip().lower()
        name = form.get("name", [""])[0].strip()

        if not email or not EMAIL_RE.match(email):
            start_response("400 Bad Request", [("Content-Type", "text/html; charset=utf-8")])
            return [_render_page(error="Please enter a valid email address.")]

        add_subscriber(email, name)
        start_response("200 OK", [("Content-Type", "text/html; charset=utf-8")])
        return [_render_page(message=f"{email} is subscribed. The next edition will arrive automatically.")]

    start_response("404 Not Found", [("Content-Type", "text/plain; charset=utf-8")])
    return [b"Not Found"]


def run_server(host: str | None = None, port: int | None = None) -> None:
    host = host or CONFIG["subscribe_host"]
    port = port or CONFIG["subscribe_port"]

    init_db()
    print(f"Serving subscribe page at http://{host}:{port}")
    with make_server(host, port, app) as server:
        server.serve_forever()


if __name__ == "__main__":
    run_server()

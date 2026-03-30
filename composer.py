import json
from datetime import datetime


ACTIONABILITY_BADGE = {
    "high": ("#d1fae5", "#065f46", "Use now"),
    "medium": ("#fef3c7", "#92400e", "Track closely"),
    "low": ("#dbeafe", "#1d4ed8", "Longer horizon"),
}

CATEGORY_BADGE = {
    "new method": ("#ede9fe", "#5b21b6"),
    "benchmark/eval": ("#fce7f3", "#9d174d"),
    "theory": ("#e0f2fe", "#0c4a6e"),
    "survey/position": ("#f0fdf4", "#14532d"),
    "application": ("#fff7ed", "#7c2d12"),
}


def _badge(text: str, background: str, foreground: str) -> str:
    return (
        f'<span style="background:{background};color:{foreground};padding:4px 10px;'
        "border-radius:999px;font-size:11px;font-weight:700;letter-spacing:0.02em;"
        f'white-space:nowrap;">{text}</span>'
    )


def _deep_section(deep: dict) -> str:
    if not deep:
        return ""

    rows = [
        ("Problem", deep.get("problem", "")),
        ("Approach", deep.get("approach", "")),
        ("Evidence", deep.get("evidence", "")),
        ("Why it matters", deep.get("importance", "")),
        ("Limitations", deep.get("limitations", "")),
    ]

    html = (
        '<table style="width:100%;border-collapse:collapse;font-size:13px;line-height:1.55;'
        'margin-top:12px;">'
    )
    for label, value in rows:
        if not value:
            continue
        html += (
            f'<tr><td style="padding:6px 12px 6px 0;color:#94a3b8;font-weight:700;'
            f'vertical-align:top;width:110px;">{label}</td>'
            f'<td style="padding:6px 0;color:#e2e8f0;">{value}</td></tr>'
        )
    html += "</table>"
    return html


def build_html(
    papers: list[dict],
    short_summaries: dict[str, dict],
    deep_summaries: dict[str, dict],
    themes: list[dict],
    brief: dict,
    watchlist: list[dict],
    breakthrough_paper_id: str,
    issue_label: str,
    newsletter_name: str,
    subscribe_url: str = "",
) -> str:
    date_label = datetime.utcnow().strftime("%B %d, %Y")

    cta_html = ""
    if subscribe_url:
        cta_html = (
            f'<a href="{subscribe_url}" target="_blank" '
            'style="display:inline-block;margin-top:18px;padding:12px 20px;'
            'background:#f8fafc;color:#020617;text-decoration:none;border-radius:999px;'
            'font-size:13px;font-weight:700;">Share or subscribe</a>'
        )

    theme_cards = ""
    theme_icons = ["Signal", "Shift", "Watch"]
    for index, theme in enumerate(themes[:3]):
        theme_cards += f"""
        <div style="flex:1;min-width:180px;background:#111827;border:1px solid #1f2937;
                    border-radius:18px;padding:18px;">
          <div style="font-size:11px;letter-spacing:0.08em;text-transform:uppercase;
                      color:#7dd3fc;font-weight:700;margin-bottom:8px;">
            {theme_icons[index]}
          </div>
          <div style="font-size:15px;font-weight:800;color:#f8fafc;margin-bottom:6px;">
            {theme['theme']}
          </div>
          <div style="font-size:13px;line-height:1.6;color:#cbd5e1;">
            {theme['description']}
          </div>
        </div>
        """

    paper_cards = ""
    breakthrough_card = ""
    visible_rank = 0
    for index, paper in enumerate(papers, start=1):
        paper_id = paper["paper_id"]
        summary = short_summaries.get(paper_id, {})
        deep = deep_summaries.get(paper_id, {})
        deep_html = _deep_section(deep)

        action_bg, action_fg, action_label = ACTIONABILITY_BADGE.get(
            paper.get("actionability", "medium"),
            ACTIONABILITY_BADGE["medium"],
        )
        action_badge = _badge(action_label, action_bg, action_fg)

        category = deep.get("category", "")
        category_badge = ""
        if category in CATEGORY_BADGE:
            bg_color, fg_color = CATEGORY_BADGE[category]
            category_badge = _badge(category, bg_color, fg_color)

        groundbreaking_badge = ""
        if paper.get("groundbreaking"):
            groundbreaking_badge = _badge("Groundbreaking", "#fee2e2", "#b91c1c")

        authors = paper.get("authors", [])
        if isinstance(authors, str):
            try:
                authors = json.loads(authors)
            except json.JSONDecodeError:
                authors = []
        author_line = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")

        visible_rank += 1
        rank_label = "Top pick" if index == 1 else f"#{index}"
        standout_note = paper.get("why_matched", "")
        groundbreaking_reason = paper.get("groundbreaking_reason", "")

        deep_toggle = ""
        if deep_html:
            deep_toggle = (
                '<details style="margin-top:14px;">'
                '<summary style="cursor:pointer;font-size:13px;color:#fca5a5;'
                'font-weight:800;list-style:none;">Why this could matter more than most papers</summary>'
                f"{deep_html}</details>"
            )

        builders_line = summary.get("builders_should_care_if", "")
        who_line = summary.get("who_should_care", "")
        caveat = summary.get("caveat", "")
        what_it_is = summary.get("what_it_is", "")
        why_it_matters = summary.get("why_it_matters", "")

        card_html = f"""
        <div style="background:#111827;border:1px solid #1f2937;border-radius:20px;
                    padding:24px;margin-bottom:18px;box-shadow:0 12px 30px rgba(2,6,23,0.35);">
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:12px;">
            <span style="font-size:11px;font-weight:800;letter-spacing:0.08em;
                         text-transform:uppercase;color:#94a3b8;">{rank_label}</span>
            {action_badge}
            {category_badge}
            {groundbreaking_badge}
          </div>
          <h2 style="margin:0 0 8px;font-size:20px;line-height:1.35;color:#f8fafc;">
            <a href="{paper['url']}" target="_blank"
               style="color:#f8fafc;text-decoration:none;">{paper['title']}</a>
          </h2>
          <p style="margin:0 0 12px;font-size:12px;color:#94a3b8;">{author_line}</p>
          {"<p style='margin:0 0 10px;font-size:13px;line-height:1.55;color:#7dd3fc;font-style:italic;'>" + standout_note + "</p>" if standout_note else ""}
          {"<p style='margin:0 0 10px;font-size:13px;line-height:1.55;color:#fca5a5;font-weight:700;'>" + groundbreaking_reason + "</p>" if groundbreaking_reason else ""}
          <p style="margin:0;font-size:14px;line-height:1.7;color:#e2e8f0;">
            {what_it_is}
          </p>
          {"<p style='margin:10px 0 0;font-size:14px;line-height:1.65;color:#cbd5e1;'><strong style='color:#f8fafc;'>Why it matters:</strong> " + why_it_matters + "</p>" if why_it_matters else ""}
          {"<p style='margin:10px 0 0;font-size:13px;line-height:1.6;color:#7dd3fc;'><strong style='color:#f8fafc;'>Builders:</strong> " + builders_line + "</p>" if builders_line else ""}
          {"<p style='margin:10px 0 0;font-size:13px;line-height:1.6;color:#cbd5e1;'><strong style='color:#f8fafc;'>Who should care:</strong> " + who_line + "</p>" if who_line else ""}
          {"<p style='margin:10px 0 0;font-size:13px;line-height:1.6;color:#fca5a5;'><strong style='color:#f8fafc;'>Caveat:</strong> " + caveat + "</p>" if caveat else ""}
          {deep_toggle}
          <div style="margin-top:16px;">
            <a href="{paper['url']}" target="_blank"
               style="font-size:13px;color:#7dd3fc;font-weight:700;text-decoration:none;">Paper page</a>
            <span style="color:#475569;padding:0 8px;">|</span>
            <a href="{paper.get('pdf_url', paper['url'])}" target="_blank"
               style="font-size:13px;color:#cbd5e1;font-weight:700;text-decoration:none;">PDF</a>
          </div>
        </div>
        """
        if paper_id == breakthrough_paper_id:
            breakthrough_card = card_html.replace(rank_label, "Breakthrough Pick", 1)
        else:
            paper_cards += card_html

    if not breakthrough_card and papers:
        breakthrough_card = paper_cards

    brief_html = ""
    if brief:
        takeaways = "".join(
            f'<li style="margin-bottom:10px;">{item}</li>'
            for item in brief.get("key_takeaways", [])[:3]
        )
        brief_html = f"""
        <div style="background:#0f172a;border:1px solid #1e293b;border-radius:20px;padding:24px;
                    margin-bottom:22px;">
          <div style="font-size:11px;font-weight:900;letter-spacing:0.1em;text-transform:uppercase;color:#7dd3fc;margin-bottom:10px;">
            Editor's Brief
          </div>
          <h2 style="margin:0 0 10px;font-size:24px;line-height:1.25;color:#f8fafc;">{brief.get('headline', '')}</h2>
          <p style="margin:0 0 16px;font-size:15px;line-height:1.7;color:#e2e8f0;">{brief.get('opening', '')}</p>
          <ul style="margin:0 0 16px 18px;padding:0;font-size:14px;line-height:1.65;color:#cbd5e1;">
            {takeaways}
          </ul>
          <p style="margin:0;font-size:13px;line-height:1.65;color:#fca5a5;">
            <strong style="color:#f8fafc;">Skeptic's note:</strong> {brief.get('skeptic_note', '')}
          </p>
        </div>
        """

    watchlist_html = ""
    if watchlist:
        watchlist_cards = ""
        for item in watchlist[:3]:
            watchlist_cards += f"""
            <div style="background:#111827;border:1px solid #1f2937;border-radius:18px;padding:18px;flex:1;min-width:180px;">
              <div style="font-size:11px;font-weight:900;letter-spacing:0.08em;text-transform:uppercase;color:#f59e0b;margin-bottom:8px;">Worth Watching</div>
              <div style="font-size:15px;font-weight:800;color:#f8fafc;margin-bottom:8px;">{item.get('title', '')}</div>
              <div style="font-size:13px;line-height:1.6;color:#cbd5e1;">{item.get('reason', '')}</div>
            </div>
            """
        watchlist_html = f"""
        <div style="margin-top:8px;margin-bottom:22px;">
          <h2 style="margin:0 0 16px;font-size:13px;font-weight:900;letter-spacing:0.1em;
                     text-transform:uppercase;color:#94a3b8;">
            Worth watching
          </h2>
          <div style="display:flex;gap:12px;flex-wrap:wrap;">
            {watchlist_cards}
          </div>
        </div>
        """

    footer_cta = ""
    if subscribe_url:
        footer_cta = (
            f'<p style="margin:12px 0 0;">Subscribe or share: '
            f'<a href="{subscribe_url}" target="_blank" style="color:#7dd3fc;">{subscribe_url}</a></p>'
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{newsletter_name} | {issue_label}</title>
</head>
<body style="margin:0;padding:0;background:#020617;font-family:'Avenir Next','Segoe UI',sans-serif;">
  <div style="max-width:760px;margin:28px auto;padding:0 16px;">

    <div style="background:radial-gradient(circle at top left,#1d4ed8 0%,#0f172a 42%,#020617 100%);
                border-radius:28px;padding:36px 30px;margin-bottom:22px;color:#ffffff;">
      <div style="font-size:11px;font-weight:800;letter-spacing:0.18em;text-transform:uppercase;
                  color:rgba(255,255,255,0.72);margin-bottom:10px;">
        Mondays and Thursdays
      </div>
      <h1 style="margin:0 0 8px;font-size:30px;line-height:1.1;font-weight:900;">
        {newsletter_name}
      </h1>
      <div style="font-size:15px;line-height:1.6;color:rgba(255,255,255,0.82);max-width:560px;">
        Only the AI papers worth your attention, with deeper analysis reserved for the few that look truly field-shifting.
      </div>
      <div style="margin-top:14px;font-size:13px;color:rgba(255,255,255,0.72);">
        {issue_label} | Compiled {date_label}
      </div>
      {cta_html}
    </div>

    {brief_html}

    <h2 style="margin:0 0 16px;font-size:13px;font-weight:900;letter-spacing:0.1em;
               text-transform:uppercase;color:#94a3b8;">
      Breakthrough of the issue
    </h2>
    {breakthrough_card}

    <div style="background:#0f172a;border:1px solid #1e293b;border-radius:20px;padding:24px;
                margin-bottom:22px;">
      <h2 style="margin:0 0 16px;font-size:13px;font-weight:900;letter-spacing:0.1em;
                 text-transform:uppercase;color:#94a3b8;">
        What stood out this edition
      </h2>
      <div style="display:flex;gap:12px;flex-wrap:wrap;">
        {theme_cards}
      </div>
    </div>

    <h2 style="margin:0 0 16px;font-size:13px;font-weight:900;letter-spacing:0.1em;
               text-transform:uppercase;color:#94a3b8;">
      Top papers
    </h2>
    {paper_cards}

    {watchlist_html}

    <div style="text-align:center;padding:14px 0 36px;font-size:12px;line-height:1.7;color:#94a3b8;">
      <p style="margin:0;">Published every Monday and Thursday. Papers sourced from ArXiv and filtered by an AI research-ranking agent.</p>
      <p style="margin:8px 0 0;">To unsubscribe, reply to this email.</p>
      {footer_cta}
    </div>
  </div>
</body>
</html>"""

#!/usr/bin/env python3

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from composer import build_html
from config import CONFIG
from db import (
    add_subscriber,
    get_subscribers,
    get_unfeatured_papers,
    init_db,
    insert_papers,
    log_run,
    mark_featured,
    remove_subscriber,
    update_summaries,
)
from fetcher import fetch_arxiv_papers, score_papers, shortlist_for_model
from mailer import send_newsletter
from ranker import (
    build_watchlist,
    issue_brief,
    linkedin_post,
    meta_summary,
    rank_papers,
    summarise_deep,
    summarise_short,
    summary_as_text,
)


WEEKDAY_SUFFIX = {
    0: "mon",
    1: "tue",
    2: "wed",
    3: "thu",
    4: "fri",
    5: "sat",
    6: "sun",
}


def resolve_issue_context(now: datetime | None = None) -> dict:
    timezone = ZoneInfo(CONFIG["issue_timezone"])
    local_now = now.astimezone(timezone) if now else datetime.now(timezone)
    issue_weekdays = sorted(CONFIG["issue_weekdays"])

    issue_date = local_now.date()
    while issue_date.weekday() not in issue_weekdays:
        issue_date -= timedelta(days=1)

    previous_issue_date = issue_date - timedelta(days=1)
    while previous_issue_date.weekday() not in issue_weekdays:
        previous_issue_date -= timedelta(days=1)

    lookback_days = max(
        CONFIG["lookback_days"],
        (issue_date - previous_issue_date).days + CONFIG["fetch_overlap_days"],
    )
    weekday_name = issue_date.strftime("%A")
    issue_key = f"{issue_date.isoformat()}-{WEEKDAY_SUFFIX[issue_date.weekday()]}"
    issue_label = f"{weekday_name}, {issue_date.strftime('%B %d, %Y')}"

    return {
        "timezone": CONFIG["issue_timezone"],
        "issue_date": issue_date,
        "issue_key": issue_key,
        "issue_label": issue_label,
        "lookback_days": lookback_days,
    }


def run(dry_run: bool = False) -> None:
    issue = resolve_issue_context()
    generated_label = datetime.now(ZoneInfo(issue["timezone"])).strftime("%A, %B %d, %Y")

    print("\n" + "=" * 68)
    print(f"  {CONFIG['newsletter_name']} | {issue['issue_label']}")
    print("=" * 68 + "\n")

    init_db()

    raw_papers = fetch_arxiv_papers(lookback_days=issue["lookback_days"])
    scored_papers = score_papers(raw_papers)
    new_count = insert_papers(scored_papers)

    discovery_pool = get_unfeatured_papers(limit=max(CONFIG["model_candidate_pool"], CONFIG["papers_for_model"]))
    if not discovery_pool:
        print("No unfeatured papers available for this edition.")
        return

    candidates = shortlist_for_model(discovery_pool, CONFIG["papers_for_model"])
    print(
        f"\nPrepared {len(candidates)} model candidates from a "
        f"{len(discovery_pool)}-paper discovery pool..."
    )
    print(f"\nReviewing {len(candidates)} candidates with the ranking model...\n")
    featured = rank_papers(candidates, top_k=CONFIG["papers_to_feature"], issue_label=issue["issue_label"])

    if not featured:
        print("No papers cleared the newsletter bar for this edition.")
        return

    short_summaries = summarise_short(featured)
    breakthrough_paper = next((paper for paper in featured if paper.get("groundbreaking")), featured[0])
    deep_targets = [paper for paper in featured if paper.get("groundbreaking")][: CONFIG["max_deep_dives"]]
    if breakthrough_paper["paper_id"] not in {paper["paper_id"] for paper in deep_targets}:
        deep_targets = [breakthrough_paper] + deep_targets
    deep_targets = deep_targets[: CONFIG["max_deep_dives"]]
    deep_summaries = summarise_deep(deep_targets)

    for rank, paper in enumerate(featured, start=1):
        paper_id = paper["paper_id"]
        deep_json = json.dumps(deep_summaries.get(paper_id, {})) if paper_id in deep_summaries else None
        short_summary = short_summaries.get(paper_id, {})
        update_summaries(
            paper_id=paper_id,
            short=summary_as_text(short_summary),
            deep=deep_json,
            actionability=paper.get("actionability", "medium"),
            why_matched=paper.get("why_matched", ""),
            rank=rank,
            groundbreaking=paper.get("groundbreaking", False),
            groundbreaking_reason=paper.get("groundbreaking_reason", ""),
        )

    themes = meta_summary(featured, short_summaries, issue_label=issue["issue_label"])
    brief = issue_brief(featured, short_summaries, themes)
    featured_ids = {paper["paper_id"] for paper in featured}
    watch_candidates = [paper for paper in candidates if paper["paper_id"] not in featured_ids][:12]
    watchlist = build_watchlist(watch_candidates, top_k=3)

    html = build_html(
        papers=featured,
        short_summaries=short_summaries,
        deep_summaries=deep_summaries,
        themes=themes,
        brief=brief,
        watchlist=watchlist,
        breakthrough_paper_id=breakthrough_paper["paper_id"],
        issue_label=issue["issue_label"],
        newsletter_name=CONFIG["newsletter_name"],
        generated_label=generated_label,
        subscribe_url=CONFIG["public_base_url"],
    )

    li_post = linkedin_post(
        newsletter_name=CONFIG["newsletter_name"],
        issue_label=issue["issue_label"],
        themes=themes,
        top_papers=featured,
        short_summaries=short_summaries,
    )

    output_dir = Path(__file__).parent / "outputs"
    output_dir.mkdir(exist_ok=True)
    html_path = output_dir / f"newsletter_{issue['issue_key']}.html"
    linkedin_path = output_dir / f"linkedin_{issue['issue_key']}.txt"

    html_path.write_text(html, encoding="utf-8")
    linkedin_path.write_text(li_post, encoding="utf-8")
    print(f"\nSaved outputs:\n  {html_path}\n  {linkedin_path}")

    mark_featured([paper["paper_id"] for paper in featured], issue["issue_key"])

    subscribers = get_subscribers()
    if dry_run:
        print(f"\nDry run: skipping email send ({len(subscribers) + 1} recipient(s) would receive it)")
    else:
        send_newsletter(html, issue["issue_label"], subscribers)

    log_run(
        issue_key=issue["issue_key"],
        issue_label=issue["issue_label"],
        papers_fetched=len(raw_papers),
        papers_featured=len(featured),
        subscribers=len(subscribers),
        linkedin_post=li_post,
        html_path=str(html_path),
    )

    print(f"\nDone. Edition {issue['issue_key']} is ready.\n")


def serve_subscribe() -> None:
    from subscribe_app import run_server

    init_db()
    run_server()


def print_usage() -> None:
    print(
        "Usage:\n"
        "  python newsletter.py                 Run the full pipeline and send the email\n"
        "  python newsletter.py --dry-run       Run the full pipeline without sending\n"
        "  python newsletter.py --subscribe email@example.com \"Name\"\n"
        "  python newsletter.py --unsubscribe email@example.com\n"
        "  python newsletter.py --serve-subscribe\n"
    )


if __name__ == "__main__":
    args = sys.argv[1:]

    if not args:
        run(dry_run=False)
    elif args[0] == "--dry-run":
        run(dry_run=True)
    elif args[0] == "--subscribe":
        email = args[1] if len(args) > 1 else input("Email: ").strip()
        name = args[2] if len(args) > 2 else ""
        init_db()
        add_subscriber(email, name)
    elif args[0] == "--unsubscribe":
        if len(args) < 2:
            print_usage()
            raise SystemExit(1)
        init_db()
        remove_subscriber(args[1])
    elif args[0] == "--serve-subscribe":
        serve_subscribe()
    else:
        print_usage()
        raise SystemExit(1)

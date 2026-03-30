import json

from config import CONFIG


def _get_client():
    try:
        import anthropic
    except ImportError as exc:
        raise RuntimeError("The `anthropic` package is not installed. Run `pip install anthropic`.") from exc

    if not CONFIG["anthropic_api_key"]:
        raise RuntimeError("Set ANTHROPIC_API_KEY before running the ranking pipeline.")

    return anthropic.Anthropic(api_key=CONFIG["anthropic_api_key"])


def _extract_json(text: str):
    payload = text.strip()
    if payload.startswith("```"):
        lines = [line for line in payload.splitlines() if not line.startswith("```")]
        payload = "\n".join(lines).strip()

    for opener, closer in (("[", "]"), ("{", "}")):
        start = payload.find(opener)
        end = payload.rfind(closer)
        if start != -1 and end != -1 and end >= start:
            try:
                return json.loads(payload[start : end + 1])
            except json.JSONDecodeError:
                continue

    return json.loads(payload)


def _json_completion(system_prompt: str, user_prompt: str, max_tokens: int):
    client = _get_client()
    prompt = user_prompt
    token_budgets = [max_tokens, max(max_tokens + 400, int(max_tokens * 1.5))]
    last_error: Exception | None = None

    for attempt in range(2):
        try:
            response = client.messages.create(
                model=CONFIG["model"],
                max_tokens=token_budgets[min(attempt, len(token_budgets) - 1)],
                system=system_prompt,
                messages=[{"role": "user", "content": prompt}],
            )
            return _extract_json(response.content[0].text)
        except Exception as exc:
            last_error = exc
            error_text = str(exc)
            prompt = (
                user_prompt
                + "\n\nYour previous response was not valid JSON."
                + f"\nParser error: {error_text}"
                + "\nReturn only compact valid JSON with properly closed quotes/brackets. No markdown."
            )

    if last_error is None:
        raise RuntimeError("JSON completion failed with no captured exception.")
    raise last_error


def _text_completion(system_prompt: str, user_prompt: str, max_tokens: int) -> str:
    client = _get_client()
    response = client.messages.create(
        model=CONFIG["model"],
        max_tokens=max_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )
    return response.content[0].text.strip()


RANK_SYSTEM = """You are the editor of a high-signal AI research newsletter.
You only feature papers that are genuinely worth a technically sophisticated
reader's time. Returning fewer than requested is better than padding the list.

Evaluate each paper on:
1. Novelty: is there a meaningful new idea here?
2. Breadth: does it matter beyond one tiny niche?
3. Practical impact: could it change how people build, evaluate, or reason about AI systems?
4. Evidence: do the claims appear supported by meaningful experiments, analysis, or theory?
5. Timeliness: is it tackling an active frontier problem right now?

Penalize:
- minor benchmark wins
- thin ablations
- repackaged prior work
- narrow datasets or one-off engineering tricks
- papers that sound important but do not show enough evidence

Reserve `groundbreaking = true` for papers that appear likely to shift the field,
unlock a new capability, or materially change research and product roadmaps.

Reply only with valid JSON."""

RANK_PROMPT = """Below are candidate papers for the {issue_label} edition.
Return a JSON array with up to {top_k} papers that actually deserve inclusion.
It is acceptable to return fewer than {top_k}. Do not include mediocre papers.

Each object must contain exactly:
- "id": the paper id as given
- "rank": integer starting at 1
- "why_matched": one sentence explaining why it earned a spot
- "actionability": one of "high", "medium", "low"
- "groundbreaking": true or false
- "groundbreaking_reason": one sentence if true, otherwise an empty string

If papers are similarly strong, prefer a diverse set that covers different parts
of the AI stack rather than near-duplicates.

Papers:
{papers_json}
"""


def rank_papers(candidates: list[dict], top_k: int, issue_label: str) -> list[dict]:
    print(f"Asking Anthropic to rank up to {top_k} papers from {len(candidates)} candidates...")

    slim = []
    for paper in candidates:
        slim.append(
            {
                "id": paper["paper_id"],
                "title": paper["title"],
                "abstract": paper["abstract"],
                "authors": json.loads(paper["authors"]) if isinstance(paper["authors"], str) else paper["authors"],
                "categories": json.loads(paper["categories"]) if isinstance(paper["categories"], str) else paper["categories"],
                "keyword_score": paper.get("keyword_score", 0),
            }
        )

    ranked = _json_completion(
        RANK_SYSTEM,
        RANK_PROMPT.format(
            issue_label=issue_label,
            top_k=top_k,
            papers_json=json.dumps(slim, indent=2),
        ),
        max_tokens=2400,
    )

    id_to_paper = {paper["paper_id"]: paper for paper in candidates}
    results: list[dict] = []
    seen_ids: set[str] = set()

    for item in ranked:
        paper_id = item.get("id")
        if paper_id not in id_to_paper or paper_id in seen_ids:
            continue

        seen_ids.add(paper_id)
        paper = dict(id_to_paper[paper_id])
        paper["claude_rank"] = len(results) + 1
        paper["why_matched"] = item.get("why_matched", "").strip()
        paper["actionability"] = item.get("actionability", "medium")
        paper["groundbreaking"] = bool(item.get("groundbreaking", False))
        paper["groundbreaking_reason"] = item.get("groundbreaking_reason", "").strip()
        results.append(paper)

        if len(results) >= top_k:
            break

    print(f"  -> selected {len(results)} papers that cleared the bar")
    return results


SHORT_SYSTEM = """You write concise, high-signal AI research summaries for a premium
technical newsletter. Be specific, skeptical, and helpful. Avoid hype and avoid
repeating the title. Reply only with valid JSON."""

SHORT_PROMPT = """Write a structured summary for each paper below.

Return a JSON array. Each object must contain:
- "id": the paper id as given
- "what_it_is": 2 sentences on the problem, method, and strongest evidence
- "why_it_matters": 1 sentence on why this paper matters if the claims hold
- "who_should_care": 1 short sentence naming the audience that should pay attention
- "builders_should_care_if": 1 short sentence starting with "Builders should care if"
- "caveat": 1 sentence with the most important caveat or uncertainty

Papers:
{papers_json}
"""


def summary_as_text(summary: dict) -> str:
    if not summary:
        return ""

    parts = [
        summary.get("what_it_is", "").strip(),
        summary.get("why_it_matters", "").strip(),
    ]
    caveat = summary.get("caveat", "").strip()
    if caveat:
        parts.append(f"Caveat: {caveat}")
    return " ".join(part for part in parts if part)


def summarise_short(papers: list[dict]) -> dict[str, dict]:
    if not papers:
        return {}

    print(f"Writing structured summaries for {len(papers)} featured papers...")

    slim = [{"id": paper["paper_id"], "title": paper["title"], "abstract": paper["abstract"]} for paper in papers]
    items = _json_completion(
        SHORT_SYSTEM,
        SHORT_PROMPT.format(papers_json=json.dumps(slim, indent=2)),
        max_tokens=3600,
    )
    return {item["id"]: item for item in items if item.get("id")}


DEEP_SYSTEM = """You are a rigorous AI research analyst writing a deeper note for
especially important papers. Stay grounded in the provided abstract. If the
abstract does not justify a strong claim, say so plainly. Reply only with valid JSON."""

DEEP_PROMPT = """Analyse this paper in more depth.

Title: {title}
Abstract: {abstract}
Selection note: {why_matched}
Groundbreaking note: {groundbreaking_reason}

Return a JSON object with exactly these keys:
- "problem": what concrete problem is the paper solving?
- "approach": what is the core method or idea?
- "evidence": what evidence is mentioned for the claims?
- "importance": why could this matter if the claims hold up?
- "limitations": what is still unclear, missing, or likely to limit generalisation?
- "category": one of "new method", "benchmark/eval", "theory", "survey/position", "application"
"""


def deep_summary(paper: dict) -> dict:
    return _json_completion(
        DEEP_SYSTEM,
        DEEP_PROMPT.format(
            title=paper["title"],
            abstract=paper["abstract"],
            why_matched=paper.get("why_matched", ""),
            groundbreaking_reason=paper.get("groundbreaking_reason", ""),
        ),
        max_tokens=900,
    )


def summarise_deep(papers: list[dict]) -> dict[str, dict]:
    if not papers:
        return {}

    print(f"Writing deeper analysis for {len(papers)} groundbreaking papers...")
    results: dict[str, dict] = {}

    for paper in papers:
        try:
            results[paper["paper_id"]] = deep_summary(paper)
        except Exception as exc:
            print(f"  -> deep summary failed for {paper['paper_id']}: {exc}")
            results[paper["paper_id"]] = {}

    return results


ISSUE_BRIEF_SYSTEM = """You are writing the opening editorial note for a premium AI
research newsletter. The tone is sharp, clear, and specific. Avoid hype and vague
trend-speak. Reply only with valid JSON."""

ISSUE_BRIEF_PROMPT = """Given this edition's papers and themes, write an opening brief.

Themes:
{themes_text}

Papers:
{papers_text}

Return a JSON object with:
- "headline": one sharp line about what changed in this batch of research
- "opening": 2 sentences introducing the edition
- "key_takeaways": array of exactly 3 short bullets
- "skeptic_note": 1 sentence on what readers should be cautious about
"""


def issue_brief(papers: list[dict], short_summaries: dict[str, dict], themes: list[dict]) -> dict:
    if not papers:
        return {}

    print("Writing issue brief...")

    themes_text = "\n".join(f"- {theme['theme']}: {theme['description']}" for theme in themes)
    papers_text = "\n\n".join(
        f"- {paper['title']}\n"
        f"  What it is: {short_summaries.get(paper['paper_id'], {}).get('what_it_is', '')}\n"
        f"  Why it matters: {short_summaries.get(paper['paper_id'], {}).get('why_it_matters', '')}\n"
        f"  Caveat: {short_summaries.get(paper['paper_id'], {}).get('caveat', '')}"
        for paper in papers
    )

    result = _json_completion(
        ISSUE_BRIEF_SYSTEM,
        ISSUE_BRIEF_PROMPT.format(themes_text=themes_text, papers_text=papers_text),
        max_tokens=1200,
    )
    normalized = _normalize_issue_brief(result)
    return _with_fallback_issue_brief(normalized, papers, short_summaries, themes)


def _normalize_issue_brief(result) -> dict:
    if isinstance(result, dict):
        return {
            "headline": result.get("headline", ""),
            "opening": result.get("opening", ""),
            "key_takeaways": result.get("key_takeaways", []) if isinstance(result.get("key_takeaways", []), list) else [],
            "skeptic_note": result.get("skeptic_note", ""),
        }

    if isinstance(result, list) and result:
        for item in result:
            if isinstance(item, dict):
                return _normalize_issue_brief(item)

    return {
        "headline": "",
        "opening": "",
        "key_takeaways": [],
        "skeptic_note": "",
    }


def _with_fallback_issue_brief(
    brief: dict,
    papers: list[dict],
    short_summaries: dict[str, dict],
    themes: list[dict],
) -> dict:
    fallback = _fallback_issue_brief(papers, short_summaries, themes)

    headline = (brief.get("headline") or "").strip()
    opening = (brief.get("opening") or "").strip()
    skeptic_note = (brief.get("skeptic_note") or "").strip()
    key_takeaways = brief.get("key_takeaways", [])
    if not isinstance(key_takeaways, list):
        key_takeaways = []
    key_takeaways = [str(item).strip() for item in key_takeaways if str(item).strip()]

    return {
        "headline": headline or fallback["headline"],
        "opening": opening or fallback["opening"],
        "key_takeaways": key_takeaways[:3] or fallback["key_takeaways"],
        "skeptic_note": skeptic_note or fallback["skeptic_note"],
    }


def _fallback_issue_brief(
    papers: list[dict],
    short_summaries: dict[str, dict],
    themes: list[dict],
) -> dict:
    top_paper = papers[0] if papers else {}
    top_summary = short_summaries.get(top_paper.get("paper_id", ""), {}) if top_paper else {}

    headline = "AI research is splitting between stronger evaluation pressure and more system-level engineering."
    if themes:
        headline = f"This edition is defined by {themes[0]['theme'].lower()} and the systems work needed to make it hold up."

    if len(themes) >= 2:
        opening = (
            f"The strongest papers this cycle cluster around {themes[0]['theme'].lower()} and "
            f"{themes[1]['theme'].lower()}, which suggests the field is pushing on both capability and reliability at once."
        )
    elif themes:
        opening = (
            f"The best work in this batch points toward {themes[0]['theme'].lower()} as a meaningful direction, "
            "but the papers still vary a lot in how well they support their claims."
        )
    elif top_paper:
        opening = (
            f"The top paper this edition, {top_paper['title']}, stood out because it looks more consequential than a routine benchmark win."
        )
    else:
        opening = "This edition pulls together the handful of papers that looked genuinely worth a technical reader's time."

    takeaways: list[str] = []
    for theme in themes[:3]:
        takeaways.append(theme["description"])

    for paper in papers[:3]:
        summary = short_summaries.get(paper["paper_id"], {})
        why = summary.get("why_it_matters", "").strip()
        if why and why not in takeaways:
            takeaways.append(why)
        if len(takeaways) >= 3:
            break

    if len(takeaways) < 3 and top_summary.get("what_it_is"):
        takeaways.append(top_summary["what_it_is"])

    takeaways = [item.strip() for item in takeaways if item.strip()][:3]
    while len(takeaways) < 3:
        takeaways.append("A lot of the apparent progress still depends on careful reading of the evidence, not just the headline claims.")

    skeptic_note = ""
    for paper in papers:
        caveat = short_summaries.get(paper["paper_id"], {}).get("caveat", "").strip()
        if caveat:
            skeptic_note = caveat
            break

    if not skeptic_note:
        skeptic_note = "Several papers look promising, but abstracts alone are rarely enough to distinguish real novelty from better packaging."

    return {
        "headline": headline,
        "opening": opening,
        "key_takeaways": takeaways,
        "skeptic_note": skeptic_note,
    }


WATCHLIST_SYSTEM = """You are choosing a small 'worth watching' list for an AI research
newsletter. These are not the top papers, but they are interesting enough to monitor.
Avoid filler. Reply only with valid JSON."""

WATCHLIST_PROMPT = """From these candidate papers, pick up to {top_k} that are worth
watching but were not strong enough to make the main feature list.

Return a JSON array where each item contains:
- "id": the paper id
- "title": the title
- "reason": 1 sentence on why it is worth watching

Candidates:
{papers_json}
"""


def build_watchlist(candidates: list[dict], top_k: int = 3) -> list[dict]:
    if not candidates:
        return []

    print(f"Selecting up to {top_k} watchlist papers...")
    slim = [
        {
            "id": paper["paper_id"],
            "title": paper["title"],
            "abstract": paper["abstract"][:500],
            "categories": json.loads(paper["categories"]) if isinstance(paper["categories"], str) else paper["categories"],
        }
        for paper in candidates[:8]
    ]

    result = _json_completion(
        WATCHLIST_SYSTEM,
        WATCHLIST_PROMPT.format(top_k=top_k, papers_json=json.dumps(slim, indent=2)),
        max_tokens=1200,
    )
    return _normalize_watchlist(result)


def _normalize_watchlist(result) -> list[dict]:
    if isinstance(result, list):
        cleaned = []
        for item in result:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title", "")).strip()
            reason = str(item.get("reason", "")).strip()
            paper_id = str(item.get("id", "")).strip()
            if title or reason or paper_id:
                cleaned.append({"id": paper_id, "title": title, "reason": reason})
        return cleaned

    if isinstance(result, dict):
        items = result.get("items")
        if isinstance(items, list):
            return _normalize_watchlist(items)

    return []


META_SYSTEM = """You identify the real patterns across a batch of AI research papers.
Prefer specific shifts in methods, capabilities, bottlenecks, or evaluation norms.
Reply only with valid JSON."""

META_PROMPT = """Given these featured papers from the {issue_label} edition, identify
the 3 most notable themes. Avoid vague observations.

Papers:
{papers_text}

Return a JSON array of 3 objects with:
- "theme": short label, 5 words max
- "description": 2 sentences on what is happening and why it matters
"""


def meta_summary(papers: list[dict], short_summaries: dict[str, dict], issue_label: str) -> list[dict]:
    if not papers:
        return []

    print("Identifying cross-paper themes...")

    papers_text = "\n\n".join(
        f"- {paper['title']}\n"
        f"  What it is: {short_summaries.get(paper['paper_id'], {}).get('what_it_is', '')}\n"
        f"  Why it matters: {short_summaries.get(paper['paper_id'], {}).get('why_it_matters', '')}"
        for paper in papers
    )

    return _json_completion(
        META_SYSTEM,
        META_PROMPT.format(issue_label=issue_label, papers_text=papers_text),
        max_tokens=900,
    )


LINKEDIN_SYSTEM = """You write crisp LinkedIn posts for an AI research newsletter.
The audience is technical. Be specific, sharp, and readable. Avoid hype. Use
line breaks generously. Use 0 to 2 emojis. No hashtag spam."""

LINKEDIN_PROMPT = """Write a LinkedIn post for this newsletter edition.

Newsletter name: {newsletter_name}
Edition: {issue_label}
Themes: {themes}
Top papers: {top_papers}
Subscribe URL: {subscribe_url}

Requirements:
- Open with a punchy observation about the research cycle
- Mention the 3 themes
- Name the top 3 papers with short reasons to care
- End with a clear subscribe call to action
- 150 to 230 words
"""


def linkedin_post(
    newsletter_name: str,
    issue_label: str,
    themes: list[dict],
    top_papers: list[dict],
    short_summaries: dict[str, dict],
) -> str:
    print("Writing LinkedIn post...")

    top_three = "\n".join(
        f"{index}. {paper['title']} - "
        f"{summary_as_text(short_summaries.get(paper['paper_id'], {}))[:140]}"
        for index, paper in enumerate(top_papers[:3], start=1)
    )
    theme_text = "; ".join(theme["theme"] for theme in themes) if themes else "No clear theme emerged"
    subscribe_url = CONFIG["public_base_url"] or "your signup link"

    return _text_completion(
        LINKEDIN_SYSTEM,
        LINKEDIN_PROMPT.format(
            newsletter_name=newsletter_name,
            issue_label=issue_label,
            themes=theme_text,
            top_papers=top_three,
            subscribe_url=subscribe_url,
        ),
        max_tokens=700,
    )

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
    response = client.messages.create(
        model=CONFIG["model"],
        max_tokens=max_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )
    return _extract_json(response.content[0].text)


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


SHORT_SYSTEM = """You write concise, honest research summaries for a technical AI newsletter.
Do not repeat the title. Avoid hype. Be explicit about why the paper matters and
where the evidence looks thin. Reply only with valid JSON."""

SHORT_PROMPT = """Write a short summary for each paper below.

Return a JSON array. Each object must contain:
- "id": the paper id as given
- "summary": 3 to 4 sentences covering the problem, the approach, the strongest result or evidence, and one honest caveat or constraint

Papers:
{papers_json}
"""


def summarise_short(papers: list[dict]) -> dict[str, str]:
    if not papers:
        return {}

    print(f"Writing short summaries for {len(papers)} featured papers...")

    slim = [{"id": paper["paper_id"], "title": paper["title"], "abstract": paper["abstract"]} for paper in papers]
    items = _json_completion(
        SHORT_SYSTEM,
        SHORT_PROMPT.format(papers_json=json.dumps(slim, indent=2)),
        max_tokens=3200,
    )
    return {item["id"]: item["summary"] for item in items if item.get("id")}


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


def meta_summary(papers: list[dict], short_summaries: dict[str, str], issue_label: str) -> list[dict]:
    if not papers:
        return []

    print("Identifying cross-paper themes...")

    papers_text = "\n\n".join(
        f"- {paper['title']}\n  {short_summaries.get(paper['paper_id'], '')}"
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
    short_summaries: dict[str, str],
) -> str:
    print("Writing LinkedIn post...")

    top_three = "\n".join(
        f"{index}. {paper['title']} - {short_summaries.get(paper['paper_id'], '')[:140]}"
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

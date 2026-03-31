import json
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from config import CONFIG


ARXIV_USER_AGENT = "agentic-ai-research-brief/1.0 (contact: newsletter operator)"


def fetch_arxiv_papers(lookback_days: int | None = None) -> list[dict]:
    days = lookback_days or CONFIG["lookback_days"]
    since_dt = datetime.now(timezone.utc) - timedelta(days=days)

    category_count = len(CONFIG["categories"])
    topic_count = len(CONFIG["topic_queries"])
    if topic_count:
        print(
            f"Fetching papers from ArXiv across {category_count} categories "
            f"and {topic_count} topic queries..."
        )
    else:
        print(f"Fetching papers from ArXiv across {category_count} categories...")

    papers_by_id: dict[str, dict] = {}
    total_targets = category_count + topic_count
    processed_targets = 0

    for category in CONFIG["categories"]:
        processed_targets += 1
        try:
            category_papers = _fetch_category(category, since_dt)
            print(f"  {category}: {len(category_papers)} papers")
        except Exception as exc:
            print(f"  {category}: failed to fetch after retries ({exc})")
            category_papers = []

        for paper in category_papers:
            _merge_paper(papers_by_id, paper)

        if processed_targets < total_targets:
            time.sleep(CONFIG["arxiv_request_delay_s"])

    for index, query in enumerate(CONFIG["topic_queries"], start=1):
        processed_targets += 1
        label = _topic_label(index, query)
        try:
            query_papers = _fetch_topic_query(query, label, since_dt)
            print(f"  {label}: {len(query_papers)} papers")
        except Exception as exc:
            print(f"  {label}: failed to fetch after retries ({exc})")
            query_papers = []

        for paper in query_papers:
            _merge_paper(papers_by_id, paper)

        if processed_targets < total_targets:
            time.sleep(CONFIG["arxiv_request_delay_s"])

    papers = sorted(
        papers_by_id.values(),
        key=lambda paper: paper["published_date"],
        reverse=True,
    )

    if CONFIG["papers_to_fetch"] > 0:
        papers = papers[: CONFIG["papers_to_fetch"]]

    print(f"  -> {len(papers)} unique papers after dedupe")
    return papers


def _fetch_category(category: str, since_dt: datetime) -> list[dict]:
    return _fetch_query(
        query=f"cat:{category}",
        label=category,
        since_dt=since_dt,
        max_results=CONFIG["papers_per_category"],
        source_category=category,
    )


def _fetch_topic_query(query: str, label: str, since_dt: datetime) -> list[dict]:
    return _fetch_query(
        query=query,
        label=label,
        since_dt=since_dt,
        max_results=CONFIG["papers_per_query"],
    )


def _fetch_query(
    query: str,
    label: str,
    since_dt: datetime,
    max_results: int,
    source_category: str | None = None,
) -> list[dict]:
    xml_data = _fetch_query_xml(query, label, max_results)
    papers = _parse_arxiv_xml(xml_data)
    filtered_papers = []
    for paper in papers:
        if not _paper_is_recent_enough(paper, since_dt):
            continue
        paper.setdefault("categories", [])
        if source_category and source_category not in paper["categories"]:
            paper["categories"].append(source_category)
        filtered_papers.append(paper)
    return filtered_papers


def _fetch_query_xml(query: str, label: str, max_results: int) -> bytes:
    last_error: Exception | None = None

    for base_url in CONFIG["arxiv_api_urls"]:
        params = urllib.parse.urlencode(
            {
                "search_query": query,
                "start": 0,
                "max_results": max_results,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            }
        )
        url = f"{base_url}?{params}"

        try:
            xml_data = _fetch_url_with_retries(url, label)
            _validate_arxiv_feed(xml_data, label, base_url)
            return xml_data
        except Exception as exc:
            last_error = exc
            print(f"    {label}: endpoint {base_url} failed ({exc})")

    if last_error is None:
        raise RuntimeError(f"Failed to fetch query {label}")
    raise last_error


def _fetch_url_with_retries(url: str, category: str, attempts: int = 4) -> bytes:
    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": ARXIV_USER_AGENT,
            },
        )

        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            last_error = exc
            retryable = exc.code >= 500 or exc.code == 429
            if not retryable or attempt == attempts:
                break
            wait_seconds = min(2 ** attempt, 12)
            print(f"    retrying {category} after HTTP {exc.code} in {wait_seconds}s...")
            time.sleep(wait_seconds)
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt == attempts:
                break
            wait_seconds = min(2 ** attempt, 12)
            print(f"    retrying {category} after network error in {wait_seconds}s...")
            time.sleep(wait_seconds)

    if last_error is None:
        raise RuntimeError(f"Failed to fetch category {category}")
    raise last_error


def _validate_arxiv_feed(xml_data: bytes, category: str, base_url: str) -> None:
    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError as exc:
        raise RuntimeError(f"non-XML response from {base_url}") from exc

    tag = root.tag.lower()
    if not tag.endswith("feed"):
        snippet = xml_data[:160].decode("utf-8", "replace").replace("\n", " ")
        raise RuntimeError(f"unexpected response root for {category}: {snippet}")


def _parse_arxiv_xml(xml_data: bytes) -> list[dict]:
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(xml_data)
    papers: list[dict] = []

    for entry in root.findall("atom:entry", ns):
        try:
            title_node = entry.find("atom:title", ns)
            abstract_node = entry.find("atom:summary", ns)
            id_node = entry.find("atom:id", ns)
            published_node = entry.find("atom:published", ns)

            if any(node is None for node in (title_node, abstract_node, id_node, published_node)):
                continue

            title = (title_node.text or "").strip().replace("\n", " ")
            abstract = (abstract_node.text or "").strip().replace("\n", " ")
            arxiv_id = (id_node.text or "").strip().split("/abs/")[-1]
            authors = [
                (author.find("atom:name", ns).text or "").strip()
                for author in entry.findall("atom:author", ns)
                if author.find("atom:name", ns) is not None
            ]
            published = (published_node.text or "").strip()
            categories = [node.get("term") for node in entry.findall("atom:category", ns) if node.get("term")]

            papers.append(
                {
                    "id": arxiv_id,
                    "title": title,
                    "abstract": abstract[:1800],
                    "authors": authors[:8],
                    "published_date": published,
                    "url": f"https://arxiv.org/abs/{arxiv_id}",
                    "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                    "categories": categories,
                }
            )
        except Exception:
            continue

    return papers


def _paper_is_recent_enough(paper: dict, since_dt: datetime) -> bool:
    try:
        published_at = datetime.fromisoformat(paper["published_date"].replace("Z", "+00:00"))
    except ValueError:
        return False
    return published_at >= since_dt


def _merge_paper(papers_by_id: dict[str, dict], paper: dict) -> None:
    existing = papers_by_id.get(paper["id"])
    if not existing:
        papers_by_id[paper["id"]] = paper
        return

    merged_categories = set(existing.get("categories", []))
    merged_categories.update(paper.get("categories", []))
    existing["categories"] = sorted(merged_categories)


def _topic_label(index: int, query: str) -> str:
    summary = query.replace("all:", "").replace('"', "")
    summary = summary.replace(" OR ", " / ")
    if len(summary) > 48:
        summary = summary[:45].rstrip() + "..."
    return f"topic {index}: {summary}"


def _weighted_keyword_hits(title_text: str, text: str, keywords: list[str], title_weight: float, body_weight: float) -> float:
    score = 0.0
    for keyword in keywords:
        needle = keyword.lower()
        if needle in title_text:
            score += title_weight
        elif needle in text:
            score += body_weight
    return score


def keyword_score(paper: dict) -> float:
    text = f"{paper['title']} {paper['abstract']}".lower()
    title_text = paper["title"].lower()
    authors = [author.lower() for author in paper.get("authors", [])]
    whitelist = [author.lower() for author in CONFIG["author_whitelist"]]

    editorial_hits = _weighted_keyword_hits(
        title_text,
        text,
        CONFIG["interest_keywords"],
        title_weight=2.0,
        body_weight=1.0,
    )
    core_hits = _weighted_keyword_hits(
        title_text,
        text,
        CONFIG["core_ai_keywords"],
        title_weight=1.0,
        body_weight=0.5,
    )

    author_bonus = 0.2 * sum(1 for whitelisted in whitelist if any(whitelisted in author for author in authors))

    try:
        published_at = datetime.fromisoformat(paper["published_date"].replace("Z", "+00:00"))
        days_old = (datetime.now(timezone.utc) - published_at).days
        recency_bonus = 0.15 if days_old <= 2 else 0.05 if days_old <= 4 else 0
    except ValueError:
        recency_bonus = 0

    category_bonus = min(len(set(paper.get("categories", []))) * 0.02, 0.08)
    editorial_score = editorial_hits / max(len(CONFIG["interest_keywords"]), 1)
    core_score = core_hits / max(len(CONFIG["core_ai_keywords"]), 1)
    return round(editorial_score + (0.45 * core_score) + author_bonus + recency_bonus + category_bonus, 4)


def score_papers(papers: list[dict]) -> list[dict]:
    for paper in papers:
        paper["keyword_score"] = keyword_score(paper)

    papers.sort(key=lambda paper: paper["keyword_score"], reverse=True)

    if papers:
        positive = sum(1 for paper in papers if paper["keyword_score"] > 0)
        print(f"  -> top keyword score: {papers[0]['keyword_score']:.3f} | papers with score > 0: {positive}")
    else:
        print("  -> no papers returned from ArXiv")

    return papers


def shortlist_for_model(candidates: list[dict], limit: int) -> list[dict]:
    if len(candidates) <= limit:
        return candidates

    ordered = sorted(
        candidates,
        key=lambda paper: (paper.get("keyword_score", 0), paper.get("published_date", "")),
        reverse=True,
    )

    selected: list[dict] = []
    seen_ids: set[str] = set()

    def add_paper(paper: dict) -> None:
        paper_id = paper.get("paper_id")
        if not paper_id or paper_id in seen_ids:
            return
        seen_ids.add(paper_id)
        selected.append(paper)

    guaranteed_top = max(limit // 2, min(24, limit))
    for paper in ordered[:guaranteed_top]:
        add_paper(paper)

    buckets: dict[str, list[dict]] = {}
    for paper in ordered:
        if paper.get("paper_id") in seen_ids:
            continue
        primary_category = _primary_category(paper)
        buckets.setdefault(primary_category, []).append(paper)

    bucket_order = sorted(
        buckets,
        key=lambda category: (
            buckets[category][0].get("keyword_score", 0),
            buckets[category][0].get("published_date", ""),
        ),
        reverse=True,
    )

    while len(selected) < limit:
        progressed = False
        for category in bucket_order:
            if not buckets[category]:
                continue
            add_paper(buckets[category].pop(0))
            progressed = True
            if len(selected) >= limit:
                break
        if not progressed:
            break

    if len(selected) < limit:
        recent_remaining = sorted(
            (paper for paper in ordered if paper.get("paper_id") not in seen_ids),
            key=lambda paper: paper.get("published_date", ""),
            reverse=True,
        )
        for paper in recent_remaining:
            add_paper(paper)
            if len(selected) >= limit:
                break

    return selected[:limit]


def _primary_category(paper: dict) -> str:
    categories = paper.get("categories", [])
    if isinstance(categories, str):
        try:
            categories = json.loads(categories)
        except json.JSONDecodeError:
            categories = []
    if not categories:
        return "uncategorized"
    return str(categories[0])

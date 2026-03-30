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

    print(f"Fetching papers from ArXiv across {len(CONFIG['categories'])} categories...")

    papers_by_id: dict[str, dict] = {}
    for index, category in enumerate(CONFIG["categories"]):
        try:
            category_papers = _fetch_category(category, since_dt)
            print(f"  {category}: {len(category_papers)} papers")
        except Exception as exc:
            print(f"  {category}: failed to fetch after retries ({exc})")
            category_papers = []

        for paper in category_papers:
            papers_by_id.setdefault(paper["id"], paper)

        if index < len(CONFIG["categories"]) - 1:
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
    query = f"cat:{category}"
    xml_data = _fetch_category_xml(query, category)

    papers = _parse_arxiv_xml(xml_data)
    filtered_papers = []
    for paper in papers:
        if not _paper_is_recent_enough(paper, since_dt):
            continue
        paper.setdefault("categories", [])
        if category not in paper["categories"]:
            paper["categories"].append(category)
        filtered_papers.append(paper)
    return filtered_papers


def _fetch_category_xml(query: str, category: str) -> bytes:
    last_error: Exception | None = None

    for base_url in CONFIG["arxiv_api_urls"]:
        params = urllib.parse.urlencode(
            {
                "search_query": query,
                "start": 0,
                "max_results": CONFIG["papers_per_category"],
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            }
        )
        url = f"{base_url}?{params}"

        try:
            xml_data = _fetch_url_with_retries(url, category)
            _validate_arxiv_feed(xml_data, category, base_url)
            return xml_data
        except Exception as exc:
            last_error = exc
            print(f"    {category}: endpoint {base_url} failed ({exc})")

    if last_error is None:
        raise RuntimeError(f"Failed to fetch category {category}")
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


def keyword_score(paper: dict) -> float:
    text = f"{paper['title']} {paper['abstract']}".lower()
    title_text = paper["title"].lower()
    authors = [author.lower() for author in paper.get("authors", [])]
    whitelist = [author.lower() for author in CONFIG["author_whitelist"]]

    hits = 0
    for keyword in CONFIG["interest_keywords"]:
        needle = keyword.lower()
        if needle in title_text:
            hits += 2
        elif needle in text:
            hits += 1

    author_bonus = 0.2 * sum(1 for whitelisted in whitelist if any(whitelisted in author for author in authors))

    try:
        published_at = datetime.fromisoformat(paper["published_date"].replace("Z", "+00:00"))
        days_old = (datetime.now(timezone.utc) - published_at).days
        recency_bonus = 0.15 if days_old <= 2 else 0.05 if days_old <= 4 else 0
    except ValueError:
        recency_bonus = 0

    category_bonus = min(len(set(paper.get("categories", []))) * 0.02, 0.08)
    raw_score = hits / max(len(CONFIG["interest_keywords"]), 1)
    return round(raw_score + author_bonus + recency_bonus + category_bonus, 4)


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

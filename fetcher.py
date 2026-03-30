import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from config import CONFIG


ARXIV_API_URL = "https://export.arxiv.org/api/query"


def fetch_arxiv_papers(lookback_days: int | None = None) -> list[dict]:
    days = lookback_days or CONFIG["lookback_days"]
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y%m%d0000")

    print(f"Fetching papers from ArXiv across {len(CONFIG['categories'])} categories...")

    papers_by_id: dict[str, dict] = {}
    for index, category in enumerate(CONFIG["categories"]):
        category_papers = _fetch_category(category, since)
        print(f"  {category}: {len(category_papers)} papers")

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


def _fetch_category(category: str, since: str) -> list[dict]:
    query = f"cat:{category} AND submittedDate:[{since} TO 99999999235959]"
    params = urllib.parse.urlencode(
        {
            "search_query": query,
            "start": 0,
            "max_results": CONFIG["papers_per_category"],
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
    )
    url = f"{ARXIV_API_URL}?{params}"

    with urllib.request.urlopen(url, timeout=30) as response:
        xml_data = response.read()

    papers = _parse_arxiv_xml(xml_data)
    for paper in papers:
        paper.setdefault("categories", [])
        if category not in paper["categories"]:
            paper["categories"].append(category)
    return papers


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

            if not all([title_node, abstract_node, id_node, published_node]):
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

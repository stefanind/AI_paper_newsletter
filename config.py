import os
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value == "":
        return default
    return int(value)


def _str_env(name: str, default: str) -> str:
    value = os.getenv(name)
    if value is None or value == "":
        return default
    return value


def _csv_env(name: str, default: list[str]) -> list[str]:
    value = os.getenv(name)
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


def _csv_env_raw(name: str, default: list[str]) -> list[str]:
    value = os.getenv(name)
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


def _weekday_env(name: str, default: list[int]) -> list[int]:
    raw_values = _csv_env(name, [str(day) for day in default])
    return sorted({int(day) for day in raw_values})


CONFIG = {
    "newsletter_name": os.getenv("NEWSLETTER_NAME", "Agentic AI Research Brief"),
    "your_name": os.getenv("YOUR_NAME", "Your Name"),
    "your_email": os.getenv("YOUR_EMAIL", "you@example.com"),
    "reply_to_email": os.getenv("REPLY_TO_EMAIL", os.getenv("YOUR_EMAIL", "you@example.com")),
    "issue_timezone": os.getenv("ISSUE_TIMEZONE", "America/Los_Angeles"),
    "issue_weekdays": _weekday_env("ISSUE_WEEKDAYS", [0, 3]),
    "gmail_address": os.getenv("GMAIL_ADDRESS", "you@example.com"),
    "gmail_app_password": os.getenv("GMAIL_APP_PASSWORD", ""),
    "anthropic_api_key": os.getenv("ANTHROPIC_API_KEY", ""),
    "model": os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
    "database_url": _str_env("DATABASE_URL", ""),
    "database_path": _str_env("DATABASE_PATH", str(BASE_DIR / "papers.db")),
    "public_base_url": os.getenv("PUBLIC_BASE_URL", ""),
    "archive_base_url": os.getenv("ARCHIVE_BASE_URL", ""),
    "subscribe_host": os.getenv("SUBSCRIBE_HOST", "0.0.0.0" if os.getenv("PORT") else "127.0.0.1"),
    "subscribe_port": _int_env("SUBSCRIBE_PORT", _int_env("PORT", 8080)),
    "arxiv_api_urls": _csv_env_raw(
        "ARXIV_API_URLS",
        [
            "http://export.arxiv.org/api/query",
            "https://export.arxiv.org/api/query",
        ],
    ),
    "categories": _csv_env(
        "ARXIV_CATEGORIES",
        [
            "cs.AI",
            "cs.LG",
            "cs.CL",
            "cs.CV",
            "cs.NE",
            "cs.MA",
            "cs.RO",
            "cs.SE",
            "cs.IR",
            "stat.ML",
        ],
    ),
    "topic_queries": _csv_env_raw(
        "ARXIV_TOPIC_QUERIES",
        [
            'all:"large language model" OR all:llm OR all:"foundation model"',
            'all:agent OR all:agentic OR all:"computer use" OR all:"tool use"',
            'all:reasoning OR all:"test-time compute" OR all:"chain of thought"',
            'all:multimodal OR all:"vision language" OR all:"vision-language"',
            'all:alignment OR all:interpretability OR all:safety',
            'all:attention OR all:architecture OR all:inference OR all:"efficient training"',
        ],
    ),
    "papers_to_fetch": _int_env("PAPERS_TO_FETCH", 240),
    "papers_per_category": _int_env("PAPERS_PER_CATEGORY", 50),
    "papers_per_query": _int_env("PAPERS_PER_QUERY", 30),
    "papers_for_model": _int_env("PAPERS_FOR_MODEL", 80),
    "model_candidate_pool": _int_env("MODEL_CANDIDATE_POOL", 180),
    "papers_to_feature": _int_env("PAPERS_TO_FEATURE", 8),
    "max_deep_dives": _int_env("MAX_DEEP_DIVES", 3),
    "lookback_days": _int_env("LOOKBACK_DAYS", 4),
    "fetch_overlap_days": _int_env("FETCH_OVERLAP_DAYS", 1),
    "arxiv_request_delay_s": float(os.getenv("ARXIV_REQUEST_DELAY_S", "0.5")),
    "interest_keywords": _csv_env(
        "INTEREST_KEYWORDS",
        [
            "agent",
            "agentic",
            "reasoning",
            "planning",
            "tool use",
            "reinforcement learning",
            "rlhf",
            "alignment",
            "safety",
            "interpretability",
            "mechanistic",
            "hallucination",
            "robustness",
            "adversarial",
            "multimodal",
            "vision language",
            "foundation model",
            "large language model",
            "llm",
            "transformer",
            "diffusion",
            "post-training",
            "fine-tuning",
            "distillation",
            "quantization",
            "synthetic data",
            "retrieval",
            "rag",
            "code generation",
            "evaluation",
            "benchmark",
            "world model",
            "robotics",
            "state of the art",
            "scaling",
        ],
    ),
    "core_ai_keywords": _csv_env(
        "CORE_AI_KEYWORDS",
        [
            "attention",
            "architecture",
            "inference",
            "pretraining",
            "pre-training",
            "self-supervised",
            "representation learning",
            "optimizer",
            "efficiency",
            "compression",
            "sparsity",
            "mixture of experts",
            "memory",
            "dataset",
            "benchmark",
            "evaluation",
            "theory",
            "simulation",
            "planning",
            "reasoning",
        ],
    ),
    "author_whitelist": _csv_env("AUTHOR_WHITELIST", []),
}

from __future__ import annotations

import json
from pathlib import Path

from config import ARTICLES_DIR, RAW_DIR
from matome.models import MatomeArticle, RawThread


def ensure_data_dirs() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    ARTICLES_DIR.mkdir(parents=True, exist_ok=True)


def save_raw_thread(thread: RawThread) -> Path:
    ensure_data_dirs()
    path = RAW_DIR / f"thread_{thread.thread_id}.json"
    path.write_text(thread.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_raw_thread(thread_id: int) -> RawThread | None:
    path = RAW_DIR / f"thread_{thread_id}.json"
    if not path.exists():
        return None
    return RawThread.model_validate_json(path.read_text(encoding="utf-8"))


def save_article(article: MatomeArticle) -> Path:
    ensure_data_dirs()
    path = ARTICLES_DIR / f"{article.article_id}.json"
    path.write_text(article.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_article(article_id: str) -> MatomeArticle | None:
    path = ARTICLES_DIR / f"{article_id}.json"
    if not path.exists():
        return None
    return MatomeArticle.model_validate_json(path.read_text(encoding="utf-8"))


def load_all_articles() -> list[MatomeArticle]:
    ensure_data_dirs()
    articles: list[MatomeArticle] = []
    for path in sorted(ARTICLES_DIR.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            articles.append(MatomeArticle.model_validate(raw))
        except Exception:
            continue
    articles.sort(key=lambda a: (a.created_at, a.thread_id), reverse=True)
    return articles


def get_existing_thread_ids() -> set[int]:
    return {a.thread_id for a in load_all_articles()}

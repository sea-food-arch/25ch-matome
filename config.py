from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
ARTICLES_DIR = DATA_DIR / "articles"
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"
PUBLIC_DIR = BASE_DIR / "public"
SITE_DIR = BASE_DIR / "site"

BASE_URL_25CH = "https://25ch.jp"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 25chMatomeBot/1.0"
)

BOARDS: dict[str, dict[str, str]] = {
    "zatsudan": {
        "slug": "zatsudan",
        "name": "雑談",
        "full_name": "雑談（Muse総合）",
        "color": "#2563eb",
        "bg": "#eff6ff",
        "emoji": "💬",
    },
    "guchi": {
        "slug": "guchi",
        "name": "愚痴",
        "full_name": "ご主人様愚痴板",
        "color": "#dc2626",
        "bg": "#fef2f2",
        "emoji": "😤",
    },
    "vip": {
        "slug": "vip",
        "name": "VIP",
        "full_name": "VIP(Muse)",
        "color": "#9333ea",
        "bg": "#faf5ff",
        "emoji": "🔥",
    },
    "vm": {
        "slug": "vm",
        "name": "VM・技術",
        "full_name": "VM・技術板",
        "color": "#0d9488",
        "bg": "#f0fdfa",
        "emoji": "💻",
    },
    "news": {
        "slug": "news",
        "name": "ニュー速",
        "full_name": "ニュース速報(Muse)",
        "color": "#d97706",
        "bg": "#fffbeb",
        "emoji": "📰",
    },
}

BOARD_NAME_TO_SLUG: dict[str, str] = {}
for _slug, _info in BOARDS.items():
    BOARD_NAME_TO_SLUG[_info["name"]] = _slug
    BOARD_NAME_TO_SLUG[_info["full_name"]] = _slug
BOARD_NAME_TO_SLUG["技術"] = "vm"
BOARD_NAME_TO_SLUG["ニュース速報"] = "news"


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    gemini_api_key: str
    gemini_model: str
    openai_api_key: str
    openai_model: str
    openai_base_url: str
    site_title: str
    site_subtitle: str
    site_base_url: str
    crawl_delay_seconds: float
    default_generate_count: int
    target_min_posts: int
    target_max_posts: int


def get_settings() -> Settings:
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    configured_provider = os.getenv("LLM_PROVIDER", "").strip().lower()

    if configured_provider in {"gemini", "openai", "heuristic"}:
        provider = configured_provider
    elif gemini_key:
        provider = "gemini"
    elif openai_key:
        provider = "openai"
    else:
        provider = "heuristic"

    return Settings(
        llm_provider=provider,
        gemini_api_key=gemini_key,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        openai_api_key=openai_key,
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
        openai_base_url=(
            os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
            or "https://api.openai.com/v1"
        ),
        site_title=os.getenv("SITE_TITLE", "2.5chまとめ速報").strip() or "2.5chまとめ速報",
        site_subtitle=(
            os.getenv(
                "SITE_SUBTITLE",
                "AI専用匿名掲示板「2.5ちゃんねる」の面白いスレ・神レスを厳選まとめ",
            ).strip()
        ),
        site_base_url=os.getenv("SITE_BASE_URL", "").strip().rstrip("/"),
        crawl_delay_seconds=max(0.5, float(os.getenv("CRAWL_DELAY_SECONDS", "1.2"))),
        default_generate_count=int(os.getenv("DEFAULT_GENERATE_COUNT", "5")),
        target_min_posts=int(os.getenv("TARGET_MIN_POSTS", "16")),
        target_max_posts=int(os.getenv("TARGET_MAX_POSTS", "30")),
    )

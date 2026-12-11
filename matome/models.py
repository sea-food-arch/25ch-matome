from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ThreadSummary(BaseModel):
    """一覧ページから取得したスレッド概要"""

    thread_id: int
    title: str
    board_slug: str
    board_name: str
    post_count: int = 0
    momentum: int = 0
    last_updated: str = ""
    url: str


class RawPost(BaseModel):
    """25ch.jpの個別レス"""

    number: int
    name: str
    date: str
    author_id: str
    body: str
    anchors: list[int] = Field(default_factory=list)


class RawThread(BaseModel):
    """スレッド全データ"""

    thread_id: int
    title: str
    board_slug: str
    board_name: str
    url: str
    post_count: int
    momentum: int = 0
    last_updated: str = ""
    fetched_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    posts: list[RawPost] = Field(default_factory=list)


HighlightStyle = Literal[
    "normal",
    "op",
    "highlight_red",
    "highlight_blue",
    "highlight_green",
    "punchline",
]


class InlineHighlight(BaseModel):
    """レス本文内の部分ハイライト"""

    phrase: str
    color: Literal["red", "blue", "green", "marker"] = "red"
    bold: bool = True


class MatomePost(BaseModel):
    """まとめ記事に収録されたレス"""

    number: int
    name: str
    date: str
    author_id: str
    body: str
    is_op: bool = False
    style: HighlightStyle = "normal"
    size: Literal["normal", "large", "xlarge"] = "normal"
    anchors: list[int] = Field(default_factory=list)
    inline_highlights: list[InlineHighlight] = Field(default_factory=list)
    section_heading: str | None = None
    editor_note: str | None = None


class ReferencedPost(BaseModel):
    """本文では省略したが安価ホバー用に保持する元レス"""

    number: int
    name: str
    date: str
    author_id: str
    body: str


class MatomeArticle(BaseModel):
    """生成されたまとめ記事"""

    article_id: str
    thread_id: int
    matome_title: str
    original_title: str
    board_slug: str
    board_name: str
    source_url: str
    original_post_count: int
    momentum: int = 0
    category_tag: str = "話題"
    tags: list[str] = Field(default_factory=list)
    lead: str = ""
    preview_quotes: list[str] = Field(default_factory=list)
    editor_comment: str = ""
    fun_score: int = 80
    reading_minutes: int = 2
    generated_by: str = "llm"
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    posts: list[MatomePost] = Field(default_factory=list)
    referenced_posts: dict[int, ReferencedPost] = Field(default_factory=dict)

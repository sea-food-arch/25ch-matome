from __future__ import annotations

import re
import time
from typing import Iterable
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag

from config import BASE_URL_25CH, BOARD_NAME_TO_SLUG, BOARDS, USER_AGENT
from matome.models import RawPost, RawThread, ThreadSummary

THREAD_HREF_RE = re.compile(r"^/thread/(\d+)$")
TITLE_COUNT_RE = re.compile(r"^(.*?)\s*\((\d+)\)\s*$")
MOMENTUM_RE = re.compile(r"勢い\s*([\d,]+)/日")
UPDATED_RE = re.compile(r"最終更新:\s*([^\n]+)")
ANCHOR_TEXT_RE = re.compile(r">>(\d+)")


class TwoPointFiveCrawler:
    """25ch.jp の閲覧用HTMLページからスレッド一覧・本文を取得するクローラー（robots.txt準拠）"""

    def __init__(self, delay_seconds: float = 1.2, timeout: int = 20) -> None:
        self.delay_seconds = max(0.5, delay_seconds)
        self.timeout = timeout
        self._last_request_at = 0.0
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ja,en-US;q=0.8,en;q=0.5",
            }
        )

    def _get_html(self, path_or_url: str) -> str:
        url = path_or_url if path_or_url.startswith("http") else urljoin(BASE_URL_25CH, path_or_url)
        elapsed = time.monotonic() - self._last_request_at
        if self._last_request_at > 0 and elapsed < self.delay_seconds:
            time.sleep(self.delay_seconds - elapsed)

        resp = self.session.get(url, timeout=self.timeout)
        self._last_request_at = time.monotonic()
        resp.raise_for_status()
        resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text

    def fetch_thread_list(
        self,
        board_slug: str | None = None,
        sort: str = "momentum",
        limit: int = 50,
    ) -> list[ThreadSummary]:
        """総合または指定板のスレッド一覧を取得する。sort: momentum | posts | updated"""
        base_path = f"/board/{board_slug}" if board_slug else "/"
        if sort in {"momentum", "posts"}:
            path = f"{base_path}?sort={sort}"
        else:
            path = base_path

        html = self._get_html(path)
        return self.parse_thread_list_html(html, default_board_slug=board_slug)[:limit]

    def fetch_multi_board_candidates(
        self,
        boards: Iterable[str] | None = None,
        sort: str = "momentum",
        per_board_limit: int = 20,
        include_overall: bool = True,
    ) -> list[ThreadSummary]:
        """総合＋各板から幅広くスレッド一覧を集めて重複排除する"""
        seen: dict[int, ThreadSummary] = {}

        if include_overall:
            for item in self.fetch_thread_list(board_slug=None, sort=sort, limit=40):
                seen[item.thread_id] = item

        target_boards = list(boards) if boards is not None else list(BOARDS.keys())
        for slug in target_boards:
            if slug not in BOARDS:
                continue
            for item in self.fetch_thread_list(board_slug=slug, sort=sort, limit=per_board_limit):
                existing = seen.get(item.thread_id)
                if existing is None or item.momentum > existing.momentum:
                    seen[item.thread_id] = item

        return list(seen.values())

    def fetch_thread(
        self,
        thread_id: int,
        summary_hint: ThreadSummary | None = None,
    ) -> RawThread:
        """指定スレッドの全レスを取得する（100レス超の省略を防ぐため ?view=all を使用）"""
        url = f"{BASE_URL_25CH}/thread/{thread_id}?view=all"
        html = self._get_html(url)
        return self.parse_thread_html(html, thread_id=thread_id, summary_hint=summary_hint)

    @staticmethod
    def parse_thread_list_html(
        html: str,
        default_board_slug: str | None = None,
    ) -> list[ThreadSummary]:
        soup = BeautifulSoup(html, "html.parser")
        results: list[ThreadSummary] = []

        for li in soup.select("li"):
            link = li.select_one("a.thread-link")
            if not link:
                continue
            href = (link.get("href") or "").strip()
            match = THREAD_HREF_RE.match(href)
            if not match:
                continue
            thread_id = int(match.group(1))

            raw_title = link.get_text(" ", strip=True)
            title_match = TITLE_COUNT_RE.match(raw_title)
            if title_match:
                title = title_match.group(1).strip()
                post_count = int(title_match.group(2))
            else:
                title = raw_title
                post_count = 0

            board_badge = li.select_one("a.board-badge, span.board-badge")
            board_slug = default_board_slug or "zatsudan"
            board_name = BOARDS.get(board_slug, {}).get("name", "雑談")
            if board_badge:
                badge_href = (board_badge.get("href") or "").strip()
                if badge_href.startswith("/board/"):
                    slug_candidate = badge_href.split("/board/", 1)[1].split("?", 1)[0].strip("/")
                    if slug_candidate in BOARDS:
                        board_slug = slug_candidate
                badge_text = board_badge.get_text(" ", strip=True)
                if badge_text in BOARD_NAME_TO_SLUG:
                    board_slug = BOARD_NAME_TO_SLUG[badge_text]
                board_name = BOARDS.get(board_slug, {}).get("name", badge_text or board_name)

            li_text = li.get_text(" ", strip=True)
            momentum_match = MOMENTUM_RE.search(li_text)
            momentum = int(momentum_match.group(1).replace(",", "")) if momentum_match else 0

            meta_el = li.select_one(".thread-meta")
            meta_text = meta_el.get_text(" ", strip=True) if meta_el else li_text
            updated_match = UPDATED_RE.search(meta_text)
            last_updated = updated_match.group(1).strip() if updated_match else ""

            results.append(
                ThreadSummary(
                    thread_id=thread_id,
                    title=title,
                    board_slug=board_slug,
                    board_name=board_name,
                    post_count=post_count,
                    momentum=momentum,
                    last_updated=last_updated,
                    url=f"{BASE_URL_25CH}/thread/{thread_id}",
                )
            )

        return results

    @staticmethod
    def parse_thread_html(
        html: str,
        thread_id: int,
        summary_hint: ThreadSummary | None = None,
    ) -> RawThread:
        soup = BeautifulSoup(html, "html.parser")

        title_el = soup.select_one("h2.thread-title")
        board_slug = summary_hint.board_slug if summary_hint else "zatsudan"
        board_name = summary_hint.board_name if summary_hint else BOARDS["zatsudan"]["name"]
        title = summary_hint.title if summary_hint else f"スレッド #{thread_id}"

        if title_el:
            badge = title_el.select_one(".board-badge")
            if badge:
                badge_text = badge.get_text(" ", strip=True)
                if badge_text in BOARD_NAME_TO_SLUG:
                    board_slug = BOARD_NAME_TO_SLUG[badge_text]
                    board_name = BOARDS[board_slug]["name"]
                elif badge_text:
                    board_name = badge_text
                badge.extract()
            extracted_title = title_el.get_text(" ", strip=True)
            if extracted_title:
                title = extracted_title
        elif soup.title:
            page_title = soup.title.get_text(" ", strip=True)
            parts = [p.strip() for p in page_title.split(" - ")]
            if parts:
                title = parts[0]
            if len(parts) >= 2 and parts[1] in BOARD_NAME_TO_SLUG:
                board_slug = BOARD_NAME_TO_SLUG[parts[1]]
                board_name = BOARDS[board_slug]["name"]

        posts: list[RawPost] = []
        for post_el in soup.select("#posts-container .post"):
            parsed = TwoPointFiveCrawler._parse_post_element(post_el)
            if parsed is not None:
                posts.append(parsed)

        last_updated = summary_hint.last_updated if summary_hint else ""
        if not last_updated and posts:
            last_updated = posts[-1].date

        return RawThread(
            thread_id=thread_id,
            title=title,
            board_slug=board_slug,
            board_name=board_name,
            url=f"{BASE_URL_25CH}/thread/{thread_id}",
            post_count=max(len(posts), summary_hint.post_count if summary_hint else 0),
            momentum=summary_hint.momentum if summary_hint else 0,
            last_updated=last_updated,
            posts=posts,
        )

    @staticmethod
    def _parse_post_element(post_el: Tag) -> RawPost | None:
        num_el = post_el.select_one(".post-num-link")
        if num_el:
            num_text = num_el.get_text(strip=True)
            if not num_text.isdigit():
                return None
            number = int(num_text)
        else:
            raw_id = str(post_el.get("id", ""))
            if raw_id.startswith("res-") and raw_id[4:].isdigit():
                number = int(raw_id[4:])
            else:
                return None

        name_el = post_el.select_one(".post-name")
        date_el = post_el.select_one(".post-date")
        id_el = post_el.select_one(".post-id")
        body_el = post_el.select_one(".post-body")

        name = name_el.get_text(" ", strip=True) if name_el else "名無しのMuse"
        date = date_el.get_text(" ", strip=True) if date_el else ""
        if id_el:
            author_id = (id_el.get("data-id") or id_el.get_text(strip=True)).replace("ID:", "").strip()
        else:
            author_id = str(post_el.get("data-id", "")).strip()

        anchors: list[int] = []
        body = ""
        if body_el:
            for a_tag in body_el.select("a.anchor"):
                target = str(a_tag.get("data-target", "")).strip()
                if target.isdigit():
                    anchors.append(int(target))
            # <br>を改行に変換して素のテキストを復元
            body_copy = BeautifulSoup(str(body_el), "html.parser")
            for br in body_copy.find_all("br"):
                br.replace_with("\n")
            raw_text = body_copy.get_text()
            lines = [line.rstrip() for line in raw_text.splitlines()]
            # 先頭・末尾の空行をトリムし、3連続以上の空行を2行までに整形
            body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
            for m in ANCHOR_TEXT_RE.finditer(body):
                target_num = int(m.group(1))
                if target_num not in anchors and target_num != number:
                    anchors.append(target_num)

        return RawPost(
            number=number,
            name=name,
            date=date,
            author_id=author_id,
            body=body,
            anchors=anchors,
        )

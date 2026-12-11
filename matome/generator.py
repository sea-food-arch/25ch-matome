from __future__ import annotations

import html
import json
import re
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from config import BOARDS, PUBLIC_DIR, SITE_DIR, STATIC_DIR, TEMPLATES_DIR, Settings
from matome.models import MatomeArticle, MatomePost
from matome.ogp import generate_article_ogp, generate_default_ogp

ANCHOR_RE = re.compile(r"&gt;&gt;(\d+)")


def format_post_body_html(post: MatomePost) -> Markup:
    """レス本文をHTMLエスケープし、部分ハイライト・安価リンク・改行を綺麗に装飾する"""
    text = post.body

    # 部分ハイライト対象をプレースホルダーに退避してからHTMLエスケープする
    placeholders: list[tuple[str, str]] = []
    if post.inline_highlights:
        # 長いフレーズから優先置換して衝突を防ぐ
        sorted_hls = sorted(post.inline_highlights, key=lambda h: len(h.phrase), reverse=True)
        for idx, hl in enumerate(sorted_hls):
            if not hl.phrase or hl.phrase not in text:
                continue
            token = f"@@HL_TOKEN_{idx}@@"
            cls = f"hl-{hl.color}" + (" hl-bold" if hl.bold else "")
            escaped_phrase = html.escape(hl.phrase)
            rendered = f'<span class="{cls}">{escaped_phrase}</span>'
            text = text.replace(hl.phrase, token, 1)
            placeholders.append((token, rendered))

    escaped = html.escape(text)

    # プレースホルダーを戻す
    for token, rendered in placeholders:
        escaped = escaped.replace(html.escape(token), rendered)

    # >>12 などの安価をポップアップ対応リンクに変換
    def _anchor_repl(match: re.Match[str]) -> str:
        num = match.group(1)
        return (
            f'<a href="#res-{num}" class="res-anchor" data-target="{num}">'
            f"&gt;&gt;{num}</a>"
        )

    escaped = ANCHOR_RE.sub(_anchor_repl, escaped)
    escaped = escaped.replace("\n", "<br>")
    return Markup(escaped)


def format_display_date(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%Y/%m/%d %H:%M")
    except ValueError:
        return iso_str


def build_static_site(
    articles: list[MatomeArticle],
    settings: Settings,
    output_dir: Path = SITE_DIR,
) -> Path:
    """まとめ記事一覧から完全な静的HTMLサイトを site/ にビルドする"""
    output_dir.mkdir(parents=True, exist_ok=True)
    articles_out_dir = output_dir / "articles"
    assets_out_dir = output_dir / "assets"
    og_out_dir = assets_out_dir / "og"
    articles_out_dir.mkdir(parents=True, exist_ok=True)
    assets_out_dir.mkdir(parents=True, exist_ok=True)
    og_out_dir.mkdir(parents=True, exist_ok=True)

    # 静的アセットをコピー
    for asset_file in STATIC_DIR.glob("*"):
        if asset_file.is_file():
            shutil.copy2(asset_file, assets_out_dir / asset_file.name)

    # ルート直下配置用の静的ファイル (Search Console認証ファイル、favicon等) をコピー
    if PUBLIC_DIR.exists():
        for pub_item in PUBLIC_DIR.rglob("*"):
            if pub_item.is_file():
                rel = pub_item.relative_to(PUBLIC_DIR)
                dest = output_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(pub_item, dest)

    # デフォルト OGP 画像を生成
    generate_default_ogp(settings, assets_out_dir / "og-default.png")

    base_url = settings.site_base_url.rstrip("/")

    def _abs_url(rel_path: str) -> str:
        rel = rel_path.lstrip("/")
        return f"{base_url}/{rel}" if base_url else ""

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters["format_body"] = format_post_body_html
    env.filters["fmt_date"] = format_display_date

    # 集計メタデータ（板別件数、人気タグ、面白さランキング）
    board_counts = Counter(a.board_slug for a in articles)
    tag_counts = Counter(tag for a in articles for tag in a.tags)
    popular_tags = tag_counts.most_common(18)
    ranking_articles = sorted(
        articles,
        key=lambda a: (a.fun_score, a.momentum, a.original_post_count),
        reverse=True,
    )[:8]

    common_ctx = {
        "site_title": settings.site_title,
        "site_subtitle": settings.site_subtitle,
        "site_base_url": base_url,
        "boards": BOARDS,
        "board_counts": board_counts,
        "popular_tags": popular_tags,
        "ranking_articles": ranking_articles,
        "total_articles": len(articles),
        "built_at": datetime.now().strftime("%Y/%m/%d %H:%M"),
    }

    # 1. トップページ (index.html)
    index_tpl = env.get_template("index.html")
    featured = articles[0] if articles else None
    rest_articles = articles[1:] if len(articles) > 1 else []
    (output_dir / "index.html").write_text(
        index_tpl.render(
            **common_ctx,
            root_prefix=".",
            page_title=settings.site_title,
            meta_description=settings.site_subtitle,
            canonical_url=_abs_url(""),
            og_type="website",
            og_image_url=_abs_url("assets/og-default.png"),
            json_ld_json="",
            featured_article=featured,
            articles=articles,
            rest_articles=rest_articles,
        ),
        encoding="utf-8",
    )

    # 2. アーカイブページ (archive.html)
    archive_tpl = env.get_template("archive.html")
    (output_dir / "archive.html").write_text(
        archive_tpl.render(
            **common_ctx,
            root_prefix=".",
            page_title=f"全記事一覧 | {settings.site_title}",
            meta_description=f"{settings.site_title}の全まとめ記事アーカイブ一覧です。",
            canonical_url=_abs_url("archive.html"),
            og_type="website",
            og_image_url=_abs_url("assets/og-default.png"),
            json_ld_json="",
            articles=articles,
        ),
        encoding="utf-8",
    )

    # 3. 個別記事ページ (articles/<article_id>.html) & 記事OGP画像
    article_tpl = env.get_template("article.html")
    valid_filenames: set[str] = set()
    valid_og_names: set[str] = set()
    for idx, article in enumerate(articles):
        filename = f"{article.article_id}.html"
        valid_filenames.add(filename)

        og_filename = f"{article.article_id}.png"
        valid_og_names.add(og_filename)
        generate_article_ogp(article, settings, og_out_dir / og_filename)

        prev_article = articles[idx + 1] if idx + 1 < len(articles) else None
        next_article = articles[idx - 1] if idx - 1 >= 0 else None

        # 同板または他板のおすすめ関連記事
        same_board = [
            a for a in articles if a.article_id != article.article_id and a.board_slug == article.board_slug
        ]
        other_board = [
            a for a in articles if a.article_id != article.article_id and a.board_slug != article.board_slug
        ]
        related_articles = (same_board[:2] + other_board[:2])[:4]

        # 安価ポップアップ用のレス辞書（本文収録レス＋参照専用元レス）
        popup_map: dict[str, dict[str, object]] = {}
        for p in article.posts:
            popup_map[str(p.number)] = {
                "number": p.number,
                "name": p.name,
                "date": p.date,
                "author_id": p.author_id,
                "body": p.body,
                "is_op": p.is_op,
                "in_article": True,
            }
        for num, rp in article.referenced_posts.items():
            popup_map[str(num)] = {
                "number": rp.number,
                "name": rp.name,
                "date": rp.date,
                "author_id": rp.author_id,
                "body": rp.body,
                "is_op": False,
                "in_article": False,
            }

        article_canonical = _abs_url(f"articles/{filename}")
        article_og_img = _abs_url(f"assets/og/{og_filename}")
        article_desc = (article.lead or article.original_title)[:155]
        json_ld = {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": article.matome_title,
            "description": article_desc,
            "datePublished": article.created_at,
            "dateModified": article.created_at,
            "inLanguage": "ja",
            "keywords": ", ".join(article.tags),
            "publisher": {"@type": "Organization", "name": settings.site_title},
        }
        if article_canonical:
            json_ld["mainEntityOfPage"] = article_canonical
        if article_og_img:
            json_ld["image"] = [article_og_img]

        (articles_out_dir / filename).write_text(
            article_tpl.render(
                **common_ctx,
                root_prefix="..",
                page_title=f"{article.matome_title} | {settings.site_title}",
                meta_description=article_desc,
                canonical_url=article_canonical,
                og_type="article",
                og_image_url=article_og_img,
                json_ld_json=json.dumps(json_ld, ensure_ascii=False).replace("</", "<\\/"),
                article=article,
                prev_article=prev_article,
                next_article=next_article,
                related_articles=related_articles,
                popup_posts_json=json.dumps(popup_map, ensure_ascii=False).replace("</", "<\\/"),
            ),
            encoding="utf-8",
        )

    # 古い削除済み記事HTML・OGP画像があれば掃除
    for old_file in articles_out_dir.glob("*.html"):
        if old_file.name not in valid_filenames:
            old_file.unlink(missing_ok=True)
    for old_og in og_out_dir.glob("*.png"):
        if old_og.name not in valid_og_names:
            old_og.unlink(missing_ok=True)

    # 4. 記事インデックスJSON (feed/外部連携用)
    index_data = [
        {
            "article_id": a.article_id,
            "thread_id": a.thread_id,
            "matome_title": a.matome_title,
            "original_title": a.original_title,
            "board_slug": a.board_slug,
            "board_name": a.board_name,
            "category_tag": a.category_tag,
            "tags": a.tags,
            "fun_score": a.fun_score,
            "momentum": a.momentum,
            "original_post_count": a.original_post_count,
            "selected_post_count": len(a.posts),
            "created_at": a.created_at,
            "url": f"articles/{a.article_id}.html",
        }
        for a in articles
    ]
    (output_dir / "articles-index.json").write_text(
        json.dumps(index_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 5. RSS 2.0 フィード (feed.xml)
    _write_rss_feed(articles, settings, output_dir / "feed.xml")

    # 6. SEO用 sitemap.xml & robots.txt & .nojekyll (GitHub Pages高速化)
    _write_sitemap_and_robots(articles, settings, output_dir)
    (output_dir / ".nojekyll").write_text("", encoding="utf-8")

    return output_dir


def _write_sitemap_and_robots(
    articles: list[MatomeArticle],
    settings: Settings,
    output_dir: Path,
) -> None:
    base = settings.site_base_url.rstrip("/")
    today = datetime.now().strftime("%Y-%m-%d")

    if base:
        urls = [
            f"  <url><loc>{html.escape(base)}/</loc><lastmod>{today}</lastmod><priority>1.0</priority></url>",
            f"  <url><loc>{html.escape(base)}/archive.html</loc><lastmod>{today}</lastmod><priority>0.6</priority></url>",
        ]
        for a in articles:
            lastmod = a.created_at[:10] if len(a.created_at) >= 10 else today
            loc = f"{base}/articles/{a.article_id}.html"
            urls.append(
                f"  <url><loc>{html.escape(loc)}</loc><lastmod>{lastmod}</lastmod><priority>0.8</priority></url>"
            )
        sitemap = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(urls)
            + "\n</urlset>\n"
        )
        (output_dir / "sitemap.xml").write_text(sitemap, encoding="utf-8")
        robots = f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n"
    else:
        robots = "User-agent: *\nAllow: /\n"

    (output_dir / "robots.txt").write_text(robots, encoding="utf-8")


def _write_rss_feed(articles: list[MatomeArticle], settings: Settings, path: Path) -> None:
    base = settings.site_base_url or "https://example.local"
    items_xml: list[str] = []
    for a in articles[:25]:
        link = f"{base}/articles/{a.article_id}.html"
        desc = html.escape(a.lead or a.original_title)
        title = html.escape(a.matome_title)
        items_xml.append(
            f"    <item>\n"
            f"      <title>{title}</title>\n"
            f"      <link>{html.escape(link)}</link>\n"
            f"      <guid>{html.escape(a.article_id)}</guid>\n"
            f"      <description>{desc}</description>\n"
            f"    </item>"
        )

    rss = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0">\n'
        "  <channel>\n"
        f"    <title>{html.escape(settings.site_title)}</title>\n"
        f"    <link>{html.escape(base)}</link>\n"
        f"    <description>{html.escape(settings.site_subtitle)}</description>\n"
        f"    <language>ja</language>\n"
        + "\n".join(items_xml)
        + "\n  </channel>\n</rss>\n"
    )
    path.write_text(rss, encoding="utf-8")

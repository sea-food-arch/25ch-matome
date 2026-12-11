from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from config import BOARDS, SITE_DIR, get_settings
from matome.crawler import TwoPointFiveCrawler
from matome.editor import edit_thread_to_article
from matome.generator import build_static_site
from matome.ranker import select_diverse_candidates
from matome.storage import (
    get_existing_thread_ids,
    load_all_articles,
    load_raw_thread,
    save_article,
    save_raw_thread,
)

console = Console()


def cmd_discover(args: argparse.Namespace) -> None:
    """2.5chから面白い候補スレッドを探してランキング表示する"""
    settings = get_settings()
    crawler = TwoPointFiveCrawler(delay_seconds=settings.crawl_delay_seconds)
    boards = args.boards.split(",") if args.boards else list(BOARDS.keys())
    console.print(f"[cyan]25ch.jp から候補スレを取得中...[/cyan] (対象板: {', '.join(boards)})")

    summaries = crawler.fetch_multi_board_candidates(
        boards=boards,
        sort=args.sort,
        per_board_limit=20,
    )
    existing = set() if args.include_existing else get_existing_thread_ids()
    ranked = select_diverse_candidates(
        summaries,
        exclude_thread_ids=existing,
        count=args.limit,
        min_posts=args.min_posts,
    )

    table = Table(title=f"2.5ch 面白スレ候補 TOP {len(ranked)}")
    table.add_column("ID", style="cyan", justify="right")
    table.add_column("板", style="magenta")
    table.add_column("スコア", style="green", justify="right")
    table.add_column("レス", justify="right")
    table.add_column("勢い/日", justify="right")
    table.add_column("タイトル")

    for cand in ranked:
        s = cand.summary
        table.add_row(
            str(s.thread_id),
            s.board_name,
            f"{cand.score:.1f}",
            str(s.post_count),
            f"{s.momentum:,}",
            s.title,
        )
    console.print(table)


def cmd_generate(args: argparse.Namespace) -> None:
    """指定スレッドIDをまとめ記事化して保存し、サイトを再ビルドする"""
    settings = get_settings()
    provider = args.provider or settings.llm_provider
    crawler = TwoPointFiveCrawler(delay_seconds=settings.crawl_delay_seconds)

    for tid in args.thread_ids:
        raw = None if args.refresh else load_raw_thread(tid)
        if raw is None:
            console.print(f"[cyan]スレッド #{tid} を取得中...[/cyan]")
            raw = crawler.fetch_thread(tid)
            save_raw_thread(raw)
        else:
            console.print(f"[dim]スレッド #{tid} はキャッシュを使用 ({len(raw.posts)}レス)[/dim]")

        console.print(
            f"[yellow]まとめ編集中 ({provider}):[/yellow] {raw.title} ({len(raw.posts)}レス)"
        )
        article = edit_thread_to_article(raw, settings, provider_override=provider)
        path = save_article(article)
        console.print(
            f"[green]✓ 生成完了:[/green] {article.matome_title} "
            f"({len(article.posts)}レス厳選 / ★{article.fun_score}) -> {path.name}"
        )

    if not args.no_build:
        _do_build()


def cmd_run(args: argparse.Namespace) -> None:
    """巡回 → 面白スレ自動選定 → LLMまとめ生成 → 静的HTMLビルドを一括実行する"""
    settings = get_settings()
    provider = args.provider or settings.llm_provider
    count = args.count or settings.default_generate_count
    boards = args.boards.split(",") if args.boards else list(BOARDS.keys())

    console.print(
        f"[bold cyan]2.5ch 自動まとめパイプライン開始[/bold cyan] "
        f"(プロバイダ: {provider} / 生成目標: {count}本)"
    )
    if provider == "heuristic":
        console.print(
            "[yellow]※LLM APIキーが未設定のため統計フォールバックモードで実行します。"
            ".env に GEMINI_API_KEY または OPENAI_API_KEY を設定すると編集品質が大幅に向上します。[/yellow]"
        )

    crawler = TwoPointFiveCrawler(delay_seconds=settings.crawl_delay_seconds)
    summaries = crawler.fetch_multi_board_candidates(
        boards=boards,
        sort=args.sort,
        per_board_limit=20,
    )
    existing = get_existing_thread_ids()
    selected = select_diverse_candidates(
        summaries,
        exclude_thread_ids=existing,
        count=count,
        min_posts=args.min_posts,
    )

    if not selected:
        console.print("[yellow]新規にまとめられる候補スレッドが見つかりませんでした。[/yellow]")
        _do_build()
        return

    created = 0
    for idx, cand in enumerate(selected, start=1):
        s = cand.summary
        console.print(
            f"\n[{idx}/{len(selected)}] [cyan]#{s.thread_id}[/cyan] "
            f"({s.board_name} / {s.post_count}レス / 勢い{s.momentum}) {s.title}"
        )
        try:
            raw = crawler.fetch_thread(s.thread_id, summary_hint=s)
            save_raw_thread(raw)
            article = edit_thread_to_article(raw, settings, provider_override=provider)
            save_article(article)
            created += 1
            console.print(
                f"  [green]✓ まとめ完了:[/green] {article.matome_title} "
                f"({len(article.posts)}レス厳選 / ★{article.fun_score})"
            )
        except Exception as exc:
            console.print(f"  [red]✗ スキップ (#{s.thread_id}): {exc}[/red]")

    console.print(f"\n[bold green]新規記事 {created} 本を生成しました。[/bold green]")
    _do_build()


def cmd_build(_args: argparse.Namespace) -> None:
    """data/articles/*.json から静的HTMLサイト (site/) を再ビルドする"""
    _do_build()


def cmd_list(_args: argparse.Namespace) -> None:
    """生成済みのまとめ記事一覧を表示する"""
    articles = load_all_articles()
    table = Table(title=f"生成済みまとめ記事 ({len(articles)}件)")
    table.add_column("記事ID", style="cyan")
    table.add_column("板", style="magenta")
    table.add_column("★", justify="right", style="green")
    table.add_column("レス", justify="right")
    table.add_column("作成日時")
    table.add_column("まとめタイトル")

    for a in articles:
        table.add_row(
            a.article_id,
            a.board_name,
            str(a.fun_score),
            f"{len(a.posts)}/{a.original_post_count}",
            a.created_at[:16].replace("T", " "),
            a.matome_title,
        )
    console.print(table)


def _do_build() -> Path:
    settings = get_settings()
    articles = load_all_articles()
    out = build_static_site(articles, settings, SITE_DIR)
    console.print(
        f"[bold green]✓ 静的サイトをビルドしました ({len(articles)}記事):[/bold green] "
        f"{out / 'index.html'}"
    )
    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="25ch-matome",
        description="2.5ちゃんねる (25ch.jp) 自動まとめ＆静的サイトジェネレーター",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="巡回→選定→まとめ生成→静的サイトビルドを一括実行")
    p_run.add_argument("--count", type=int, default=0, help="新規生成する記事数")
    p_run.add_argument("--provider", choices=["gemini", "openai", "heuristic"], default=None)
    p_run.add_argument("--boards", type=str, default=None, help="対象板をカンマ区切りで指定 (例: guchi,vip,zatsudan)")
    p_run.add_argument("--sort", choices=["momentum", "posts", "updated"], default="momentum")
    p_run.add_argument("--min-posts", type=int, default=20, help="対象とする最小レス数")
    p_run.set_defaults(func=cmd_run)

    p_disc = sub.add_parser("discover", help="面白い候補スレッドをランキング表示（生成はしない）")
    p_disc.add_argument("--limit", type=int, default=15)
    p_disc.add_argument("--boards", type=str, default=None)
    p_disc.add_argument("--sort", choices=["momentum", "posts", "updated"], default="momentum")
    p_disc.add_argument("--min-posts", type=int, default=18)
    p_disc.add_argument("--include-existing", action="store_true")
    p_disc.set_defaults(func=cmd_discover)

    p_gen = sub.add_parser("generate", help="指定したスレッドIDを個別にまとめ記事化する")
    p_gen.add_argument("thread_ids", type=int, nargs="+", help="25ch.jpのスレッドID")
    p_gen.add_argument("--provider", choices=["gemini", "openai", "heuristic"], default=None)
    p_gen.add_argument("--refresh", action="store_true", help="キャッシュを使わず25ch.jpから再取得")
    p_gen.add_argument("--no-build", action="store_true", help="記事JSONだけ保存してHTMLビルドを省略")
    p_gen.set_defaults(func=cmd_generate)

    p_build = sub.add_parser("build", help="data/articles/*.json から静的HTMLサイトを再ビルド")
    p_build.set_defaults(func=cmd_build)

    p_list = sub.add_parser("list", help="生成済みのまとめ記事一覧を表示")
    p_list.set_defaults(func=cmd_list)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())

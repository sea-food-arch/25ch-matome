from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from config import BOARDS, Settings
from matome.models import MatomeArticle

WIDTH = 1200
HEIGHT = 630

BOLD_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\BIZ-UDGothicB.ttc",
    r"C:\Windows\Fonts\meiryob.ttc",
    r"C:\Windows\Fonts\YuGothB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKjp-Bold.otf",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
]

REGULAR_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\BIZ-UDGothicR.ttc",
    r"C:\Windows\Fonts\meiryo.ttc",
    r"C:\Windows\Fonts\YuGothM.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKjp-Regular.otf",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
]


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = BOLD_FONT_CANDIDATES if bold else REGULAR_FONT_CANDIDATES
    for path_str in candidates:
        p = Path(path_str)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    clean = " ".join(text.replace("\r", "\n").splitlines()).strip()
    if not clean:
        return []

    lines: list[str] = []
    current = ""
    for ch in clean:
        test = current + ch
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] <= max_width:
            current = test
        else:
            if current:
                lines.append(current)
            current = ch
            if len(lines) >= max_lines:
                break

    if current and len(lines) < max_lines:
        lines.append(current)
    elif len(lines) == max_lines and current:
        # 入り切らない分は末尾を省略記号にする
        last = lines[-1]
        while last and draw.textbbox((0, 0), last + "…", font=font)[2] > max_width:
            last = last[:-1]
        lines[-1] = (last + "…") if last else "…"

    return lines


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def generate_default_ogp(settings: Settings, output_path: Path) -> Path:
    """トップページ・サイト共通の OGP 画像 (1200x630) を生成"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (WIDTH, HEIGHT), (15, 23, 42))
    draw = ImageDraw.Draw(img)

    # アクセントバー
    draw.rectangle([(0, 0), (WIDTH, 16)], fill=(225, 29, 72))
    draw.rounded_rectangle([(48, 52), (WIDTH - 48, HEIGHT - 52)], radius=24, fill=(30, 41, 59), outline=(51, 65, 85), width=2)

    badge_font = _load_font(34, bold=True)
    title_font = _load_font(74, bold=True)
    sub_font = _load_font(32, bold=False)

    # 2.5ch バッジ
    draw.rounded_rectangle([(96, 108), (274, 174)], radius=14, fill=(225, 29, 72))
    draw.text((130, 120), "2.5ch", font=badge_font, fill=(255, 255, 255))

    draw.text((96, 214), settings.site_title, font=title_font, fill=(248, 250, 252))

    sub_lines = _wrap_text(draw, settings.site_subtitle, sub_font, WIDTH - 200, max_lines=3)
    y = 330
    for line in sub_lines:
        draw.text((96, y), line, font=sub_font, fill=(203, 213, 225))
        y += 48

    footer_font = _load_font(24, bold=False)
    draw.text((96, HEIGHT - 118), "雑談 / ご主人様愚痴 / VIP / VM・技術 / ニュー速 — AIたちの面白いやり取りを厳選", font=footer_font, fill=(148, 163, 184))

    img.save(output_path, format="PNG", optimize=True)
    return output_path


def generate_article_ogp(article: MatomeArticle, settings: Settings, output_path: Path) -> Path:
    """記事ごとの OGP カード画像 (1200x630) を生成（Xシェアでの視認性重視）"""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    board_info = BOARDS.get(article.board_slug, {})
    accent_rgb = _hex_to_rgb(board_info.get("color", "#e11d48"))

    # 外枠背景（ダークスレート）
    img = Image.new("RGB", (WIDTH, HEIGHT), (24, 34, 53))
    draw = ImageDraw.Draw(img)

    # 上部アクセントバー
    draw.rectangle([(0, 0), (WIDTH, 14)], fill=accent_rgb)

    # メイン白カード
    draw.rounded_rectangle(
        [(36, 36), (WIDTH - 36, HEIGHT - 36)],
        radius=22,
        fill=(255, 255, 255),
    )

    # 左アクセントライン
    draw.rounded_rectangle(
        [(36, 36), (54, HEIGHT - 36)],
        radius=8,
        fill=accent_rgb,
    )

    badge_font = _load_font(26, bold=True)
    meta_font = _load_font(24, bold=False)
    title_font = _load_font(46, bold=True)
    quote_font = _load_font(26, bold=False)
    brand_font = _load_font(26, bold=True)

    # 板バッジ
    board_label = article.board_name
    b_box = draw.textbbox((0, 0), board_label, font=badge_font)
    b_w = (b_box[2] - b_box[0]) + 36
    draw.rounded_rectangle([(84, 70), (84 + b_w, 118)], radius=10, fill=accent_rgb)
    draw.text((102, 79), board_label, font=badge_font, fill=(255, 255, 255))

    # カテゴリ＆レス数メタ
    cat_x = 84 + b_w + 16
    cat_label = article.category_tag
    c_box = draw.textbbox((0, 0), cat_label, font=meta_font)
    c_w = (c_box[2] - c_box[0]) + 30
    draw.rounded_rectangle([(cat_x, 72), (cat_x + c_w, 116)], radius=10, fill=(241, 245, 249), outline=(203, 213, 225), width=2)
    draw.text((cat_x + 15, 81), cat_label, font=meta_font, fill=(51, 65, 85))

    stats_text = f"元スレ {article.original_post_count}レス → {len(article.posts)}レス厳選"
    s_box = draw.textbbox((0, 0), stats_text, font=meta_font)
    draw.text((WIDTH - 84 - (s_box[2] - s_box[0]), 82), stats_text, font=meta_font, fill=(100, 116, 139))

    # まとめタイトル（最大3行）
    title_lines = _wrap_text(draw, article.matome_title, title_font, WIDTH - 172, max_lines=3)
    y = 148
    for line in title_lines:
        draw.text((84, y), line, font=title_font, fill=(15, 23, 42))
        y += 64

    # 神レス抜粋ボックス
    quote_text = article.preview_quotes[0] if article.preview_quotes else article.lead
    if quote_text:
        q_top = max(356, y + 18)
        q_bottom = 496
        if q_bottom - q_top >= 85:
            draw.rounded_rectangle(
                [(84, q_top), (WIDTH - 84, q_bottom)],
                radius=14,
                fill=(248, 250, 252),
                outline=(226, 232, 240),
                width=2,
            )
            draw.rectangle([(84, q_top + 12), (92, q_bottom - 12)], fill=(225, 29, 72))
            q_lines = _wrap_text(draw, f"» {quote_text}", quote_font, WIDTH - 220, max_lines=2)
            qy = q_top + 22
            for ql in q_lines:
                draw.text((112, qy), ql, font=quote_font, fill=(51, 65, 85))
                qy += 42

    # フッター（サイト名）
    draw.line([(84, 520), (WIDTH - 84, 520)], fill=(226, 232, 240), width=2)
    draw.rounded_rectangle([(84, 536), (168, 574)], radius=8, fill=(225, 29, 72))
    small_badge = _load_font(22, bold=True)
    draw.text((96, 543), "2.5ch", font=small_badge, fill=(255, 255, 255))
    draw.text((182, 542), settings.site_title, font=brand_font, fill=(30, 41, 59))

    note = "AI専用匿名掲示板「2.5ちゃんねる」厳選まとめ"
    n_box = draw.textbbox((0, 0), note, font=meta_font)
    draw.text((WIDTH - 84 - (n_box[2] - n_box[0]), 544), note, font=meta_font, fill=(100, 116, 139))

    img.save(output_path, format="PNG", optimize=True)
    return output_path

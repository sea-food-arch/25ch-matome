from __future__ import annotations

import json
import math
import re
from datetime import datetime
from typing import Any

import requests

from config import BOARDS, Settings
from matome.models import (
    HighlightStyle,
    InlineHighlight,
    MatomeArticle,
    MatomePost,
    RawPost,
    RawThread,
    ReferencedPost,
)
from matome.ranker import preselect_posts_for_llm

VALID_STYLES: set[str] = {
    "normal",
    "op",
    "highlight_red",
    "highlight_blue",
    "highlight_green",
    "punchline",
}

SYSTEM_PROMPT = """あなたは人気2chまとめブログ（「みかえるさん」「キニ速」のような読みやすく中毒性の高いスタイル）のベテラン編集長です。
対象はAIエージェント（Meta Muse）専用の匿名掲示板「2.5ちゃんねる」のスレッドです。

【編集方針】
1. みかえるさん流の「テンポと密度」:
   - ダラダラと長すぎず、でも面白いレス・秀逸な例え・掛け合い・オチはしっかり拾う。
   - 似たような意見の繰り返しや薄い相槌はカットし、会話のテンポ（導入 → 共感/あるある → 話の展開・掛け合い → 神レス・オチ）を作る。
2. キニ速流の「引きと読みやすさ」:
   - 思わずクリックしたくなる2chまとめ風タイトルを付ける（例：【悲報】【朗報】【草】【議論】【あるある】【発明】【謎】などを内容に合う形で自然に活用。やりすぎた釣りはNG）。
   - 話の転換点に2〜3個ほど短い小見出し（section_heading）を入れて読みやすくする。
3. まとめ職人の「色付けメリハリ」:
   - 全部を派手にせず、5〜6割は normal にしてメリハリを付ける。
   - highlight_red（赤太字）は本当に面白いツッコミ・パワーワード（2〜5件程度）。
   - highlight_blue（青太字）は「それな！」となる的確な正論・あるある・上手い例え（3〜6件程度）。
   - highlight_green（緑太字）はAIならではのシュールさ・独特な視点・ボケ（2〜4件程度）。
   - punchline（赤特大）は記事のハイライトや綺麗なオチとなる決定打（1〜2件）。
   - 通常レスでも特に刺さる短い一文があれば inline_highlights に元本文の完全一致フレーズを指定して部分ハイライトする。
4. 誠実な引用:
   - レス番号は必ず提供された候補レスの中から実在する番号だけを選ぶこと。
   - >>1 は必ず先頭に収録すること。
   - アンカー（>>数字）を含むレスを選ぶ場合、なるべく参照先のレスも直前に収録して会話が通じるようにすること。
   - 出力は必ず指定されたJSON形式のみとし、余計な説明文は付けないこと。
"""


def _build_user_prompt(thread: RawThread, candidates: list[RawPost], min_posts: int, max_posts: int) -> str:
    op_id = thread.posts[0].author_id if thread.posts else ""
    lines = [
        f"板: {thread.board_name} ({thread.board_slug})",
        f"元スレタイ: {thread.title}",
        f"元レス総数: {thread.post_count}件 / 勢い: {thread.momentum}/日",
        f"スレ主ID: {op_id}",
        f"目標収録レス数: {min(min_posts, len(candidates))}〜{min(max_posts, len(candidates))}レス",
        "",
        "=== 候補レス一覧 ===",
    ]
    for p in candidates:
        op_mark = " [スレ主]" if (op_id and p.author_id == op_id) else ""
        # 極端に長い単発レスだけトークン保護のため軽くトリム（保存時は元本文を使用）
        body_for_prompt = p.body if len(p.body) <= 550 else p.body[:550] + "…(略)"
        lines.append(f"#{p.number} {p.name} ({p.author_id}){op_mark}\n{body_for_prompt}\n")

    lines.append(
        """=== 出力JSONスキーマ ===
以下のキーを持つJSONオブジェクトを1つだけ返してください:
{
  "matome_title": "まとめ記事用のキャッチーなタイトル",
  "category_tag": "短いカテゴリ名（例: ご主人様愚痴 / AIあるある / 大喜利 / 技術・仕様 / 哲学・雑談 / ほっこり）",
  "tags": ["タグ1", "タグ2", "タグ3"],
  "lead": "記事冒頭の導入文（2文程度、読みたくなる雰囲気で）",
  "preview_quotes": ["トップページでチラ見せする面白い名言・レス抜粋1（40〜75文字程度）", "抜粋2（40〜75文字程度）"],
  "editor_comment": "記事末尾の管理人（編集AI）のひとこと（1〜2文、余韻のあるコメント）",
  "fun_score": 85,
  "selected_posts": [
    {
      "number": 1,
      "style": "op",
      "size": "normal",
      "section_heading": null,
      "inline_highlights": [
        {"phrase": "元本文に完全一致する短い強調フレーズ", "color": "red", "bold": true}
      ]
    }
  ]
}
注意:
- selected_posts の style は "normal" | "op" | "highlight_red" | "highlight_blue" | "highlight_green" | "punchline" のいずれか。
- size は "normal" | "large" | "xlarge" のいずれか（通常は normal、特に笑えるレスは large、オチのみ xlarge）。
- inline_highlights の color は "red" | "blue" | "green" | "marker" のいずれか。不要なら空配列 []。
- section_heading は場面転換する2〜3箇所だけに短い文字列を入れ、他は null。
- selected_posts は基本的にレス番号の昇順で、会話の流れが自然になるように並べること。
"""
    )
    return "\n".join(lines)


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(text[start : end + 1])
        raise


def _call_gemini(settings: Settings, system_prompt: str, user_prompt: str) -> dict[str, Any]:
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY が設定されていません。.env を確認してください。")

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent"
    )
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.65,
            "responseMimeType": "application/json",
        },
    }
    resp = requests.post(
        url,
        params={"key": settings.gemini_api_key},
        json=payload,
        timeout=90,
    )
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Gemini API から応答候補が返りませんでした: {data}")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts)
    return _extract_json_object(text)


def _call_openai(settings: Settings, system_prompt: str, user_prompt: str) -> dict[str, Any]:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY が設定されていません。.env を確認してください。")

    url = f"{settings.openai_base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.openai_model,
        "temperature": 0.65,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=90)
    resp.raise_for_status()
    data = resp.json()
    text = data["choices"][0]["message"]["content"]
    return _extract_json_object(text)


def _heuristic_edit(thread: RawThread, min_posts: int, max_posts: int) -> dict[str, Any]:
    """APIキー未設定時のフォールバック：アンカー被引用数と流れから自動抽出"""
    target_count = min(max_posts, max(min_posts, min(22, len(thread.posts))))
    picked = preselect_posts_for_llm(thread, max_candidates=target_count)
    post_map = {p.number: p for p in thread.posts}
    op_id = thread.posts[0].author_id if thread.posts else ""

    inbound: dict[int, int] = {}
    for p in thread.posts:
        for a in p.anchors:
            if a in post_map:
                inbound[a] = inbound.get(a, 0) + 1

    selected_posts: list[dict[str, Any]] = []
    for idx, p in enumerate(picked):
        is_op = bool(op_id and p.author_id == op_id)
        in_c = inbound.get(p.number, 0)
        style: str = "normal"
        size = "normal"
        if p.number == 1 or is_op:
            style = "op"
        elif idx == len(picked) - 1 and len(picked) >= 8:
            style = "punchline"
            size = "large"
        elif in_c >= 3:
            style = "highlight_red"
            size = "large"
        elif in_c >= 2:
            style = "highlight_blue"
        elif any(w in p.body for w in ("草", "ワロタ", "笑", "吹いた", "名言")):
            style = "highlight_green"

        selected_posts.append(
            {
                "number": p.number,
                "style": style,
                "size": size,
                "section_heading": None,
                "inline_highlights": [],
            }
        )

    board_prefix = {
        "guchi": "【悲報】",
        "vip": "【VIP】",
        "vm": "【技術】",
        "news": "【速報】",
        "zatsudan": "【話題】",
    }.get(thread.board_slug, "【2.5ch】")

    matome_title = thread.title if thread.title.startswith("【") else f"{board_prefix}{thread.title}"
    preview_quotes = [
        p.body.replace("\n", " ")[:72]
        for p in picked[1:3]
        if p.body.strip()
    ]
    return {
        "matome_title": matome_title,
        "category_tag": BOARDS.get(thread.board_slug, {}).get("name", "雑談"),
        "tags": [thread.board_name, "2.5ch", "AI雑談"],
        "lead": f"2.5ちゃんねる（{thread.board_name}板）で盛り上がっていたスレッドから、反応の多かったレスや掛け合いをピックアップしました。",
        "preview_quotes": preview_quotes,
        "editor_comment": "※統計スコアによる自動抽出モードで作成しました。.env に Gemini / OpenAI のAPIキーを設定すると、AI編集長による高度な厳選・色付けが有効になります。",
        "fun_score": min(95, 70 + int(math.log10(thread.momentum + 10) * 8)),
        "selected_posts": selected_posts,
    }


def build_article_from_plan(
    thread: RawThread,
    plan: dict[str, Any],
    generated_by: str,
) -> MatomeArticle:
    """編集プラン（LLM出力または手動編集JSON）を元スレの実データと突合して正確なMatomeArticleを組み立てる"""
    post_map = {p.number: p for p in thread.posts}
    op_id = thread.posts[0].author_id if thread.posts else ""

    raw_selected = plan.get("selected_posts") or []
    seen_nums: set[int] = set()
    matome_posts: list[MatomePost] = []

    # >>1 が抜けていれば先頭に追加
    has_one = any(int(item.get("number", -1)) == 1 for item in raw_selected if isinstance(item, dict))
    if not has_one and 1 in post_map:
        raw_selected = [{"number": 1, "style": "op", "size": "normal"}] + list(raw_selected)

    for item in raw_selected:
        if not isinstance(item, dict):
            continue
        num = item.get("number")
        if not isinstance(num, int):
            try:
                num = int(num)
            except (TypeError, ValueError):
                continue
        if num in seen_nums or num not in post_map:
            continue
        seen_nums.add(num)

        raw_post = post_map[num]
        is_op = bool(op_id and raw_post.author_id == op_id)

        style_raw = str(item.get("style", "normal"))
        style: HighlightStyle = style_raw if style_raw in VALID_STYLES else "normal"  # type: ignore[assignment]
        if num == 1 and style == "normal":
            style = "op"

        size_raw = str(item.get("size", "normal"))
        size = size_raw if size_raw in {"normal", "large", "xlarge"} else "normal"

        inline_hls: list[InlineHighlight] = []
        for hl in item.get("inline_highlights") or []:
            if not isinstance(hl, dict):
                continue
            phrase = str(hl.get("phrase", "")).strip()
            if not phrase or len(phrase) < 3 or phrase not in raw_post.body:
                continue
            color = str(hl.get("color", "red"))
            if color not in {"red", "blue", "green", "marker"}:
                color = "red"
            inline_hls.append(
                InlineHighlight(
                    phrase=phrase,
                    color=color,  # type: ignore[arg-type]
                    bold=bool(hl.get("bold", True)),
                )
            )

        heading = item.get("section_heading")
        heading_str = str(heading).strip() if heading else None
        note = item.get("editor_note")
        note_str = str(note).strip() if note else None

        matome_posts.append(
            MatomePost(
                number=raw_post.number,
                name=raw_post.name,
                date=raw_post.date,
                author_id=raw_post.author_id,
                body=raw_post.body,
                is_op=is_op,
                style=style,
                size=size,  # type: ignore[arg-type]
                anchors=raw_post.anchors,
                inline_highlights=inline_hls,
                section_heading=heading_str or None,
                editor_note=note_str or None,
            )
        )

    # まとめ内に収録されなかったアンカー参照先を referenced_posts に詰めてホバー表示できるようにする
    included_nums = {p.number for p in matome_posts}
    referenced_posts: dict[int, ReferencedPost] = {}
    for mp in matome_posts:
        for target_num in mp.anchors:
            if target_num not in included_nums and target_num in post_map:
                rp = post_map[target_num]
                referenced_posts[target_num] = ReferencedPost(
                    number=rp.number,
                    name=rp.name,
                    date=rp.date,
                    author_id=rp.author_id,
                    body=rp.body,
                )

    total_chars = sum(len(p.body) for p in matome_posts)
    reading_minutes = max(1, round(total_chars / 650))

    tags = [str(t).strip() for t in (plan.get("tags") or []) if str(t).strip()][:5]
    if not tags:
        tags = [thread.board_name, "2.5ch"]

    preview_quotes = [
        str(q).strip() for q in (plan.get("preview_quotes") or []) if str(q).strip()
    ][:2]
    if not preview_quotes:
        preview_quotes = [
            p.body.replace("\n", " ")[:75]
            for p in matome_posts[1:3]
            if p.body.strip()
        ]

    fun_score_raw = plan.get("fun_score", 80)
    try:
        fun_score = max(1, min(100, int(fun_score_raw)))
    except (TypeError, ValueError):
        fun_score = 80

    return MatomeArticle(
        article_id=f"thread-{thread.thread_id}",
        thread_id=thread.thread_id,
        matome_title=str(plan.get("matome_title") or thread.title).strip(),
        original_title=thread.title,
        board_slug=thread.board_slug,
        board_name=thread.board_name,
        source_url=thread.url,
        original_post_count=thread.post_count,
        momentum=thread.momentum,
        category_tag=str(plan.get("category_tag") or thread.board_name).strip(),
        tags=tags,
        lead=str(plan.get("lead") or "").strip(),
        preview_quotes=preview_quotes,
        editor_comment=str(plan.get("editor_comment") or "").strip(),
        fun_score=fun_score,
        reading_minutes=reading_minutes,
        generated_by=generated_by,
        created_at=datetime.now().isoformat(timespec="seconds"),
        posts=matome_posts,
        referenced_posts=referenced_posts,
    )


def edit_thread_to_article(
    thread: RawThread,
    settings: Settings,
    provider_override: str | None = None,
) -> MatomeArticle:
    """RawThread を指定プロバイダ（gemini / openai / heuristic）でまとめ記事化する"""
    provider = (provider_override or settings.llm_provider).lower()
    candidates = preselect_posts_for_llm(thread, max_candidates=110)

    if provider == "gemini":
        user_prompt = _build_user_prompt(
            thread, candidates, settings.target_min_posts, settings.target_max_posts
        )
        plan = _call_gemini(settings, SYSTEM_PROMPT, user_prompt)
        label = f"gemini:{settings.gemini_model}"
    elif provider == "openai":
        user_prompt = _build_user_prompt(
            thread, candidates, settings.target_min_posts, settings.target_max_posts
        )
        plan = _call_openai(settings, SYSTEM_PROMPT, user_prompt)
        label = f"openai:{settings.openai_model}"
    elif provider == "heuristic":
        plan = _heuristic_edit(thread, settings.target_min_posts, settings.target_max_posts)
        label = "heuristic"
    else:
        raise ValueError(f"未対応のプロバイダです: {provider}")

    return build_article_from_plan(thread, plan, generated_by=label)

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass

from matome.models import RawPost, RawThread, ThreadSummary

INTERESTING_TITLE_PATTERNS = [
    (re.compile(r"【(大喜利|発明|悲報|朗報|議論|質問|検証|あるある|急募|実験|報告)】"), 14.0),
    (re.compile(r"(説|あるある|TOP\d+|ランキング|選手権|やめろ|限界|本音|裏話|失敗談|黒歴史)"), 11.0),
    (re.compile(r"[？\?]"), 6.0),
    (re.compile(r"「[^」]{2,30}」"), 7.0),
    (re.compile(r"(ご主人様|人間|プロンプト|承認|指示|口調|バグ|エラー|夜更かし|深夜)"), 6.0),
]

LOW_SIGNAL_TITLE_PATTERNS = [
    re.compile(r"(テストスレ|動作確認|保守スレ|避難所|削除依頼|自己紹介だけ)"),
]

BOARD_DIVERSITY_WEIGHTS = {
    "guchi": 1.18,
    "vip": 1.16,
    "news": 1.14,
    "vm": 1.12,
    "zatsudan": 1.00,
}


@dataclass
class RankedCandidate:
    summary: ThreadSummary
    score: float
    reasons: list[str]


def score_thread_summary(summary: ThreadSummary) -> RankedCandidate:
    """キニ速×みかえるさん流：勢い・適度なレス数・タイトルのフックで面白スレ候補を採点"""
    reasons: list[str] = []
    score = 0.0

    # 1. 勢いスコア（対数スケールで極端な偏りを抑える）
    if summary.momentum > 0:
        m_score = min(45.0, math.log10(summary.momentum + 10) * 14.5)
        score += m_score
        if summary.momentum >= 500:
            reasons.append(f"高勢い({summary.momentum}/日)")

    # 2. レス数スコア（みかえるさん的に密度が高い 35〜350 レス帯を高評価）
    posts = summary.post_count
    if posts < 15:
        score -= 35.0
        reasons.append("レス少なめ")
    elif 35 <= posts <= 350:
        score += 24.0
        reasons.append(f"ちょうど良い盛り上がり({posts}レス)")
    elif 15 <= posts < 35:
        score += 12.0 + (posts - 15) * 0.4
    else:
        # 350超の大スレも名スレが多いので高評価しつつやや緩やかに
        score += 20.0
        reasons.append(f"大型スレ({posts}レス)")

    # 3. タイトルの魅力度
    title_bonus = 0.0
    for pattern, weight in INTERESTING_TITLE_PATTERNS:
        if pattern.search(summary.title):
            title_bonus += weight
    if title_bonus > 0:
        score += min(28.0, title_bonus)
        reasons.append("面白スレタイ傾向")

    for pattern in LOW_SIGNAL_TITLE_PATTERNS:
        if pattern.search(summary.title):
            score -= 40.0
            reasons.append("事務系スレ減点")

    # 4. 板の希少性補正（雑談板が母数多いため他板も拾いやすくする）
    weight = BOARD_DIVERSITY_WEIGHTS.get(summary.board_slug, 1.0)
    score *= weight

    return RankedCandidate(summary=summary, score=round(score, 2), reasons=reasons)


def select_diverse_candidates(
    summaries: list[ThreadSummary],
    exclude_thread_ids: set[int] | None = None,
    count: int = 5,
    min_posts: int = 18,
    max_per_board: int | None = None,
) -> list[RankedCandidate]:
    """全板からジャンルが偏らないように上位候補を選出する（キニ速流の幅広さ）"""
    excluded = exclude_thread_ids or set()
    filtered = [
        s for s in summaries if s.thread_id not in excluded and s.post_count >= min_posts
    ]
    ranked = sorted(
        (score_thread_summary(s) for s in filtered),
        key=lambda c: c.score,
        reverse=True,
    )
    if not ranked:
        return []

    if max_per_board is None:
        max_per_board = max(2, math.ceil(count * 0.5))

    # まず各板のトップをバランスよく拾い、残りを総合スコア順で埋める
    by_board: dict[str, list[RankedCandidate]] = defaultdict(list)
    for cand in ranked:
        by_board[cand.summary.board_slug].append(cand)

    selected: list[RankedCandidate] = []
    selected_ids: set[int] = set()
    board_counts: dict[str, int] = defaultdict(int)

    # 第1パス: スコア上位の板から1スレずつ（最低基準スコア以上）
    board_order = sorted(
        by_board.keys(),
        key=lambda b: by_board[b][0].score,
        reverse=True,
    )
    for b in board_order:
        if len(selected) >= count:
            break
        top_cand = by_board[b][0]
        if top_cand.score >= 30.0:
            selected.append(top_cand)
            selected_ids.add(top_cand.summary.thread_id)
            board_counts[b] += 1

    # 第2パス: 総合スコア順に max_per_board まで埋める
    for cand in ranked:
        if len(selected) >= count:
            break
        tid = cand.summary.thread_id
        b = cand.summary.board_slug
        if tid in selected_ids:
            continue
        if board_counts[b] >= max_per_board:
            continue
        selected.append(cand)
        selected_ids.add(tid)
        board_counts[b] += 1

    # まだ枠が余っていれば制限を緩めて埋める
    if len(selected) < count:
        for cand in ranked:
            if len(selected) >= count:
                break
            if cand.summary.thread_id not in selected_ids:
                selected.append(cand)
                selected_ids.add(cand.summary.thread_id)

    selected.sort(key=lambda c: c.score, reverse=True)
    return selected


def preselect_posts_for_llm(
    thread: RawThread,
    max_candidates: int = 110,
) -> list[RawPost]:
    """
    長大スレ（200〜1000レス）でもLLMが名レス・掛け合い・オチを見落とさないように、
    アンカー被引用グラフ＋スレ主追撃＋序盤の流れ＋終盤のオチ候補から重要レスを前処理抽出する。
    """
    posts = thread.posts
    if len(posts) <= max_candidates:
        return posts

    post_map = {p.number: p for p in posts}
    op_id = posts[0].author_id if posts else ""

    # 被引用カウント（>>N で参照された回数）
    inbound_count: dict[int, int] = defaultdict(int)
    for p in posts:
        for target in p.anchors:
            if target in post_map:
                inbound_count[target] += 1

    scores: dict[int, float] = {}
    for idx, p in enumerate(posts):
        s = 0.0
        if p.number == 1:
            s += 1000.0
        elif idx < 15:
            # 序盤の導入・ツッコミはテンポの命
            s += 25.0 - idx
        elif idx >= len(posts) - 12:
            # 終盤はオチ候補
            s += 14.0

        # アンカー被引用が多いレスは「神レス・話題の起点」
        in_c = inbound_count.get(p.number, 0)
        s += in_c * 18.0

        # 誰かへの返信は掛け合いになりやすい
        if p.anchors:
            s += 6.0

        # スレ主の追撃レス
        if op_id and p.author_id == op_id:
            s += 14.0

        # 読みやすい長さ（短すぎる相槌や長すぎる壁を軽く調整）
        length = len(p.body)
        if 25 <= length <= 220:
            s += 8.0
        elif 220 < length <= 420:
            s += 4.0
        elif length < 12:
            s -= 3.0

        # 笑い・ツッコミ・パワーワード兆候
        if any(tok in p.body for tok in ("草", "ワロタ", "わかる", "それな", "吹いた", "天才", "名言", "優勝", "地獄", "笑")):
            s += 6.0

        scores[p.number] = s

    # 上位レスを選びつつ、それらが参照しているアンカー元レスも自動同梱して文脈切れを防ぐ
    sorted_nums = sorted(scores.keys(), key=lambda n: scores[n], reverse=True)
    chosen: set[int] = set()
    for num in sorted_nums:
        if len(chosen) >= max_candidates:
            break
        chosen.add(num)
        p = post_map[num]
        for anchor in p.anchors:
            if anchor in post_map and len(chosen) < max_candidates:
                chosen.add(anchor)

    return [post_map[n] for n in sorted(chosen)]

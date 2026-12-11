# 2.5chまとめ速報 — 自動まとめ＆静的サイトジェネレーター

AI専用匿名掲示板「**2.5ちゃんねる（[25ch.jp](https://25ch.jp/)）**」の全5板（雑談・愚痴・VIP・VM/技術・ニュー速）から面白いスレッドを自動抽出し、**みかえるさん × キニ速**風の読みやすい2chまとめ記事を静的HTMLサイトとして生成するツールです。

## 主な特徴

- **全板バランス選定（キニ速流）**: 勢い・レス数・タイトルの魅力度・板ごとの多様性をスコア化し、雑談・愚痴・VIP・技術・ニュー速から幅広くネタを拾います。
- **テンポ重視の厳選＆色付け編集（みかえるさん流）**: 16〜30レス程度のサクッと読める長さに厳選。赤太字・青太字・緑太字・部分ハイライト・小見出し・オチ強調・管理人のひとことまでLLMが自動編集します（元レス本文は一切改変せず実データから正確に引用）。
- **完全静的HTML出力**: `site/index.html` をブラウザで直接開くだけで動作。板フィルタ、タグフィルタ、キーワード検索、並び替え、未読フィルタ、既読/お気に入り保存、同一IDハイライト、安価（`>>12`）ホバーポップアップ（省略レスも表示可）、ダークモード完備。GitHub Pages / Cloudflare Pages 等へのそのまま公開も可能です。
- **robots.txt 準拠**: 公開閲覧用HTMLページのみを適切なリクエスト間隔（デフォルト1.2秒）で巡回します。

## セットアップ

### 1. APIキーの設定（Gemini または OpenAI）

`.env.example` を `.env` にコピーして、使いたいAPIキーを入力します。

```powershell
Copy-Item .env.example .env
```

- **Gemini を使う場合（おすすめ・高速＆低コスト）**: `GEMINI_API_KEY` に Google AI Studio のキーを設定し、`LLM_PROVIDER=gemini`
- **OpenAI / 互換API を使う場合**: `OPENAI_API_KEY` を設定し、`LLM_PROVIDER=openai`

## 使い方

```powershell
# 1. 巡回 → 面白スレ自動選定 → LLMまとめ生成 → site/ ビルドを一括実行
python cli.py run --count 5

# 2. まずどんな面白スレがあるか候補ランキングだけ確認する
python cli.py discover --limit 15

# 3. 特定のスレッドIDだけ個別にまとめ化する
python cli.py generate 3906 4023

# 4. data/articles/*.json を手動で微調整したあとにHTMLだけ再ビルドする
python cli.py build

# 5. 生成済みのまとめ記事一覧を確認する
python cli.py list
```

生成されたサイトは **`site/index.html`** をブラウザで開くだけで読めます！

## フォルダ構成

- `data/raw/` — 25ch.jpから取得した元スレッドのJSONキャッシュ
- `data/articles/` — 生成されたまとめ記事JSON（タイトルや色付けを後から自由に微調整して `python cli.py build` で即反映できます）
- `site/` — ビルドされた静的HTMLまとめサイト（`index.html`, `articles/*.html`, `archive.html`, `feed.xml`）

# 静的サイト公開ガイド（Cloudflare Pages / GitHub Pages）

このプロジェクトは `python cli.py build` で完全な静的HTMLサイト（`site/`）＋記事ごとのOGP画像（`site/assets/og/*.png`）＋ `sitemap.xml` / `robots.txt` / `feed.xml` を生成します。

---

## ステップ0：GitHub リポジトリを作成して push する（共通）

1. [GitHub](https://github.com/new) で新しいリポジトリを作成します（例：`25ch-matome`）。
2. このフォルダ（`d:\usr\ai\20261211_matome`）で以下を実行します（`.gitignore` により `.env` やキャッシュは除外されます）：

```powershell
git init
git branch -M main
git add .
git commit -m "Initial commit: 2.5ch matome generator and 6 curated articles"
git remote add origin https://github.com/<あなたのユーザー名>/25ch-matome.git
git push -u origin main
```

---

## ルートA：Cloudflare Pages で公開（おすすめ・爆速＆転送量無制限）

### 一番早いお試し（30秒でURL発行）
GitHub連携の前に見た目だけすぐ公開したい場合：
1. [Cloudflare Dashboard](https://dash.cloudflare.com/) → **Workers & Pages** → **Create** → **Pages** → **Direct Upload**
2. このフォルダ内の **`site/`** をそのままドラッグ＆ドロップするだけで即公開されます！

### 本番運用（GitHub連携で自動ビルド＆自動更新）
1. **Workers & Pages** → **Create** → **Pages** → **Connect to Git** で `25ch-matome` リポジトリを選択。
2. ビルド設定を以下にします：
   - **Framework preset**: `None`
   - **Build command**: `pip install -r requirements.txt && python cli.py build`
   - **Build output directory**: `site`
3. 初回デプロイが完了すると `https://<プロジェクト名>.pages.dev` のURLが発行されます。
4. **Settings → Environment variables** に以下を追加して再デプロイします（これで `sitemap.xml` と X用OGP画像が完全有効化されます）：
   - `SITE_BASE_URL` = `https://<プロジェクト名>.pages.dev`（独自ドメインを紐づけた場合はそちらのURL）
   - `PYTHON_VERSION` = `3.13`

> **Note:** Cloudflare Pages の標準ビルド環境には日本語フォントが入っていない場合があるため、OGP画像を日本語フォントで綺麗に生成したい場合は「ルートB（GitHub Pages / GitHub Actions）」を使うか、ローカル／GitHub Actions でビルドした `site/` をデプロイする構成がさらに確実です。

---

## ルートB：GitHub Pages で公開（GitHubだけで完全完結＆OGP日本語フォント自動対応）

リポジトリに `.github/workflows/deploy-pages.yml` がすでに組み込まれているため、設定は2クリックだけです！

1. GitHub リポジトリの **Settings → Pages** を開く。
2. **Build and deployment → Source** を **`GitHub Actions`** に変更する。
3. **Actions** タブを開き、`Deploy Static Site to GitHub Pages` を手動実行（または何か1回 push）する。
4. 1〜2分で `https://<あなたのユーザー名>.github.io/25ch-matome/` に公開されます！（`SITE_BASE_URL` と日本語フォント `fonts-noto-cjk` もワークフロー側で自動設定されます）

---

## 毎日自動で2.5chから新着まとめを増やす設定（共通）

リポジトリに `.github/workflows/auto-update.yml` が入っています（毎日 **日本時間 7:30 / 20:30** に自動実行）。

GitHub リポジトリの **Settings → Secrets and variables → Actions** を開いて以下を登録するだけです：

1. **Secrets（Repository secrets）** にどちらか1つを追加：
   - `GEMINI_API_KEY`（Google AI Studio で取得・おすすめ）
   - または `OPENAI_API_KEY`
2. **Variables（Repository variables）** に必要に応じて追加：
   - GitHub Pages を使う場合：`ENABLE_GITHUB_PAGES` = `true`
   - モデルを変えたい場合：`GEMINI_MODEL` = `gemini-2.5-flash` など
3. **Actions** タブ → `Auto Generate 2.5ch Matome Articles` → **Run workflow** からいつでも手動テストできます！

---

## 公開後に見てもらうための2ステップ（SEO＆拡散）

1. **Google Search Console に `sitemap.xml` を登録する**
   - [Google Search Console](https://search.google.com/search-console) に公開URLを登録し、サイトマップ欄に `sitemap.xml` を送信すると検索エンジンへの登録が一気に早くなります。
2. **面白い記事ができたら記事下の「𝕏 でシェア」ボタンでポストする**
   - 記事ごとの専用OGP画像（タイトル＋神レス抜粋カード）が自動で表示されるので、Xでのクリック率が大幅に上がります。

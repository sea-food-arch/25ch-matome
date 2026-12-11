(function () {
  "use strict";

  const STORAGE_FAVS = "matome_favorites_v1";
  const STORAGE_READ = "matome_read_v1";
  const STORAGE_THEME = "matome_theme";

  function loadSet(key) {
    try {
      const raw = localStorage.getItem(key);
      return new Set(raw ? JSON.parse(raw) : []);
    } catch (_) {
      return new Set();
    }
  }

  function saveSet(key, set) {
    try {
      localStorage.setItem(key, JSON.stringify(Array.from(set)));
    } catch (_) {}
  }

  const favorites = loadSet(STORAGE_FAVS);
  const readSet = loadSet(STORAGE_READ);

  // ===== Theme Toggle =====
  const themeBtn = document.getElementById("theme-toggle");
  function syncThemeButton() {
    if (!themeBtn) return;
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    themeBtn.textContent = isDark ? "☀️" : "🌙";
  }
  syncThemeButton();
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const isDark = document.documentElement.getAttribute("data-theme") === "dark";
      if (isDark) {
        document.documentElement.removeAttribute("data-theme");
        localStorage.setItem(STORAGE_THEME, "light");
      } else {
        document.documentElement.setAttribute("data-theme", "dark");
        localStorage.setItem(STORAGE_THEME, "dark");
      }
      syncThemeButton();
    });
  }

  // ===== Favorites & Read State =====
  function syncFavoriteUI() {
    const countEl = document.getElementById("nav-fav-count");
    if (countEl) countEl.textContent = String(favorites.size);

    document.querySelectorAll("[data-fav-id]").forEach((btn) => {
      const id = btn.getAttribute("data-fav-id");
      const active = favorites.has(id);
      btn.classList.toggle("is-fav", active);
      if (btn.classList.contains("fav-btn-lg")) {
        btn.textContent = active ? "★ お気に入り済み" : "☆ お気に入り";
      } else {
        btn.textContent = active ? "★" : "☆";
      }
    });
  }

  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-fav-id]");
    if (!btn) return;
    e.preventDefault();
    const id = btn.getAttribute("data-fav-id");
    if (favorites.has(id)) {
      favorites.delete(id);
    } else {
      favorites.add(id);
    }
    saveSet(STORAGE_FAVS, favorites);
    syncFavoriteUI();
    applyFeedFilters();
  });

  // Mark current article as read
  const currentArticleEl = document.querySelector("[data-current-article]");
  if (currentArticleEl) {
    const aid = currentArticleEl.getAttribute("data-current-article");
    if (aid) {
      readSet.add(aid);
      saveSet(STORAGE_READ, readSet);
    }
  }

  // Mark read badges on feed
  document.querySelectorAll(".article-card").forEach((card) => {
    const aid = card.getAttribute("data-article-id");
    if (aid && readSet.has(aid)) {
      card.classList.add("is-read");
      const badge = card.querySelector(".read-badge");
      if (badge) badge.hidden = false;
    }
  });

  syncFavoriteUI();

  // ===== Feed Filtering, Sorting & Search =====
  const articleList = document.getElementById("article-list");
  const searchInput = document.getElementById("site-search");
  const searchClear = document.getElementById("search-clear");
  const sortSelect = document.getElementById("sort-select");
  const unreadOnly = document.getElementById("unread-only");
  const filterStatus = document.getElementById("filter-status");
  const filterStatusText = document.getElementById("filter-status-text");
  const filterReset = document.getElementById("filter-reset");
  const feedHeading = document.getElementById("feed-heading");
  const noMatchState = document.getElementById("no-match-state");

  let activeBoard = "all";
  let activeTag = "";
  let searchQuery = "";

  function parseHashFilters() {
    const hash = window.location.hash.replace(/^#/, "");
    if (!hash) return;
    const params = new URLSearchParams(hash);
    if (params.get("fav") === "1") {
      activeBoard = "favorites";
      activeTag = "";
    } else if (params.get("board")) {
      activeBoard = params.get("board");
      activeTag = "";
    } else if (params.get("tag")) {
      activeTag = params.get("tag");
      activeBoard = "all";
    }
  }

  function applyFeedFilters() {
    if (!articleList) return;
    const cards = Array.from(articleList.querySelectorAll(".article-card"));
    const onlyUnread = unreadOnly ? unreadOnly.checked : false;
    const q = searchQuery.trim().toLowerCase();

    let visibleCount = 0;
    cards.forEach((card) => {
      const aid = card.getAttribute("data-article-id");
      const board = card.getAttribute("data-board");
      const tags = (card.getAttribute("data-tags") || "").split(",").map((s) => s.trim());
      const haystack = card.getAttribute("data-search") || "";

      let ok = true;
      if (activeBoard === "favorites") {
        ok = favorites.has(aid);
      } else if (activeBoard !== "all") {
        ok = board === activeBoard;
      }
      if (ok && activeTag) {
        ok = tags.includes(activeTag);
      }
      if (ok && onlyUnread) {
        ok = !readSet.has(aid);
      }
      if (ok && q) {
        ok = q.split(/\s+/).every((word) => haystack.includes(word));
      }

      card.hidden = !ok;
      if (ok) visibleCount += 1;
    });

    // Sort visible cards
    if (sortSelect) {
      const mode = sortSelect.value;
      cards.sort((a, b) => {
        if (mode === "score") {
          return Number(b.dataset.score || 0) - Number(a.dataset.score || 0);
        }
        if (mode === "momentum") {
          return Number(b.dataset.momentum || 0) - Number(a.dataset.momentum || 0);
        }
        if (mode === "posts") {
          return Number(b.dataset.posts || 0) - Number(a.dataset.posts || 0);
        }
        return String(b.dataset.created || "").localeCompare(String(a.dataset.created || ""));
      });
      cards.forEach((c) => articleList.appendChild(c));
    }

    // Active nav highlight
    document.querySelectorAll("[data-board-filter]").forEach((pill) => {
      pill.classList.toggle("is-active", pill.getAttribute("data-board-filter") === activeBoard && !activeTag);
    });

    // Heading & filter status
    const hasFilter = activeBoard !== "all" || Boolean(activeTag) || Boolean(q) || onlyUnread;
    if (feedHeading) {
      if (activeBoard === "favorites") {
        feedHeading.textContent = `⭐ お気に入りまとめ (${visibleCount}件)`;
      } else if (activeTag) {
        feedHeading.textContent = `🏷️ #${activeTag} のまとめ (${visibleCount}件)`;
      } else if (activeBoard !== "all") {
        const activeNav = document.querySelector(`[data-board-filter="${activeBoard}"]`);
        const label = activeNav ? activeNav.textContent.replace(/\d+$/, "").trim() : activeBoard;
        feedHeading.textContent = `${label} のまとめ (${visibleCount}件)`;
      } else if (q) {
        feedHeading.textContent = `🔍 「${searchQuery}」の検索結果 (${visibleCount}件)`;
      } else {
        feedHeading.textContent = `新着まとめ記事 (${visibleCount}件)`;
      }
    }

    if (filterStatus && filterStatusText) {
      filterStatus.hidden = !hasFilter;
      filterStatusText.textContent = `${visibleCount}件を表示中`;
    }
    if (noMatchState) {
      noMatchState.hidden = visibleCount > 0;
    }
  }

  if (articleList) {
    parseHashFilters();
    applyFeedFilters();

    window.addEventListener("hashchange", () => {
      parseHashFilters();
      applyFeedFilters();
    });

    document.querySelectorAll("[data-board-filter]").forEach((pill) => {
      pill.addEventListener("click", (e) => {
        e.preventDefault();
        activeBoard = pill.getAttribute("data-board-filter") || "all";
        activeTag = "";
        if (activeBoard === "all") {
          history.replaceState(null, "", window.location.pathname);
        } else if (activeBoard === "favorites") {
          history.replaceState(null, "", "#fav=1");
        } else {
          history.replaceState(null, "", `#board=${activeBoard}`);
        }
        applyFeedFilters();
      });
    });

    document.querySelectorAll("[data-tag-filter]").forEach((chip) => {
      chip.addEventListener("click", (e) => {
        e.preventDefault();
        activeTag = chip.getAttribute("data-tag-filter") || "";
        activeBoard = "all";
        history.replaceState(null, "", `#tag=${encodeURIComponent(activeTag)}`);
        applyFeedFilters();
      });
    });

    if (sortSelect) sortSelect.addEventListener("change", applyFeedFilters);
    if (unreadOnly) unreadOnly.addEventListener("change", applyFeedFilters);
    if (filterReset) {
      filterReset.addEventListener("click", () => {
        activeBoard = "all";
        activeTag = "";
        searchQuery = "";
        if (searchInput) searchInput.value = "";
        if (searchClear) searchClear.hidden = true;
        if (unreadOnly) unreadOnly.checked = false;
        history.replaceState(null, "", window.location.pathname);
        applyFeedFilters();
      });
    }
  }

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      searchQuery = searchInput.value;
      if (searchClear) searchClear.hidden = !searchQuery;
      if (articleList) {
        applyFeedFilters();
      }
    });
    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !articleList && searchInput.value.trim()) {
        // 記事ページから検索した場合はトップへ遷移
        const homeLink = document.querySelector(".brand");
        if (homeLink) window.location.href = homeLink.getAttribute("href");
      }
    });
  }
  if (searchClear && searchInput) {
    searchClear.addEventListener("click", () => {
      searchInput.value = "";
      searchQuery = "";
      searchClear.hidden = true;
      applyFeedFilters();
    });
  }

  // ===== Same-ID Highlight (Article Page) =====
  let activeAuthorId = null;
  document.addEventListener("click", (e) => {
    const idEl = e.target.closest(".res-id");
    if (!idEl) return;
    const item = idEl.closest(".res-item");
    if (!item) return;
    const authorId = item.getAttribute("data-author-id");
    activeAuthorId = activeAuthorId === authorId ? null : authorId;
    document.querySelectorAll(".res-item").forEach((el) => {
      el.classList.toggle(
        "id-highlighted",
        Boolean(activeAuthorId) && el.getAttribute("data-author-id") === activeAuthorId
      );
    });
  });

  // ===== Anchor Hover / Tap Popup =====
  const popupEl = document.getElementById("anchor-popup");
  const popupDataEl = document.getElementById("popup-posts-data");
  let popupPosts = {};
  if (popupDataEl) {
    try {
      popupPosts = JSON.parse(popupDataEl.textContent || "{}");
    } catch (_) {}
  }

  function showPopup(anchorEl, event) {
    if (!popupEl) return;
    const targetNum = anchorEl.getAttribute("data-target");
    const post = popupPosts[targetNum];
    if (!post) return;

    const noteHtml = post.in_article
      ? ""
      : '<span class="anchor-popup-note">※元スレからの参照レス</span>';

    popupEl.innerHTML =
      `<div class="anchor-popup-head">` +
      `<strong>${post.number}:</strong> ` +
      `<span>${escapeHtml(post.name)}</span> ` +
      `<span>${escapeHtml(post.date)}</span> ` +
      `<span>ID:${escapeHtml(post.author_id)}</span>` +
      noteHtml +
      `</div>` +
      `<div class="anchor-popup-body">${escapeHtml(post.body)}</div>`;

    popupEl.hidden = false;
    positionPopup(event);
  }

  function positionPopup(event) {
    if (!popupEl || popupEl.hidden) return;
    const pad = 14;
    const w = popupEl.offsetWidth;
    const h = popupEl.offsetHeight;
    let x = event.clientX + pad;
    let y = event.clientY + pad;
    if (x + w > window.innerWidth - 10) {
      x = Math.max(10, window.innerWidth - w - 10);
    }
    if (y + h > window.innerHeight - 10) {
      y = Math.max(10, event.clientY - h - pad);
    }
    popupEl.style.left = `${x}px`;
    popupEl.style.top = `${y}px`;
  }

  function hidePopup() {
    if (popupEl) popupEl.hidden = true;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  document.addEventListener("mouseover", (e) => {
    const anchor = e.target.closest(".res-anchor");
    if (anchor) showPopup(anchor, e);
  });
  document.addEventListener("mousemove", (e) => {
    if (popupEl && !popupEl.hidden) positionPopup(e);
  });
  document.addEventListener("mouseout", (e) => {
    if (e.target.closest(".res-anchor")) hidePopup();
  });

  // ===== X Share Button =====
  const xShareBtn = document.getElementById("x-share-btn");
  if (xShareBtn) {
    xShareBtn.addEventListener("click", () => {
      const title = xShareBtn.getAttribute("data-share-title") || document.title;
      const url = window.location.href;
      const text = `${title}\n#25ch #25chまとめ`;
      const shareUrl = `https://x.com/intent/tweet?text=${encodeURIComponent(text)}&url=${encodeURIComponent(url)}`;
      window.open(shareUrl, "_blank", "noopener,noreferrer");
    });
  }
})();

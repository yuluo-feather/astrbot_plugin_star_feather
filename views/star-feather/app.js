// 星羽塔罗 · 月相秘典：Dashboard iframe 里的交互式只读视图。
// 数据访问在 feathers/api.js，DOM 工具在 feathers/dom.js；这里只放页面功能与装配。
import { $, el, showToast } from "./feathers/dom.js";
import {
  apiGet, apiPost, connect, connectionState, connectionTitle,
  onConnectionChange,
} from "./feathers/api.js";
import { init as initBackground, start as startBackground } from "./feathers/background/index.js";
import { calculateMoonPhase } from "./feathers/moon-phase.mjs";
import { trap } from "./feathers/focus.js";
import {
  thumbURL, ensureCardBack, getCardBackURL, loadThumb, makeThumb,
} from "./feathers/card-images.js";
import { initGrimoireIntro, replayGrimoireIntro } from "./feathers/grimoire-intro.js";
import { initRippleFeedback, emitRipple } from "./feathers/ripple.js";
import { buildSpiritWhisper, getPersonaMeta, SPIRIT_AVATAR_URL } from "./feathers/spirit.js";

const state = {
  items: [], selected: null, cards: [], spreads: [], reversed: false, suitFilter: "all", cardSearch: "",
  overview: null, cardDetail: null, detailUpright: true,
  preview: null, aiEnabled: true, activePersona: "random",
  listIndexedTotal: 0, listShown: 0, listTruncated: false,
  detailUid: "", cardsLoaded: false, spreadsLoaded: false,
  fetchedAt: { overview: 0, daily: 0, detail: 0, cards: 0, spreads: 0 },
  errors: {
    overview: false, list: false, detail: false,
    cards: false, spreads: false, preview: false,
  },
};
let detailSeq = 0;
let refreshSeq = 0;
let dataEpoch = 0;
let cardsRequest = null;
let spreadsRequest = null;
let lightboxTarget = null;
let modalReturnFocus = null;
let lightboxReturnFocus = null;
let modalTrap = null;
let lightboxTrap = null;
let scrollLocked = false;

const SUIT_NAMES = {
  major: "大阿卡纳", wands: "权杖", cups: "圣杯", swords: "宝剑", pentacles: "星币",
};
const SUBTITLE_DEFAULT = "STAR FEATHER · TAROT ATELIER";
const TABS = new Set(["daily", "cards", "spreads", "preview"]);
const TABS_ORDER = ["daily", "cards", "spreads", "preview"];
let currentTab = "daily";

function formatTime(ts) {
  if (!ts) return "—";
  const date = new Date(ts);
  return `${String(date.getHours()).padStart(2, "0")}:`
    + `${String(date.getMinutes()).padStart(2, "0")}`;
}

function formatDay(value) {
  if (!value || value.length !== 8) return value || "";
  return `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6)}`;
}

function renderFreshness() {
  const day = state.overview && state.overview.date
    ? formatDay(state.overview.date) : "";
  const parts = [];
  if (day) parts.push(`数据 ${day}`);
  parts.push(`概览 ${formatTime(state.fetchedAt.overview)}`);
  parts.push(`列表 ${formatTime(state.fetchedAt.daily)}`);
  for (const [key, label] of [["detail", "详情"], ["cards", "牌面"], ["spreads", "牌阵"]]) {
    if (state.fetchedAt[key]) parts.push(`${label} ${formatTime(state.fetchedAt[key])}`);
  }
  $("freshness").textContent = parts.join(" · ");
}

function setError(key, message, retry) {
  const strip = $(`error-${key}`);
  if (!strip) return;
  state.errors[key] = Boolean(message);
  strip.classList.toggle("hidden", !message);
  strip.querySelector(".error-text").textContent = message || "";
  const button = strip.querySelector(".error-retry");
  button.onclick = retry || null;
  button.disabled = !retry;
}

function clearError(key) {
  setError(key, "", null);
}

function delayedPlaceholder(box, build, isCurrent = () => true, ms = 150) {
  const timer = setTimeout(() => {
    if (isCurrent()) box.replaceChildren(build());
  }, ms);
  return () => clearTimeout(timer);
}

// ---- 今日月相：按太阳与月球视黄经差计算，按访问者本地日期展示 ----
let moonMidnightTimer = 0;

function renderMoonPhase() {
  const moon = document.querySelector(".hero-moon");
  const paths = document.querySelectorAll(
    ".moon-illumination-path, .moon-lit-clip-path, .moon-rim-path",
  );
  const phaseName = $("moon-phase-name");
  const illumination = $("moon-illumination");
  const dateLabel = $("moon-phase-date");
  if (!moon || !paths.length || !phaseName || !illumination || !dateLabel) return;

  const now = new Date();
  const phase = calculateMoonPhase(now);
  const percent = phase.illuminationPercent;
  for (const path of paths) path.setAttribute("d", phase.path);
  moon.style.setProperty("--moon-glow", `${(18 + phase.illumination * 42).toFixed(2)}px`);
  moon.style.setProperty("--moon-aura-opacity", (0.34 + phase.illumination * 0.54).toFixed(2));
  moon.dataset.phase = phase.key;
  moon.dataset.waxing = String(phase.waxing);
  moon.setAttribute(
    "aria-label",
    `今日月相：${phase.name}，月面照明约 ${percent.toFixed(1)}%`,
  );
  moon.title = "按本地当前时间计算；月相由日月视黄经差判定，照明率为几何估算；月面方向采用北半球视角。";
  phaseName.textContent = phase.name;
  illumination.textContent = `照明约 ${percent.toFixed(1)}%`;
  dateLabel.textContent = `本地日期 · ${new Intl.DateTimeFormat("zh-CN", {
    year: "numeric", month: "long", day: "numeric",
  }).format(now)}`;

  window.clearTimeout(moonMidnightTimer);
  const nextMidnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 0, 0, 3);
  moonMidnightTimer = window.setTimeout(renderMoonPhase, Math.max(1000, nextMidnight - now));
}

// ---- 概览 ----
const SEND_MODES = { forward: "合并转发", plain: "图文", text_only: "纯文字" };
// 人设取值见 core/settings.py 的 PERSONA_VALUES，这里只负责显示成中文
const PERSONA_NAMES = {
  off: "中立", tsundere: "傲娇", gentle: "温柔", mystic: "神秘", random: "随机",
};

function renderStats(data) {
  const box = $("stats");
  box.replaceChildren();
  const settings = data.settings || {};
  const cards = [
    ["今日用户", data.users],
    ["主题解读", data.topics],
    ["牌灵低语", data.with_spirit],
  ];
  const strip = [
    ["缓存过期", data.stale, data.stale > 0 ? "warn" : ""],
    ["AI", settings.enable_ai ? "开" : "关"],
    ["结构校验", settings.structure_check],
    ["发送", SEND_MODES[settings.send_mode] || settings.send_mode],
  ];
  const cardBox = el("div", "stat-cards");
  for (const [label, value] of cards) {
    const card = el("div", "stat-card");
    card.append(el("span", "stat-label", label), el("strong", "stat-value", String(value)));
    cardBox.append(card);
  }
  box.append(cardBox);

  const elements = data.elements || {};
  const elemMeta = [
    ["major", "大阿卡纳", "elem-major"],
    ["wands", "火·权杖", "elem-wands"],
    ["cups", "水·圣杯", "elem-cups"],
    ["swords", "风·宝剑", "elem-swords"],
    ["pentacles", "土·星币", "elem-pentacles"],
  ];
  const elemTotal = elemMeta.reduce((acc, [k]) => acc + Number(elements[k] || 0), 0);
  if (elemTotal > 0) {
    const elemWrap = el("div", "element-weather");
    elemWrap.append(el("span", "element-weather-label", "今日星象气象"));
    const bar = el("div", "element-bar");
    const legend = el("div", "element-legend");
    for (const [k, label, cls] of elemMeta) {
      const count = Number(elements[k] || 0);
      if (count <= 0) continue;
      const pct = Math.max(4, Math.round((count / elemTotal) * 100));
      const seg = el("span", `element-seg ${cls}`);
      seg.style.width = `${pct}%`;
      seg.title = `${label}：${count} 张（${pct}%）`;
      bar.append(seg);
      const item = el("span", `element-item ${cls}`);
      item.append(el("i", "element-dot"), document.createTextNode(`${label} ${count}`));
      legend.append(item);
    }
    elemWrap.append(bar, legend);
    box.append(elemWrap);
  }

  const stripBox = $("status-strip");
  if (stripBox) {
    stripBox.replaceChildren();
    for (const [label, value, cls] of strip) {
      const item = el("span", `stat-item ${cls || ""}`);
      item.append(el("span", "stat-label", label), el("strong", "stat-value", String(value)));
      stripBox.append(item);
    }
  }
  applyPersonaCopy(settings.persona || "random");
}

// ---- 今日牌运 ----
function renderDailyList() {
  const list = $("daily-list");
  list.replaceChildren();
  const note = $("daily-note");
  if (state.listTruncated) {
    note.textContent = `当前索引覆盖 ${state.listIndexedTotal} 位用户，`
      + `页面显示最近 ${state.listShown} 位`;
    note.classList.remove("hidden");
  } else {
    note.textContent = "";
    note.classList.add("hidden");
  }
  if (!state.items.length) {
    const empty = el("div", "spirit-empty-state");
    const img = document.createElement("img");
    img.src = SPIRIT_AVATAR_URL;
    img.alt = "牌灵本羽";
    img.width = 56;
    img.height = 56;
    img.loading = "lazy";
    empty.append(img, el("p", "", "今天还没有牌运记录。在聊天里抽一签，本羽会替你记在这里。"));
    list.append(empty);
    return;
  }
  for (const item of state.items) {
    const button = el("button", "user" + (item.uid === state.selected ? " active" : ""));
    button.type = "button";
    button.append(makeThumb(item.card_id, item.upright, 84, item.card_cn));

    const body = el("div", "user-body");
    const top = el("div", "user-top");
    top.append(el("strong", "user-card", item.card_cn));
    top.append(el("span", "tag " + (item.upright ? "up" : "rev"),
                  item.upright ? "正位" : "逆位"));
    if (item.stale) top.append(el("span", "tag stale", "缓存过期"));
    body.append(top);
    body.append(el("span", "user-uid", item.uid));
    body.append(el("span", "user-spirit", item.spirit || "（今天还没有牌灵的话）"));
    body.append(el("span", "user-meta", `${item.topics} 个主题解读`));
    button.append(body);

    button.addEventListener("click", () => openDaily(item.uid));
    list.append(button);
  }
}

async function openDaily(uid, { preserve = false } = {}) {
  const seq = ++detailSeq;
  const box = $("daily-detail");
  const previousUid = state.detailUid;
  const sameDetail = previousUid === uid
    && Boolean(box.querySelector(".detail-head"));
  state.selected = uid;
  renderDailyList();
  clearError("detail");
  let cancelSkeleton = () => {};
  if (!preserve || !sameDetail) {
    box.replaceChildren();
    cancelSkeleton = delayedPlaceholder(
      box, detailSkeleton,
      () => seq === detailSeq && state.selected === uid);
  }
  try {
    const data = await apiGet("daily/detail", { uid });
    if (seq !== detailSeq || state.selected !== uid) return;
    if (!data) throw new Error("没有这条记录");
    state.detailUid = uid;
    state.fetchedAt.detail = Date.now();
    renderFreshness();
    renderDetail(data);
  } catch (error) {
    if (seq !== detailSeq || state.selected !== uid) return;
    const message = error.message || "读取失败";
    if (preserve && sameDetail) {
      setError("detail", `刷新失败：${message}`,
               () => openDaily(uid, { preserve: true }));
    } else {
      state.detailUid = "";
      const text = previousUid && previousUid !== uid
        ? `该用户读取失败：${message}` : message;
      box.replaceChildren(el("p", "empty", text));
      setError("detail", text, () => openDaily(uid));
    }
  } finally {
    cancelSkeleton();
  }
}

function detailSkeleton() {
  const wrap = el("div", "detail-loading");
  const head = el("div", "detail-head");
  head.append(el("div", "detail-card skeleton-card"));
  const info = el("div", "detail-info");
  info.append(el("div", "skeleton-line wide"));
  info.append(el("div", "skeleton-line"));
  info.append(el("div", "skeleton-line short"));
  head.append(info);
  wrap.append(head);
  for (const cls of ["wide", "", "short"]) {
    wrap.append(el("div", `skeleton-line ${cls}`.trim()));
  }
  return wrap;
}

function renderDetail(data) {
  const box = $("daily-detail");
  box.replaceChildren();

  const head = el("div", "detail-head");
  const figure = el("div", "detail-card");
  figure.append(makeThumb(data.card.id, data.upright, 220, data.card.cn));
  head.append(figure);

  const info = el("div", "detail-info");
  const titleRow = el("div", "detail-title");
  titleRow.append(el("h2", "", data.card.cn));
  titleRow.append(el("span", "tag " + (data.upright ? "up" : "rev"),
                     data.upright ? "正位" : "逆位"));
  if (data.stale) titleRow.append(el("span", "tag stale", "缓存过期"));
  info.append(titleRow);
  info.append(el("p", "detail-uid", data.uid));
  info.append(el("p", "detail-meta",
                 `日期 ${data.date} · 人设 ${PERSONA_NAMES[data.persona] || data.persona || "默认"}`));
  if (data.spirit) {
    info.append(buildSpiritWhisper(data.spirit, data.persona || state.activePersona));
  }
  head.append(info);
  box.append(head);

  if (!data.topics.length) {
    box.append(el("p", "empty", "今天还没有生成解读。"));
    return;
  }
  for (const topic of data.topics) {
    const section = el("section", "topic");
    section.append(el("h3", "topic-title", topic.topic));
    section.append(el("p", "topic-text", topic.text || topic.summary || "（空解读）"));
    box.append(section);
  }
}

// ---- 牌面预览 ----
async function loadCards({ force = false } = {}) {
  const epoch = dataEpoch;
  if (state.cardsLoaded && !force) {
    renderSuitFilter();
    renderCards();
    return;
  }
  const box = $("card-grid");
  const cancel = state.cards.length ? () => {} : delayedPlaceholder(
    box, () => el("p", "empty loading", "牌面加载中…"),
    () => epoch === dataEpoch);
  let request = null;
  try {
    if (!cardsRequest || cardsRequest.epoch !== dataEpoch) {
      const requestEpoch = dataEpoch;
      cardsRequest = {
        epoch: requestEpoch,
        promise: apiGet("cards").then((data) => data.items || []),
      };
    }
    request = cardsRequest;
    const items = await request.promise;
    if (request.epoch !== dataEpoch) return;
    state.cards = items;
    state.cardsLoaded = true;
    state.fetchedAt.cards = Date.now();
    renderFreshness();
    clearError("cards");
    renderSuitFilter();
    renderCards();
  } catch (error) {
    if (epoch !== dataEpoch) return;
    const message = error.message || "读取失败";
    if (!state.cards.length) {
      box.replaceChildren(el("p", "empty", "牌面加载失败"));
    }
    setError("cards", `牌面加载失败：${message}`,
             () => loadCards({ force: true }));
  } finally {
    cancel();
    if (cardsRequest === request) cardsRequest = null;
  }
}

function renderSuitFilter() {
  const box = $("suit-filter");
  box.replaceChildren();
  const filters = [["all", "全部牌面"], ...Object.entries(SUIT_NAMES)];
  for (const [key, label] of filters) {
    const count = key === "all" ? state.cards.length
      : state.cards.filter((card) => card.suit === key).length;
    const button = el("button", "suit-chip" + (state.suitFilter === key ? " active" : ""));
    button.type = "button";
    button.dataset.suit = key;
    button.setAttribute("aria-pressed", state.suitFilter === key ? "true" : "false");
    button.append(el("span", "suit-chip-label", label), el("small", "suit-chip-count", String(count)));
    button.addEventListener("click", () => {
      state.suitFilter = key;
      renderCards();
    });
    box.append(button);
  }
}

function renderCards() {
  if (!state.cardsLoaded) return;
  const grid = $("card-grid");
  grid.replaceChildren();
  for (const button of $("suit-filter").querySelectorAll(".suit-chip")) {
    const active = button.dataset.suit === state.suitFilter;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active ? "true" : "false");
  }
  if (state.cardsLoaded && !state.cards.length) {
    grid.append(el("p", "empty", "没有可显示的牌面。"));
    $("cards-count").textContent = "0 张牌";
    return;
  }
  const query = state.cardSearch.trim().toLocaleLowerCase();
  const filtered = state.cards.filter((card) => {
    if (state.suitFilter !== "all" && card.suit !== state.suitFilter) return false;
    if (!query) return true;
    const searchable = [card.cn, card.en, card.id, card.theme, card.up_core,
      card.down_core, ...(card.up_keywords || []), ...(card.down_keywords || [])]
      .join(" ").toLocaleLowerCase();
    return searchable.includes(query);
  });
  $("cards-count").textContent = `显示 ${filtered.length} / ${state.cards.length} 张`;
  if (!filtered.length) {
    const empty = el("div", "cards-empty");
    empty.append(el("span", "cards-empty-mark", "☾"),
      el("strong", "", "没有找到这张牌"),
      el("p", "", "试试牌名、花色、主题词，或换一个筛选条件。"));
    const reset = el("button", "ghost", "清除筛选");
    reset.type = "button";
    reset.addEventListener("click", () => {
      state.cardSearch = "";
      state.suitFilter = "all";
      $("card-search").value = "";
      renderSuitFilter();
      renderCards();
    });
    empty.append(reset);
    grid.append(empty);
    return;
  }
  for (const card of filtered) {
    const cell = el("button", "card-cell");
    cell.type = "button";
    cell.setAttribute("aria-label", `查看${card.cn}：${card.theme || "牌义详情"}`);
    cell.dataset.suit = card.suit || "unknown";
    cell.style.setProperty("--card-stagger", `${Math.min(grid.children.length, 14) * 32}ms`);
    const figure = el("div", "card-figure");
    figure.append(makeThumb(card.id, !state.reversed, 170, card.cn));
    const number = card.suit === "major" ? String(card.num).padStart(2, "0")
      : `${SUIT_NAMES[card.suit] || ""} · ${card.num}`;
    const marker = el("span", "card-index", number);
    cell.append(marker, figure, el("span", "card-name", card.cn));
    if (card.en) cell.append(el("span", "card-en", card.en));
    if (card.theme) cell.append(el("span", "card-theme", card.theme));
    const excerpt = state.reversed ? card.down_core : card.up_core;
    if (excerpt) cell.append(el("span", "card-core-preview", excerpt));
    const keywords = state.reversed ? card.down_keywords : card.up_keywords;
    if (Array.isArray(keywords) && keywords.length) {
      const tags = el("span", "card-keywords");
      for (const keyword of keywords.slice(0, 3)) tags.append(el("i", "", keyword));
      cell.append(tags);
    }
    cell.addEventListener("click", () => openCardDetail(card));
    grid.append(cell);
  }
}

let cardDetailSeq = 0;
let cardImageSeq = 0;
let cardOrientationTimer = 0;
let cardSettleTimer = 0;

// ---- 牌灵本羽人设文案联动 ----
function applyPersonaCopy(persona) {
  state.activePersona = persona || "random";
  const meta = getPersonaMeta(state.activePersona);
  const greeting = $("hero-spirit-greeting");
  const ritualTag = $("ritual-persona-tag");
  if (greeting) greeting.textContent = meta.greeting;
  if (ritualTag) ritualTag.textContent = meta.tag;
}

// ---- 顶栏「观测状态」折叠浮层 ----
function initStatusPopover() {
  const toggle = $("status-toggle");
  const popover = $("status-popover");
  if (!toggle || !popover) return;
  const setOpen = (open) => {
    popover.classList.toggle("hidden", !open);
    toggle.setAttribute("aria-expanded", String(open));
  };
  toggle.addEventListener("click", (event) => {
    event.stopPropagation();
    setOpen(popover.classList.contains("hidden"));
  });
  document.addEventListener("click", (event) => {
    if (popover.classList.contains("hidden")) return;
    if (popover.contains(event.target) || toggle.contains(event.target)) return;
    setOpen(false);
  });
  $("status-replay-intro")?.addEventListener("click", () => {
    setOpen(false);
    replayGrimoireIntro();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !popover.classList.contains("hidden")) {
      setOpen(false);
      toggle.focus();
    }
  });
}

// ---- 星羽涟漪点击反馈（已重构至 feathers/ripple.js Canvas 引擎） ----
function initStardustFeedback() {
  initRippleFeedback();
}

function toggleCardImmersive(force) {
  const modal = $("card-modal");
  const panel = modal.querySelector(".modal-panel");
  const button = $("card-immersive");
  const enabled = typeof force === "boolean" ? force : !panel.classList.contains("is-immersive");
  panel.classList.toggle("is-immersive", enabled);
  modal.classList.toggle("is-immersive", enabled);
  button.setAttribute("aria-pressed", String(enabled));
  button.querySelector("span").textContent = enabled ? "退出沉浸" : "沉浸阅读";
  button.title = enabled ? "退出沉浸阅读（Esc）" : "展开为沉浸阅读";
  if (enabled) panel.scrollTop = 0;
}

function setBackgroundInert(inert) {
  for (const node of [
    document.querySelector("header"),
    document.querySelector("nav.tabs"),
    document.querySelector("main"),
    $("connection-banner"),
  ]) {
    if (!node) continue;
    if (inert) node.setAttribute("inert", "");
    else node.removeAttribute("inert");
  }
}

function lockBodyScroll(lock) {
  if (lock === scrollLocked) return;
  scrollLocked = lock;
  document.body.style.overflow = lock ? "hidden" : "";
}

function openCardModal() {
  const modal = $("card-modal");
  if (!modal.classList.contains("hidden")) return;
  modalReturnFocus = document.activeElement;
  const panel = modal.querySelector(".modal-panel");
  window.clearTimeout(cardSettleTimer);
  panel.classList.remove("is-settled");
  modal.classList.remove("hidden");
  setBackgroundInert(true);
  lockBodyScroll(true);
  modalTrap = trap(modal);
  const settle = () => panel.classList.add("is-settled");
  const onPop = (event) => {
    if (event.target !== panel || event.animationName !== "modal-pop") return;
    panel.removeEventListener("animationend", onPop);
    settle();
  };
  panel.addEventListener("animationend", onPop);
  cardSettleTimer = window.setTimeout(settle, 320);
  $("card-modal-close").focus();
}

function closeCardModal() {
  const modal = $("card-modal");
  if (modal.classList.contains("hidden")) return;
  window.clearTimeout(cardOrientationTimer);
  cardOrientationTimer = 0;
  window.clearTimeout(cardSettleTimer);
  cardSettleTimer = 0;
  modal.querySelector(".modal-panel")?.classList.remove("orientation-shift");
  toggleCardImmersive(false);
  if (!$("lightbox").classList.contains("hidden")) closeLightbox();
  modal.classList.add("hidden");
  if (modalTrap) {
    modalTrap();
    modalTrap = null;
  }
  setBackgroundInert(false);
  lockBodyScroll(false);
  const target = modalReturnFocus;
  modalReturnFocus = null;
  if (target && document.contains(target)) target.focus();
}

function renderCardDetailSkeleton(card) {
  $("card-modal-name").textContent = card.cn || "加载中…";
  $("card-modal-en").textContent = "";
  $("card-modal-meta").textContent = "";
  $("card-modal-img").removeAttribute("src");
  $("card-modal-open").disabled = true;
  for (const button of $("card-orient").querySelectorAll("button")) {
    button.classList.remove("active");
    button.disabled = true;
  }
  $("card-modal-body").replaceChildren(
    el("div", "skeleton-line wide"),
    el("div", "skeleton-line"),
    el("div", "skeleton-line short"),
  );
}

function renderCardDetailError(card, error) {
  const suit = SUIT_NAMES[card.suit] || card.suit || "";
  $("card-modal-name").textContent = card.cn || "";
  $("card-modal-en").textContent = card.en || "";
  $("card-modal-meta").textContent = suit;
  $("card-modal-img").removeAttribute("src");
  $("card-modal-open").disabled = true;
  for (const button of $("card-orient").querySelectorAll("button")) {
    button.disabled = true;
  }
  const body = $("card-modal-body");
  body.replaceChildren();
  body.append(el("p", "empty", `牌义加载失败：${error.message || "读取失败"}`));
  const retry = el("button", "ghost", "重试");
  retry.type = "button";
  retry.addEventListener("click", () => openCardDetail(card, { upright: state.detailUpright }));
  body.append(retry);
}

async function openCardDetail(card, { upright = !state.reversed } = {}) {
  const seq = ++cardDetailSeq;
  state.cardDetail = null;
  state.detailUpright = upright;
  openCardModal();
  renderCardDetailSkeleton(card);
  $("card-modal-close").focus();
  try {
    const detail = await apiGet("card-detail", { id: card.id });
    if (seq !== cardDetailSeq) return;  // 已被更新的点击或关闭取代
    if ($("card-modal").classList.contains("hidden")) return;
    state.cardDetail = detail;
    renderCardDetail();
  } catch (error) {
    if (seq !== cardDetailSeq) return;
    if ($("card-modal").classList.contains("hidden")) return;
    renderCardDetailError(card, error);
  }
}

function renderCardDetail() {
  const detail = state.cardDetail;
  if (!detail) return;
  const upright = state.detailUpright;
  const legacyPart = (upright ? detail.up : detail.down) || {};
  const knowledge = detail.knowledge || {};
  const part = (upright ? knowledge.up : knowledge.down) || {};

  $("card-modal-name").textContent = detail.cn;
  $("card-modal-en").textContent = detail.en || "";
  const suitName = SUIT_NAMES[detail.suit] || detail.suit || "";
  const numberLabel = detail.suit === "major" ? `${detail.num} · 大阿卡纳`
    : `${suitName} · ${detail.num}`;
  $("card-modal-meta").textContent = numberLabel;
  $("card-modal-open").disabled = false;

  for (const button of $("card-orient").querySelectorAll("button")) {
    button.disabled = false;
    const active = button.dataset.upright === (upright ? "1" : "0");
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active ? "true" : "false");
  }

  const imageSeq = ++cardImageSeq;
  const img = $("card-modal-img");
  img.alt = `${detail.cn}${upright ? "正位" : "逆位"}`;
  img.removeAttribute("src");
  thumbURL(detail.id, upright, 300).then((url) => {
    if (imageSeq !== cardImageSeq) return;
    if (url) img.src = url;
  }).catch(() => {
    if (imageSeq === cardImageSeq) showToast("牌面加载失败");
  });

  const body = $("card-modal-body");
  body.replaceChildren();
  if (knowledge.theme) {
    const theme = el("section", "knowledge-theme");
    theme.append(el("span", "knowledge-label", "CARD THEME · 主题母题"));
    theme.append(el("p", "knowledge-theme-text", knowledge.theme));
    body.append(theme);
  }

  const keywords = Array.isArray(legacyPart.keywords) ? legacyPart.keywords : [];
  if (keywords.length) {
    const keywordBlock = el("section", "knowledge-keyword-block");
    keywordBlock.append(el("span", "knowledge-label", "KEYWORDS · 关键词"));
    const row = el("div", "kw-row");
    for (const keyword of keywords) row.append(el("span", "kw", String(keyword)));
    keywordBlock.append(row);
    body.append(keywordBlock);
  }

  const core = el("section", `knowledge-core ${upright ? "is-upright" : "is-reversed"}`);
  const coreHead = el("div", "knowledge-core-head");
  coreHead.append(el("span", "knowledge-label", upright ? "UPRIGHT · 正位核心" : "REVERSED · 逆位核心"));
  if (!upright && part.energy) coreHead.append(el("span", "energy-mark", `${part.energy}能量`));
  core.append(coreHead);
  core.append(el("p", "knowledge-core-text", part.core || "暂无核心释义。"));
  body.append(core);

  const facets = part.facets && typeof part.facets === "object" ? part.facets : {};
  const facetEntries = Object.entries(facets);
  if (facetEntries.length) {
    const section = el("section", "knowledge-facets");
    section.append(el("span", "knowledge-label", "READING FACETS · 情境映照"));
    const grid = el("div", "facet-grid");
    for (const [label, value] of facetEntries) {
      const facet = el("article", "facet-card");
      facet.append(el("span", "facet-name", label), el("p", "facet-text", String(value)));
      grid.append(facet);
    }
    section.append(grid);
    body.append(section);
  }

  const imagery = Array.isArray(knowledge.imagery) ? knowledge.imagery : [];
  if (imagery.length) {
    const section = el("section", "knowledge-imagery");
    section.append(el("span", "knowledge-label", "SYMBOLS · 画面线索"));
    const row = el("div", "imagery-tags");
    for (const item of imagery) row.append(el("span", "imagery-tag", String(item)));
    section.append(row);
    body.append(section);
  }

  const metaItems = [];
  if (knowledge.element) metaItems.push(["元素", knowledge.element]);
  if (knowledge.suit_domain) metaItems.push(["花色倾向", knowledge.suit_domain]);
  if (knowledge.number_stage) metaItems.push(["数字阶段", knowledge.number_stage]);
  if (knowledge.court && knowledge.court.rank) {
    metaItems.push(["宫廷原型", `${knowledge.court.rank} · ${knowledge.court.archetype}`]);
  }
  if (metaItems.length) {
    const section = el("section", "knowledge-context");
    section.append(el("span", "knowledge-label", "ARCANA CONTEXT · 体系线索"));
    const list = el("div", "context-list");
    for (const [label, value] of metaItems) {
      const item = el("div", "context-item");
      item.append(el("span", "context-label", label), el("span", "context-value", value));
      list.append(item);
    }
    section.append(list);
    body.append(section);
  }

  const sourceNote = el("p", "knowledge-source-note");
  sourceNote.textContent = "本页核心释义与抽牌解读共用同一知识层；关键词用于快速索引，最终含义仍需结合问题与牌阵位置理解。";
  body.append(sourceNote);
}

function closeCardDetail() {
  cardDetailSeq += 1;  // 关掉后，未返回的详情请求作废
  cardImageSeq += 1;   // 未返回的缩略图请求同样作废
  state.cardDetail = null;
  closeCardModal();
}

// ---- 牌阵介绍 ----
async function ensureSpreads({ force = false } = {}) {
  if (state.spreadsLoaded && !force) {
    return { ok: true, items: state.spreads };
  }
  let request = null;
  try {
    if (!spreadsRequest || spreadsRequest.epoch !== dataEpoch) {
      const requestEpoch = dataEpoch;
      spreadsRequest = {
        epoch: requestEpoch,
        promise: apiGet("spreads").then((data) => data.items || []),
      };
    }
    request = spreadsRequest;
    const items = await request.promise;
    if (request.epoch !== dataEpoch) return { ok: false, stale: true };
    state.spreads = items;
    state.spreadsLoaded = true;
    state.fetchedAt.spreads = Date.now();
    renderFreshness();
    clearError("spreads");
    return { ok: true, items };
  } catch (error) {
    if (!request || request.epoch !== dataEpoch) {
      return { ok: false, stale: true };
    }
    return { ok: false, error };
  } finally {
    if (spreadsRequest === request) spreadsRequest = null;
  }
}

async function loadSpreads({ force = false } = {}) {
  const epoch = dataEpoch;
  const box = $("spread-grid");
  const cancel = state.spreads.length ? () => {} : delayedPlaceholder(
    box, () => el("p", "empty loading", "牌阵加载中…"),
    () => dataEpoch === epoch);
  const result = await ensureSpreads({ force });
  cancel();
  if (result.stale) return;
  if (!result.ok) {
    if (!state.spreads.length) {
      box.replaceChildren(el("p", "empty", "牌阵加载失败"));
    }
    setError("spreads",
             `牌阵加载失败：${result.error.message || "读取失败"}`,
             () => loadSpreads({ force: true }));
    return;
  }
  renderSpreads();
}

// ---- 占卜预览：本地抽牌，AI 解读只在点击后请求 ----
let previewBusy = false;
let previewAiSeq = 0;
let previewSeq = 0;

async function loadPreviewForm({ force = false } = {}) {
  const select = $("preview-spread");
  if (select.dataset.ready === "1" && !force) return;
  const epoch = dataEpoch;
  select.dataset.ready = "";
  select.disabled = true;
  const cancelLoading = delayedPlaceholder(
    select,
    () => {
      const loading = el("option", "", "牌阵加载中…");
      loading.value = "";
      return loading;
    },
    () => epoch === dataEpoch,
  );
  const result = await ensureSpreads({ force });
  cancelLoading();
  if (result.stale) {
    select.disabled = false;
    return;
  }
  select.disabled = false;
  if (!result.ok) {
    const failed = el("option", "", "牌阵加载失败");
    failed.value = "";
    select.replaceChildren(failed);
    setError("preview",
             `牌阵加载失败：${result.error.message || "读取失败"}`,
             () => loadPreviewForm({ force: true }));
    return;
  }
  clearError("preview");
  select.replaceChildren();
  if (!result.items.length) {
    const option = el("option", "", "暂无牌阵");
    option.value = "";
    select.append(option);
    select.dataset.ready = "1";
    return;
  }
  for (const spread of result.items) {
    const option = el("option", "", `${spread.name} · ${spread.positions.length} 张`);
    option.value = spread.name;
    select.append(option);
  }
  select.dataset.ready = "1";
  ensureCardBack().catch(() => {});
}

async function drawPreview() {
  if (previewBusy) return;
  const select = $("preview-spread");
  const spread = select.value;
  if (!spread) {
    showToast(select.disabled ? "牌阵还在加载，请稍候" : "暂无可选牌阵");
    return;
  }
  const seq = ++previewSeq;
  previewBusy = true;
  setRitualPhase("shuffling");
  previewAiSeq += 1;  // 抽牌一开始就作废上一轮 AI，不必等抽牌结果返回
  $("preview-draw").disabled = true;
  $("preview-ai").disabled = true;
  try {
    const question = $("preview-question").value.trim();
    const data = await apiPost("preview/draw", { spread, question });
    if (seq !== previewSeq) return;
    state.preview = {
      spread: data.spread,
      question: data.question || "",
      positions: data.positions || [],
      picks: data.picks || [],
      ai: null,
      aiError: "",
    };
    renderPreview({
      animate: true,
      onRevealed: () => { if (seq === previewSeq) setRitualPhase("revealed"); },
    });
    setRitualPhase("dealing");
  } catch (error) {
    if (seq === previewSeq) {
      setRitualPhase("idle", "这次没有成功抽取，请稍后再试。", "重新整理心绪");
      showToast(error.message || "抽牌失败");
    }
  } finally {
    if (seq === previewSeq) {
      previewBusy = false;
      $("preview-draw").disabled = false;
      updatePreviewAIButton();
    }
  }
}

function setRitualPhase(phase, message = "", title = "") {
  const stage = $("preview-ritual");
  if (!stage) return;
  stage.dataset.phase = phase;
  const titleNode = $("ritual-title");
  const statusNode = $("ritual-status");
  const meta = getPersonaMeta(state.activePersona);
  const copy = {
    idle: ["让问题在心中沉淀", meta.idle],
    shuffling: ["洗去纷扰，聆听直觉", meta.shuffling],
    dealing: ["牌面正在展开", meta.dealing],
    revealed: ["牌已揭晓", meta.revealed],
  }[phase] || ["让问题在心中沉淀", meta.idle];
  if (titleNode) titleNode.textContent = title || copy[0];
  if (statusNode) statusNode.textContent = message || copy[1];
  if (phase === "revealed") {
    const rect = stage.getBoundingClientRect();
    emitRipple(rect.left + rect.width * 0.25, rect.top + rect.height * 0.5, "reveal");
  }
}

function resetPreview() {
  previewSeq += 1;
  previewAiSeq += 1;
  previewBusy = false;
  state.preview = null;
  setRitualPhase("idle");
  const draw = $("preview-draw");
  const ai = $("preview-ai");
  if (draw) draw.disabled = false;
  if (ai) {
    ai.disabled = true;
    ai.textContent = "AI 深度解读";
  }
  renderPreview();
  updatePreviewAIButton();
}

async function requestPreviewAI() {
  const preview = state.preview;
  if (!preview || !preview.picks.length) return;
  const seq = ++previewAiSeq;
  const button = $("preview-ai");
  button.disabled = true;
  button.textContent = "解读中…";
  preview.aiError = "";
  try {
    const data = await apiPost("preview/interpret", {
      spread: preview.spread,
      question: preview.question,
      picks: preview.picks.map((pick) => ({ id: pick.id, upright: pick.upright })),
    }, { timeoutMs: 0 });  // AI 解读耗时由服务端预算控制，客户端不另设超时
    if (seq !== previewAiSeq || state.preview !== preview) return;
    preview.ai = data;
  } catch (error) {
    if (seq !== previewAiSeq || state.preview !== preview) return;
    preview.aiError = error.message || "AI 解读失败";
  } finally {
    if (seq === previewAiSeq) {
      button.textContent = "AI 深度解读";
      updateAiBlock({ animate: true });
      updatePreviewAIButton();
    }
  }
}

function updatePreviewAIButton() {
  const button = $("preview-ai");
  if (!button) return;
  const ready = Boolean(state.preview && state.preview.picks.length) && !previewBusy;
  button.disabled = !ready || !state.aiEnabled;
  button.title = state.aiEnabled ? "" : "AI 深度解读已在配置中关闭";
  $("preview-note").textContent = state.aiEnabled
    ? "预览不消耗次数、不写入缓存、不会发送到聊天"
    : "AI 已关闭，预览只显示内置牌义；不消耗次数、不写入缓存、不会发送到聊天";
}

function renderPreview({ animate = false, onRevealed = null } = {}) {
  const box = $("preview-result");
  box.replaceChildren();
  const preview = state.preview;
  if (!preview || !preview.picks.length) {
    box.append(el("p", "empty", "选一个牌阵，抽一次牌。"));
    return;
  }

  const head = el("div", "preview-head");
  head.append(el("h2", "", preview.spread));
  head.append(el("span", "tag", `${preview.picks.length} 张`));
  if (preview.question) head.append(el("span", "preview-question", preview.question));
  box.append(head);

  const grid = el("div", "preview-cards");
  const revealCard = (node, pick) => {
    node.classList.add("card-flipped");
    node.removeAttribute("aria-hidden");
    const button = node.querySelector(".pick-open");
    if (!button) return;
    button.disabled = false;
    button.title = "点击查看牌义详情";
    button.setAttribute("aria-label",
      `查看${pick.cn}牌义详情（${pick.upright ? "正位" : "逆位"}）`);
  };
  preview.picks.forEach((pick, index) => {
    const card = el("article", "pick-card");
    if (animate) {
      card.classList.add("pick-card--deal");
      card.style.setProperty("--deal-index", String(index));
      card.classList.add("flip-animate");
      card.style.setProperty("--flip-delay", `${index * 130}ms`);
    }
    const figure = el("div", "pick-figure");
    const thumb = el("div", "pick-thumb");
    const flip = el("div", "pick-flip");
    const back = el("div", "pick-face pick-back");
    const backURL = getCardBackURL();
    if (backURL) back.style.backgroundImage = `url("${backURL}")`;
    const front = el("div", "pick-face pick-front");
    front.append(makeThumb(pick.id, pick.upright, 150, pick.cn));
    flip.append(back, front);
    thumb.append(flip);
    figure.append(thumb);
    figure.append(el("span", "pick-pos",
                     `${index + 1} · ${preview.positions[index] || ""}`));
    card.append(figure);

    const body = el("div", "pick-body");
    const title = el("div", "pick-title");
    title.append(el("strong", "", pick.cn));
    title.append(el("span", "tag " + (pick.upright ? "up" : "rev"),
                    pick.upright ? "正位" : "逆位"));
    title.append(el("span", "pick-hint", "查看牌义 ↗"));
    title.querySelector(".pick-hint").setAttribute("aria-hidden", "true");
    body.append(title);
    if (Array.isArray(pick.keywords) && pick.keywords.length) {
      const row = el("div", "kw-row");
      for (const word of pick.keywords) row.append(el("span", "kw", String(word)));
      body.append(row);
    }
    if (pick.what) body.append(el("p", "pick-text", pick.what));
    if (pick.advice) body.append(el("p", "pick-advice", pick.advice));
    if (pick.energy) body.append(el("p", "pick-energy", pick.energy));
    card.append(body);
    const openButton = el("button", "pick-open");
    openButton.type = "button";
    if (animate) {
      card.setAttribute("aria-hidden", "true");
      openButton.disabled = true;
      openButton.title = "牌面尚未揭晓";
      openButton.setAttribute("aria-label", "牌面尚未揭晓");
    } else {
      openButton.title = "点击查看牌义详情";
      openButton.setAttribute("aria-label",
        `查看${pick.cn}牌义详情（${pick.upright ? "正位" : "逆位"}）`);
    }
    openButton.addEventListener("click", () => openCardDetail(pick, { upright: pick.upright }));
    card.append(openButton);
    grid.append(card);
  });
  box.append(grid);
  box.append(buildAiBlock(preview, false));
  if (animate) {
    const fronts = [...grid.querySelectorAll(".pick-front .thumb")];
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    Promise.all(fronts.map((img) => loadThumb(img)))
      .then(() => ensureCardBack())
      .then((url) => {
        if (url) box.querySelectorAll(".pick-back").forEach((node) => {
          node.style.backgroundImage = `url("${url}")`;
        });
        const cards = [...grid.querySelectorAll(".pick-card")];
        if (reduced) {
          cards.forEach((node, idx) => revealCard(node, preview.picks[idx]));
          box.classList.add("ritual-result-ready");
          onRevealed?.();
          return;
        }
        grid.classList.add("flips-ready");
        let flipped = 0;
        const settle = () => {
          flipped += 1;
          if (!box.isConnected || flipped < cards.length) return;
          box.classList.add("ritual-result-ready");
          onRevealed?.();
        };
        cards.forEach((node, index) => {
          const flipNode = node.querySelector(".pick-flip");
          const delay = index * 310;
          window.setTimeout(() => {
            if (!node.isConnected) return;
            const animation = flipNode.animate(
              [{ transform: "rotateY(0deg)" }, { transform: "rotateY(180deg)" }],
              { duration: 920, easing: "cubic-bezier(.22,.72,.18,1)", fill: "forwards" },
            );
            animation.finished.then(() => {
              if (!node.isConnected) return;
              revealCard(node, preview.picks[index]);
              animation.cancel();
              settle();
            }).catch(() => {
              if (!node.isConnected) return;
              revealCard(node, preview.picks[index]);
              settle();
            });
          }, delay);
        });
      })
      .catch(() => {
        if (!box.isConnected) return;
        grid.querySelectorAll(".pick-card").forEach((node, idx) => revealCard(node, preview.picks[idx]));
        box.classList.add("ritual-result-ready");
        onRevealed?.();
      });
  }

}

async function requestPreviewFollowup({ question = "", drawClarifier = false } = {}) {
  const preview = state.preview;
  if (!preview || !preview.ai || preview.followupBusy) return;
  const maxTurns = Number(preview.ai.max_turns || 3);
  const history = Array.isArray(preview.followups) ? preview.followups : [];
  if (history.length >= maxTurns) return;
  const fq = String(question || preview.followupDraft || "").trim();
  if (!fq) {
    showToast("先写下你想追问的问题吧");
    return;
  }
  const seq = previewAiSeq;
  preview.followupBusy = true;
  preview.followupError = "";
  preview.followupDraft = fq;
  updateAiBlock({ animate: false });
  try {
    const data = await apiPost("preview/followup", {
      spread: preview.spread,
      question: preview.question,
      picks: preview.picks.map((pick) => ({ id: pick.id, upright: pick.upright })),
      summary: preview.ai.summary || preview.ai.text || "",
      followup_question: fq,
      history: history.map((item) => ({ question: item.question, answer: item.answer })),
      clarifier: preview.clarifier
        ? { id: preview.clarifier.id, upright: preview.clarifier.upright }
        : null,
      draw_clarifier: Boolean(drawClarifier && !preview.clarifier),
    }, { timeoutMs: 0 });
    if (seq !== previewAiSeq || state.preview !== preview) return;
    if (!Array.isArray(preview.followups)) preview.followups = [];
    if (data.clarifier && !preview.clarifier) preview.clarifier = data.clarifier;
    preview.followups.push({
      question: fq,
      answer: data.text || "",
      clarifier: data.clarifier_just_drawn ? data.clarifier : null,
      turn: data.turn || preview.followups.length + 1,
    });
    if (Array.isArray(data.suggested)) preview.followupSuggested = data.suggested;
    preview.followupDraft = "";
    preview.followupDrawClarifier = false;
  } catch (error) {
    if (seq !== previewAiSeq || state.preview !== preview) return;
    preview.followupError = error.message || "追问暂时没接上，本轮未计次";
  } finally {
    if (seq === previewAiSeq && state.preview === preview) {
      preview.followupBusy = false;
      updateAiBlock({ animate: true });
    }
  }
}

function buildFollowupPanel(preview) {
  const maxTurns = Number(preview.ai?.max_turns || 3);
  const history = Array.isArray(preview.followups) ? preview.followups : [];
  const remaining = Math.max(0, maxTurns - history.length);
  const suggested = Array.isArray(preview.followupSuggested)
    ? preview.followupSuggested
    : (Array.isArray(preview.ai?.suggested) ? preview.ai.suggested : []);

  const wrap = el("div", "followup-panel");
  const header = el("div", "followup-head");
  header.append(el("span", "followup-title", "✦ 星羽追问"));
  header.append(el("span", "followup-badge", `${history.length} / ${maxTurns}`));
  wrap.append(header);

  if (history.length) {
    const thread = el("div", "followup-thread");
    for (const item of history) {
      const turnEl = el("article", "followup-turn");
      const qLine = el("div", "followup-q", item.question);
      turnEl.append(qLine);
      if (item.clarifier && item.clarifier.id) {
        const cBtn = el("button", "followup-clarifier");
        cBtn.type = "button";
        cBtn.append(makeThumb(item.clarifier.id, item.clarifier.upright, 72, item.clarifier.cn));
        const meta = el("div", "followup-clarifier-meta");
        meta.append(el("span", "followup-clarifier-label", "补抽指示牌"));
        meta.append(el("strong", "", `${item.clarifier.cn} · ${item.clarifier.upright ? "正位" : "逆位"}`));
        cBtn.append(meta);
        cBtn.addEventListener("click", () =>
          openCardDetail(item.clarifier, { upright: Boolean(item.clarifier.upright) }));
        turnEl.append(cBtn);
      }
      turnEl.append(el("p", "followup-a", item.answer || ""));
      thread.append(turnEl);
    }
    wrap.append(thread);
  }

  if (preview.followupError) {
    wrap.append(el("p", "followup-error", preview.followupError));
  }

  if (remaining > 0 && state.aiEnabled) {
    if (suggested.length) {
      const chips = el("div", "followup-chips");
      for (const s of suggested) {
        const chip = el("button", "followup-chip", s);
        chip.type = "button";
        chip.disabled = Boolean(preview.followupBusy);
        chip.addEventListener("click", () => {
          preview.followupDraft = s;
          requestPreviewFollowup({
            question: s,
            drawClarifier: Boolean(preview.followupDrawClarifier && !preview.clarifier),
          });
        });
        chips.append(chip);
      }
      wrap.append(chips);
    }

    const form = el("div", "followup-form");
    const input = el("input", "followup-input");
    input.type = "text";
    input.maxLength = 160;
    input.placeholder = "接着这组牌，继续问本羽一个细节……";
    input.value = preview.followupDraft || "";
    input.disabled = Boolean(preview.followupBusy);
    input.addEventListener("input", () => {
      preview.followupDraft = input.value;
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.isComposing) {
        event.preventDefault();
        requestPreviewFollowup({
          question: input.value,
          drawClarifier: Boolean(preview.followupDrawClarifier && !preview.clarifier),
        });
      }
    });

    const allowClarifier = state.overview?.settings?.followup_allow_clarifier !== false;
    const sendBtn = el("button", "primary followup-send");
    sendBtn.type = "button";
    sendBtn.disabled = Boolean(preview.followupBusy);
    sendBtn.textContent = preview.followupBusy ? "细看中…" : "追问";
    sendBtn.addEventListener("click", () => {
      requestPreviewFollowup({
        question: input.value,
        drawClarifier: Boolean(allowClarifier && preview.followupDrawClarifier && !preview.clarifier),
      });
    });

    if (allowClarifier) {
      const clarifierBtn = el("button", "ghost followup-clarifier-toggle");
      clarifierBtn.type = "button";
      const usedClarifier = Boolean(preview.clarifier);
      clarifierBtn.disabled = usedClarifier || Boolean(preview.followupBusy);
      clarifierBtn.classList.toggle("active", Boolean(preview.followupDrawClarifier && !usedClarifier));
      clarifierBtn.textContent = usedClarifier ? "已补抽" : "补抽指示牌";
      clarifierBtn.title = usedClarifier
        ? "本次牌局已补抽过 1 张指示牌"
        : "从剩余牌堆中补抽 1 张指示牌辅助回答";
      clarifierBtn.addEventListener("click", () => {
        preview.followupDrawClarifier = !preview.followupDrawClarifier;
        clarifierBtn.classList.toggle("active", Boolean(preview.followupDrawClarifier));
      });
      form.append(input, clarifierBtn, sendBtn);
    } else {
      form.append(input, sendBtn);
    }
    wrap.append(form);
  } else if (remaining === 0) {
    wrap.append(el("p", "followup-done", "这组牌的追问已圆满收尾，若有新的问题，重新抽一副牌吧。"));
  }
  return wrap;
}

function buildAiBlock(preview, animate = false) {
  const ai = el("section", "ai-result");
  if (animate) ai.classList.add("ai-reveal");
  if (preview.ai) {
    ai.append(el("h3", "", "AI 深度解读"));
    ai.append(el("p", "ai-text", preview.ai.text || ""));
    const fuEnabled = state.overview?.settings?.followup_enabled !== false;
    if (fuEnabled) ai.append(buildFollowupPanel(preview));
  } else if (preview.aiError) {
    ai.append(el("p", "empty", preview.aiError));
  } else {
    ai.append(el("p", "hint", state.aiEnabled
      ? "点上方「AI 深度解读」获取结构化解读。"
      : "AI 深度解读已在配置中关闭，以上是内置牌义。"));
  }
  return ai;
}

function updateAiBlock({ animate = false } = {}) {
  const box = $("preview-result");
  const old = box.querySelector(".ai-result");
  if (!old || !state.preview) return;
  old.replaceWith(buildAiBlock(state.preview, animate));
}

function spreadKind(name, count) {
  if (name === "羽签") return "single";
  if (name === "羽时三刻") return "timeline";
  if (name === "羽镜") return "mirror";
  if (name === "恋羽十字") return "cross";
  return count === 1 ? "single" : count === 3 ? "timeline" : count === 4 ? "cross" : "constellation";
}

function makeSpreadNodes(positions, compact = false) {
  const nodes = el(compact ? "span" : "div", compact ? "spread-mini" : "spread-stage-nodes");
  positions.forEach((position, index) => {
    const node = el("span", compact ? "spread-mini-node" : "spread-node");
    node.dataset.index = String(index);
    node.style.setProperty("--node-delay", `${index * 180}ms`);
    node.append(el("i", "", String(index + 1).padStart(2, "0")));
    if (!compact) {
      node.append(el("strong", "", position.name));
      if (position.meaning) node.append(el("small", "", position.meaning));
    }
    nodes.append(node);
  });
  return nodes;
}

function renderSpreads() {
  const box = $("spread-grid");
  box.replaceChildren();
  if (state.spreadsLoaded && !state.spreads.length) {
    box.append(el("p", "empty", "没有可显示的牌阵。"));
    return;
  }

  const spreads = state.spreads.map((spread) => ({
    ...spread,
    positions: Array.isArray(spread.positions) ? spread.positions : [],
  }));
  if (!spreads.length) return;

  const explorer = el("div", "spread-explorer");
  const selector = el("div", "spread-selector");
  selector.setAttribute("role", "group");
  selector.setAttribute("aria-label", "选择要查看的牌阵");
  const detail = el("section", "spread-detail");
  detail.id = "spread-detail-view";
  detail.setAttribute("aria-live", "polite");
  detail.setAttribute("aria-atomic", "true");
  let activeIndex = 0;

  const renderDetail = (index, animate = true) => {
    const spread = spreads[index];
    const positions = spread.positions;
    const kind = spreadKind(spread.name, positions.length);
    const panel = el("div", `spread-detail-content spread-detail-${kind}`);
    if (animate) panel.classList.add("is-entering");

    const intro = el("header", "spread-detail-heading");
    const titleGroup = el("div", "spread-detail-title-group");
    titleGroup.append(el("span", "spread-detail-kicker", `PATTERN 0${index + 1} · THE STAR MAP`));
    titleGroup.append(el("h3", "spread-detail-title", spread.name));
    titleGroup.append(el("p", "spread-detail-description", spread.scenario || "以不同位置观察问题的脉络与可能性。"));
    const count = el("span", "spread-detail-count");
    count.append(el("strong", "", String(positions.length).padStart(2, "0")));
    count.append(el("small", "", "CARDS"));
    intro.append(titleGroup, count);

    const workspace = el("div", "spread-detail-workspace");
    const mapPanel = el("section", "spread-map-panel");
    mapPanel.append(el("div", "spread-map-label", "POSITION MAP"));
    const stage = el("div", `spread-stage is-${kind}`);
    stage.setAttribute("role", "img");
    stage.setAttribute("aria-label", `${spread.name}：${positions.map((position, i) => `${i + 1}，${position.name}`).join("；")}`);
    stage.append(makeSpreadNodes(positions, false));
    mapPanel.append(stage);
    mapPanel.append(el("p", "spread-map-hint", "星位表示牌面在牌阵中的相对位置；阅读时请结合每个位置的含义。"));

    const notesPanel = el("section", "spread-notes-panel");
    const notesHeading = el("div", "spread-notes-heading");
    notesHeading.append(el("span", "spread-map-label", "POSITION GUIDE"));
    notesHeading.append(el("span", "spread-notes-total", `${positions.length} 个位置`));
    notesPanel.append(notesHeading);
    const notes = el("div", "spread-position-list");
    positions.forEach((position, positionIndex) => {
      const item = el("article", "spread-position-item");
      item.style.setProperty("--position-delay", `${positionIndex * 65}ms`);
      item.append(el("span", "spread-position-index", String(positionIndex + 1).padStart(2, "0")));
      const copy = el("div", "spread-position-copy");
      copy.append(el("strong", "", position.name));
      if (position.meaning) copy.append(el("p", "", position.meaning));
      item.append(copy);
      notes.append(item);
    });
    notesPanel.append(notes);
    workspace.append(mapPanel, notesPanel);

    panel.append(intro, workspace);
    detail.replaceChildren(panel);
    if (animate) requestAnimationFrame(() => panel.classList.add("is-visible"));
  };

  spreads.forEach((spread, index) => {
    const choice = el("button", "spread-choice");
    choice.type = "button";
    choice.setAttribute("aria-pressed", String(index === activeIndex));
    choice.setAttribute("aria-controls", detail.id);
    choice.dataset.index = String(index);
    const top = el("span", "spread-choice-top");
    top.append(el("span", "spread-choice-index", `0${index + 1}`));
    top.append(el("span", "spread-choice-count", `${spread.positions.length} 张`));
    const name = el("strong", "spread-choice-name", spread.name);
    const scenario = el("span", "spread-choice-scenario", spread.scenario || "探索问题的不同侧面");
    const mini = makeSpreadNodes(spread.positions, true);
    choice.append(top, name, scenario, mini);
    choice.addEventListener("click", () => {
      if (activeIndex === index) return;
      activeIndex = index;
      selector.querySelectorAll(".spread-choice").forEach((button, buttonIndex) => {
        const selected = buttonIndex === index;
        button.setAttribute("aria-pressed", String(selected));
        button.classList.toggle("is-active", selected);
      });
      renderDetail(index, true);
    });
    if (index === activeIndex) choice.classList.add("is-active");
    selector.append(choice);
  });

  explorer.append(selector, detail);
  box.append(explorer);
  renderDetail(activeIndex, false);
}

let lightboxSeq = 0;

async function openLightbox(card, upright = !state.reversed) {
  const seq = ++lightboxSeq;
  const box = $("lightbox");
  const img = $("lightbox-img");
  const status = $("lightbox-status");
  const retry = $("lightbox-retry");
  const modal = $("card-modal");
  const wasOpen = !box.classList.contains("hidden");
  if (!wasOpen) {
    lightboxReturnFocus = document.activeElement;
    modal.setAttribute("inert", "");
    modal.setAttribute("aria-modal", "false");
    lightboxTrap = trap(box);
  }
  lightboxTarget = { card, upright };
  img.removeAttribute("src");
  img.alt = card.cn;
  box.classList.remove("hidden");
  $("lightbox-close").focus();
  status.textContent = "大图加载中…";
  status.classList.remove("hidden");
  retry.classList.add("hidden");
  try {
    const url = await thumbURL(card.id, upright, 420);
    if (seq !== lightboxSeq) return;  // 已关闭或已换牌
    if (!url) throw new Error("empty image");
    const loaded = new Promise((resolve, reject) => {
      img.addEventListener("load", resolve, { once: true });
      img.addEventListener("error", () => reject(new Error("image load failed")), {
        once: true,
      });
    });
    img.src = url;
    await loaded;
    if (seq !== lightboxSeq) return;
    status.classList.add("hidden");
  } catch {
    if (seq !== lightboxSeq) return;
    status.textContent = "大图加载失败";
    status.classList.remove("hidden");
    retry.classList.remove("hidden");
  }
}

function closeLightbox() {
  lightboxSeq += 1;  // 关闭后，未返回的大图请求作废
  lightboxTarget = null;
  const box = $("lightbox");
  if (box.classList.contains("hidden")) return;
  box.classList.add("hidden");
  if (lightboxTrap) {
    lightboxTrap();
    lightboxTrap = null;
  }
  const modal = $("card-modal");
  modal.removeAttribute("inert");
  if (!modal.classList.contains("hidden")) {
    modal.setAttribute("aria-modal", "true");
  }
  const target = lightboxReturnFocus;
  lightboxReturnFocus = null;
  if (target && document.contains(target)) target.focus();
  $("lightbox-status").classList.add("hidden");
  $("lightbox-retry").classList.add("hidden");
}

// ---- 装配 ----
function tabFromURL() {
  const raw = new URLSearchParams(window.location.search).get("tab");
  return TABS.has(raw) ? raw : "daily";
}

function syncTabURL(tab, { replace = false } = {}) {
  const url = new URL(window.location.href);
  url.searchParams.set("tab", tab);
  if (url.href === window.location.href) return;
  history[replace ? "replaceState" : "pushState"](null, "", url);
}

function normalizeTabURL() {
  const raw = new URLSearchParams(window.location.search).get("tab");
  if (raw === null || TABS.has(raw)) return;
  const url = new URL(window.location.href);
  url.searchParams.set("tab", "daily");
  history.replaceState(null, "", url);
}

function resetScroll() {
  const reduce = window.matchMedia
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
  for (const node of document.querySelectorAll(".list, .detail")) {
    node.scrollTop = 0;
  }
}

function motionIsReduced() {
  return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

function animatePanelTurn(panel, direction = 1) {
  if (!panel || motionIsReduced() || typeof panel.animate !== "function") return;
  panel.getAnimations().forEach((animation) => animation.cancel());
  panel.classList.remove("is-page-entering");
  // Force a clean start when users move between tabs quickly.
  void panel.offsetWidth;
  panel.classList.add("is-page-entering");
  const animation = panel.animate([
    {
      opacity: 0.72,
      transform: `perspective(1800px) translate3d(${direction * 22}px, 5px, -12px) rotateY(${direction * 8}deg)`,
      filter: "brightness(.88) blur(1.2px)",
      boxShadow: "inset 18px 0 28px rgba(8, 12, 28, .24)",
    },
    {
      opacity: 1,
      transform: "perspective(1800px) translate3d(0, 0, 0) rotateY(0deg)",
      filter: "brightness(1) blur(0)",
      boxShadow: "inset 0 0 0 rgba(8, 12, 28, 0)",
    },
  ], { duration: 680, easing: "cubic-bezier(.2,.72,.18,1)", fill: "both" });
  animation.finished.then(
    () => panel.classList.remove("is-page-entering"),
    () => panel.classList.remove("is-page-entering"),
  );
}

function switchTab(tab, { push = false, scroll = true, load = true } = {}) {
  const next = TABS.has(tab) ? tab : "daily";
  const previousTab = currentTab;
  const changed = next !== currentTab;
  const previousPanel = $(`panel-${previousTab}`);
  const focusWasInsidePrevious = changed && previousPanel && previousPanel.contains(document.activeElement);
  if (focusWasInsidePrevious) {
    const nextControl = document.querySelector(`.tab[data-tab="${next}"]`);
    if (nextControl) nextControl.focus({ preventScroll: true });
  }
  currentTab = next;
  for (const button of document.querySelectorAll(".tab")) {
    const active = button.dataset.tab === next;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
    button.tabIndex = active ? 0 : -1;
  }
  for (const panel of document.querySelectorAll(".panel")) {
    const active = panel.id === `panel-${next}`;
    panel.classList.toggle("hidden", !active);
    panel.setAttribute("aria-hidden", String(!active));
    panel.inert = !active;
    if (active && changed) animatePanelTurn(panel, TABS_ORDER.indexOf(next) >= TABS_ORDER.indexOf(previousTab) ? 1 : -1);
  }
  if (push) syncTabURL(next);
  if (scroll && changed) resetScroll();
  if (!load) return;
  if (next === "cards") loadCards();
  if (next === "spreads") loadSpreads();
  if (next === "preview") loadPreviewForm();
}

async function refresh({ announce = false } = {}) {
  const seq = ++refreshSeq;
  const button = $("refresh");
  const label = button.querySelector("span");
  button.classList.add("is-loading");
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  if (label) label.textContent = "刷新中…";
  try {
    if (!$("panel-preview").classList.contains("hidden")) resetPreview();
    try {
      const overview = await apiGet("overview");
      if (seq !== refreshSeq) return;
      state.overview = overview;
      state.aiEnabled = Boolean(overview.settings && overview.settings.enable_ai);
      state.fetchedAt.overview = Date.now();
      $("version").textContent = overview.version ? `v${overview.version}` : "";
      renderStats(overview);
      renderFreshness();
      clearError("overview");
      updatePreviewAIButton();
    } catch (error) {
      if (seq === refreshSeq) {
        setError("overview", `概览加载失败：${error.message || "读取失败"}`,
                 () => refresh({ announce: true }));
      }
    }
    try {
      const data = await apiGet("daily/list");
      if (seq !== refreshSeq) return;
      state.items = data.items || [];
      state.listIndexedTotal = Number.isFinite(data.indexed_total)
        ? data.indexed_total : state.items.length;
      state.listShown = Number.isFinite(data.shown) ? data.shown : state.items.length;
      state.listTruncated = Boolean(data.truncated);
      state.fetchedAt.daily = Date.now();
      clearError("list");
      renderFreshness();
      const stillSelected = Boolean(state.selected)
        && state.items.some((item) => item.uid === state.selected);
      renderDailyList();
      if (seq !== refreshSeq) return;
      if (stillSelected) {
        await openDaily(state.selected, { preserve: true });
      } else if (state.items.length) {
        await openDaily(state.items[0].uid);
      } else {
        state.selected = null;
        state.detailUid = "";
        clearError("detail");
        renderDailyList();
        $("daily-detail").replaceChildren(
          el("p", "empty", "今天还没有牌运记录。在聊天里抽一签后这里会出现。"),
        );
      }
    } catch (error) {
      if (seq === refreshSeq) {
        setError("list", `牌运列表加载失败：${error.message || "读取失败"}`,
                 () => refresh({ announce: true }));
      }
    }
    if (seq === refreshSeq && state.spreads.length) renderSpreads();
    const retries = [];
    if (seq === refreshSeq && state.errors.cards) {
      retries.push(loadCards({ force: true }));
    }
    if (seq === refreshSeq && state.errors.spreads) {
      retries.push(loadSpreads({ force: true }));
    }
    if (seq === refreshSeq && state.errors.preview) {
      retries.push(loadPreviewForm({ force: true }));
    }
    if (retries.length) await Promise.all(retries);
    if (seq !== refreshSeq) return;
    if (announce) {
      const keys = Object.keys(state.errors);
      const failed = keys.filter((key) => state.errors[key]);
      if (!failed.length) showToast("已刷新");
      else if (failed.length === keys.length) showToast("刷新失败");
      else showToast("部分数据刷新失败");
    }
  } finally {
    if (seq === refreshSeq) {
      button.classList.remove("is-loading");
      button.disabled = false;
      button.setAttribute("aria-busy", "false");
      if (label) label.textContent = "刷新";
    }
  }
}

function renderConnectionEmpty() {
  $("stats").replaceChildren(el("p", "empty", "连接 AstrBot 后显示今日概览。"));
  $("daily-list").replaceChildren(el("p", "empty", "连接 AstrBot 后显示今日牌运。"));
  $("daily-detail").replaceChildren(el("p", "empty", "连接 AstrBot 后显示解读。"));
  $("card-grid").replaceChildren(el("p", "empty", "连接 AstrBot 后显示牌面。"));
  $("spread-grid").replaceChildren(el("p", "empty", "连接 AstrBot 后显示牌阵。"));
  $("preview-result").replaceChildren(el("p", "empty", "连接 AstrBot 后可预览抽牌。"));
}

function applyConnection(status) {
  const banner = $("connection-banner");
  const degraded = status.state === "degraded";
  banner.classList.toggle("hidden", !degraded);
  if (degraded) {
    $("connection-text").textContent = status.error
      ? `无法连接 AstrBot：${status.error}`
      : "无法连接 AstrBot。";
  }
  if (status.state === "demo") {
    $("subtitle").textContent = "预览模式 · 未连接 AstrBot";
    $("subtitle").classList.add("demo");
    return;
  }
  $("subtitle").textContent = SUBTITLE_DEFAULT;
  $("subtitle").classList.remove("demo");
  if (status.state === "connected" && status.title) {
    $("heading").textContent = status.title;
    document.title = status.title;
  }
}

function clearHostData() {
  refreshSeq += 1;
  detailSeq += 1;
  dataEpoch += 1;
  cardsRequest = null;
  spreadsRequest = null;
  closeLightbox();
  closeCardDetail();
  state.items = [];
  state.selected = null;
  state.overview = null;
  state.cards = [];
  state.spreads = [];
  state.detailUid = "";
  state.cardsLoaded = false;
  state.spreadsLoaded = false;
  state.listIndexedTotal = 0;
  state.listShown = 0;
  state.listTruncated = false;
  state.fetchedAt = {
    overview: 0, daily: 0, detail: 0, cards: 0, spreads: 0,
  };
  for (const key of Object.keys(state.errors)) clearError(key);
  resetPreview();
  const select = $("preview-spread");
  if (select) {
    select.dataset.ready = "";
    select.disabled = false;
    select.replaceChildren();
  }
  renderFreshness();
  const button = $("refresh");
  button.classList.remove("is-loading");
  button.disabled = false;
  button.setAttribute("aria-busy", "false");
  const label = button.querySelector("span");
  if (label) label.textContent = "刷新";
  renderConnectionEmpty();
}

function reloadVisiblePanel() {
  const active = document.querySelector(".tab.active");
  const tab = active ? active.dataset.tab : "daily";
  if (tab === "cards") loadCards();
  else if (tab === "spreads") loadSpreads();
  else if (tab === "preview") loadPreviewForm();
}

async function retryConnection() {
  const button = $("connection-retry");
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "连接中…";
  const status = await connect();
  button.textContent = label;
  button.disabled = false;
  applyConnection(status);
  if (status.state === "degraded") clearHostData();
}

async function boot() {
  $("version").textContent = "";
  initGrimoireIntro({ tabs: TABS, motionIsReduced });
  renderMoonPhase();
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) renderMoonPhase();
  });
  renderFreshness();
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  initBackground();
  startBackground();
  normalizeTabURL();
  switchTab(tabFromURL(), { scroll: false, load: false });
  for (const button of document.querySelectorAll(".tab")) {
    button.addEventListener("click", () => switchTab(button.dataset.tab, { push: true }));
  }
  const tablist = document.querySelector(".tabs");
  tablist.addEventListener("keydown", (event) => {
    const tabs = [...tablist.querySelectorAll('[role="tab"]')];
    const index = tabs.indexOf(document.activeElement);
    if (index < 0) return;
    let target = null;
    if (event.key === "ArrowRight") target = (index + 1) % tabs.length;
    else if (event.key === "ArrowLeft") target = (index - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") target = 0;
    else if (event.key === "End") target = tabs.length - 1;
    if (target === null) return;
    event.preventDefault();
    const next = tabs[target];
    switchTab(next.dataset.tab, { push: true });
    next.focus();
  });
  window.addEventListener("popstate", () => {
    switchTab(tabFromURL());
    const active = document.querySelector(".tab.active");
    if (active) active.focus();
  });
  $("refresh").addEventListener("click", () => refresh({ announce: true }));
  $("hero-start").addEventListener("click", () => switchTab("preview", { push: true }));
  $("lightbox-retry").addEventListener("click", (event) => {
    event.stopPropagation();
    if (lightboxTarget) openLightbox(lightboxTarget.card, lightboxTarget.upright);
  });
  $("reversed").addEventListener("change", (event) => {
    state.reversed = event.target.checked;
    renderCards();
  });
  $("card-search").addEventListener("input", (event) => {
    state.cardSearch = event.target.value || "";
    renderCards();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
    const target = event.target;
    if (target instanceof HTMLElement && (target.isContentEditable
        || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))) return;
    if (currentTab !== "cards" || !$('card-search')
        || !$('card-modal').classList.contains("hidden")) return;
    event.preventDefault();
    $("card-search").focus();
  });
  $("lightbox").addEventListener("click", closeLightbox);
  $("lightbox-close").addEventListener("click", (event) => {
    event.stopPropagation();
    closeLightbox();
  });
  $("preview-draw").addEventListener("click", drawPreview);
  $("preview-ai").addEventListener("click", requestPreviewAI);
  $("preview-question").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      drawPreview();
    }
  });
  $("card-modal-close").addEventListener("click", closeCardDetail);
  $("card-immersive").addEventListener("click", () => toggleCardImmersive());
  initStardustFeedback();
  initStatusPopover();
  applyPersonaCopy(state.activePersona);
  $("card-modal").addEventListener("click", (event) => {
    if (event.target === $("card-modal")) closeCardDetail();
  });
  $("card-modal-open").addEventListener("click", () => {
    if (state.cardDetail) openLightbox(state.cardDetail, state.detailUpright);
  });
  for (const button of $("card-orient").querySelectorAll("button")) {
    button.addEventListener("click", () => {
      const nextUpright = button.dataset.upright === "1";
      if (nextUpright === state.detailUpright) return;
      state.detailUpright = nextUpright;
      window.clearTimeout(cardOrientationTimer);
      const panel = $("card-modal").querySelector(".modal-panel");
      panel.classList.remove("orientation-shift");
      void panel.offsetWidth;
      panel.classList.add("orientation-shift");
      renderCardDetail();
      cardOrientationTimer = window.setTimeout(() => {
        panel.classList.remove("orientation-shift");
        cardOrientationTimer = 0;
      }, 620);
    });
  }
  $("connection-retry").addEventListener("click", retryConnection);
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!$("lightbox").classList.contains("hidden")) {
      closeLightbox();
      return;
    }
    if (!$("card-modal").classList.contains("hidden")) {
      if ($("card-modal").querySelector(".modal-panel").classList.contains("is-immersive")) {
        toggleCardImmersive(false);
        $("card-immersive").focus();
      } else {
        closeCardDetail();
      }
    }
  });

  const status = await connect();
  applyConnection(status);
  if (status.state === "degraded") renderConnectionEmpty();

  let lastState = connectionState();
  onConnectionChange(async (next, error) => {
    if (next === "degraded") {
      applyConnection({ state: next, error });
      clearHostData();
      lastState = next;
      return;
    }
    applyConnection({
      state: next,
      error,
      title: next === "connected" ? connectionTitle() : "",
    });
    if (lastState !== "connected" && next === "connected") {
      reloadVisiblePanel();
      await refresh();
    }
    lastState = next;
  });

  if (status.state === "connected" || status.state === "demo") {
    reloadVisiblePanel();
    await refresh();
  }
  // context 可能在 connect 返回与订阅之间到达
  if (status.state !== "connected" && connectionState() === "connected") {
    applyConnection({ state: "connected", title: connectionTitle() });
    reloadVisiblePanel();
    await refresh();
  }
}

boot();

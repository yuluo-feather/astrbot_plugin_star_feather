// 星羽秘典序幕：魔导书开合、动态页茬厚度、焦点陷阱与跳过策略。
import { $ } from "./dom.js";

const INTRO_SEEN_KEY = "star-feather:grimoire-intro-seen";
const INTRO_DISMISSED_KEY = "star-feather:grimoire-intro-dismissed";
const LEAF_DURATION = 680;
const LEAF_STAGGER = 145;
const LEAF_STEP = 1.6;
const LEAF_BASE_Z = 2.5;

let zTimers = [];
let thicknessRafId = 0;

function easeInOutCubic(t) {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

function cleanupIntroEffects() {
  for (const timer of zTimers) window.clearTimeout(timer);
  zTimers = [];
  if (thicknessRafId) {
    window.cancelAnimationFrame(thicknessRafId);
    thicknessRafId = 0;
  }
}

function markIntroSeen() {
  try { window.sessionStorage.setItem(INTRO_SEEN_KEY, "1"); }
  catch (_) { /* 宿主禁用存储时仍可正常使用页面 */ }
}

function initLeafStack(intro) {
  const book = intro.querySelector(".intro-book");
  const leaves = [...intro.querySelectorAll(".book-leaf")];
  if (!book || !leaves.length) return;
  book.style.setProperty("--leaf-count", String(leaves.length));
  book.style.setProperty("--turned", "0");
  leaves.forEach((leaf, index) => {
    const startZ = (leaves.length - 1 - index) * LEAF_STEP + LEAF_BASE_Z;
    leaf.dataset.side = "right";
    leaf.style.zIndex = String(leaves.length - index);
    leaf.style.transform = `translateZ(${startZ.toFixed(1)}px)`;
  });
}

function ensureLeafGlaze(intro) {
  for (const face of intro.querySelectorAll(".leaf-front, .leaf-back")) {
    if (face.querySelector(".leaf-glaze")) continue;
    const glaze = document.createElement("span");
    glaze.className = "leaf-glaze";
    glaze.setAttribute("aria-hidden", "true");
    face.append(glaze);
  }
}

function finishGrimoireIntro(intro) {
  if (intro.classList.contains("is-closed")) return;
  cleanupIntroEffects();
  markIntroSeen();
  intro.classList.add("is-closed");
  if (intro.open && typeof intro.close === "function") intro.close();
  else intro.removeAttribute("open");
  if (typeof intro.showModal !== "function") {
    for (const sibling of document.body.children) {
      if (sibling !== intro) sibling.inert = false;
    }
  }
  intro.inert = true;
  document.body.classList.remove("intro-active");
  const firstTab = document.querySelector(".tab.active");
  if (firstTab) firstTab.focus({ preventScroll: true });
}

export function closeGrimoireIntro({ skip = false, motionIsReduced } = {}) {
  const intro = $("grimoire-intro");
  if (!intro || !intro.open) return;
  const opening = intro.classList.contains("is-opening");
  if (opening && !skip) return;
  const book = intro.querySelector(".intro-book");
  const cover = intro.querySelector(".book-cover");
  const openButton = $("intro-open");
  if (!opening) {
    intro.classList.add("is-opening");
    if (openButton) openButton.disabled = true;
  }

  const reduced = typeof motionIsReduced === "function" ? motionIsReduced() : false;
  if (skip || reduced || !book || !cover || typeof book.animate !== "function") {
    cleanupIntroEffects();
    if (opening && typeof intro.getAnimations === "function") {
      intro.getAnimations({ subtree: true }).forEach((animation) => animation.cancel());
    }
    finishGrimoireIntro(intro);
    return;
  }

  const play = async () => {
    ensureLeafGlaze(intro);
    // 第一幕：只掀封面，合上时书脊位于封底与纸芯之间。
    const bookShift = book.animate([
      { transform: "rotateX(0deg) translateZ(0)" },
      { transform: "rotateX(3.5deg) translateZ(10px)", offset: .42 },
      { transform: "rotateX(0deg) translateZ(0)" },
    ], { duration: 1280, easing: "cubic-bezier(.2,.72,.18,1)", fill: "forwards" });
    book.style.setProperty("--turned", "0");

    await cover.animate([
      { transform: "translateZ(20px) rotateY(0deg)", boxShadow: "inset 0 0 0 5px rgba(210,183,130,.08)" },
      { transform: "translateZ(16px) rotateY(-94deg)", boxShadow: "inset -12px 0 22px rgba(0,0,0,.20)", offset: .54 },
      { transform: "translateZ(-7px) rotateY(-180deg)", boxShadow: "inset -22px 0 26px rgba(0,0,0,.34)" },
    ], { duration: 980, easing: "cubic-bezier(.22,.72,.16,1)", fill: "forwards" }).finished;

    cover.style.zIndex = "0";

    // 第二幕：双面纸页按物理堆叠顺序错峰连翻。
    const leaves = [...intro.querySelectorAll(".book-leaf")];
    const leafCount = leaves.length;
    const shadow = intro.querySelector(".flip-shadow i");
    if (shadow) {
      shadow.animate([
        { opacity: 0, transform: "translateX(120%)" },
        { opacity: .85, transform: "translateX(36%)", offset: .36 },
        { opacity: .55, transform: "translateX(-24%)", offset: .72 },
        { opacity: 0, transform: "translateX(-104%)" },
      ], {
        duration: LEAF_DURATION + (leafCount - 1) * LEAF_STAGGER + 120,
        easing: "cubic-bezier(.34,.1,.3,1)",
      });
    }

    // 动态厚度：以缓动曲线同步左右页茬厚度，并在退出/跳过时通过 cleanupIntroEffects 取消 rAF。
    const cascadeStart = performance.now();
    const cascadeDuration = Math.max(1, LEAF_DURATION + (leafCount - 1) * LEAF_STAGGER);
    const tickThickness = (now) => {
      if (!intro.open || intro.classList.contains("is-closed")) {
        thicknessRafId = 0;
        return;
      }
      const raw = Math.min(1, Math.max(0, (now - cascadeStart) / cascadeDuration));
      const eased = easeInOutCubic(raw);
      book.style.setProperty("--turned", (eased * leafCount).toFixed(2));
      if (raw < 1) {
        thicknessRafId = window.requestAnimationFrame(tickThickness);
      } else {
        thicknessRafId = 0;
      }
    };
    thicknessRafId = window.requestAnimationFrame(tickThickness);

    const leafTurns = leaves.map((leaf, index) => {
      const startZ = (leafCount - 1 - index) * LEAF_STEP + LEAF_BASE_Z;
      const endZ = index * LEAF_STEP + LEAF_BASE_Z;
      const peakBase = Math.max(startZ, endZ);
      const timing = {
        duration: LEAF_DURATION,
        delay: index * LEAF_STAGGER,
        easing: "cubic-bezier(.32,.62,.18,1)",
        fill: "forwards",
      };
      const timer = window.setTimeout(() => {
        if (!intro.classList.contains("is-closed")) {
          leaf.style.zIndex = String(index + 1);
        }
      }, index * LEAF_STAGGER + Math.round(LEAF_DURATION * 0.5));
      zTimers.push(timer);

      const frontGlaze = leaf.querySelector(".leaf-front .leaf-glaze");
      if (frontGlaze) {
        frontGlaze.animate([
          { opacity: 0 },
          { opacity: .82, offset: .38 },
          { opacity: .44, offset: .66 },
          { opacity: 0, offset: .86 },
        ], timing);
      }
      const backGlaze = leaf.querySelector(".leaf-back .leaf-glaze");
      if (backGlaze) {
        backGlaze.animate([
          { opacity: 0, offset: .3 },
          { opacity: .68, offset: .62 },
          { opacity: .3, offset: .84 },
          { opacity: 0 },
        ], timing);
      }
      return leaf.animate([
        { transform: `translateZ(${startZ}px) rotateY(0deg)` },
        { transform: `translateZ(${peakBase + 28}px) rotateY(-56deg)`, offset: .34 },
        { transform: `translateZ(${peakBase + 18}px) rotateY(-130deg)`, offset: .72 },
        { transform: `translateZ(${endZ}px) rotateY(-180deg)` },
      ], timing).finished;
    });

    try {
      await Promise.all(leafTurns);
    } finally {
      cleanupIntroEffects();
    }
    book.style.setProperty("--turned", String(leafCount));
    await bookShift.finished;

    intro.dataset.opened = "true";
    // 第三幕：仪式结束后淡出场景，落到已经存在的首页。
    await intro.animate([
      { opacity: 1, clipPath: "inset(0 0 0 0)" },
      { opacity: .96, offset: .48 },
      { opacity: 0, clipPath: "inset(8% 4% 8% 4% round 48px)" },
    ], { duration: 680, easing: "cubic-bezier(.65,0,.35,1)", fill: "forwards" }).finished;
    finishGrimoireIntro(intro);
  };

  play().catch(() => finishGrimoireIntro(intro));
}

export function initGrimoireIntro({ tabs, motionIsReduced }) {
  const intro = $("grimoire-intro");
  if (!intro) return;
  initLeafStack(intro);

  const params = new URLSearchParams(window.location.search);
  const deepLinked = tabs instanceof Set ? tabs.has(params.get("tab")) : false;
  let alreadySeen = false;
  let dismissedForever = false;
  try {
    alreadySeen = window.sessionStorage.getItem(INTRO_SEEN_KEY) === "1";
    dismissedForever = window.localStorage.getItem(INTRO_DISMISSED_KEY) === "1";
  } catch (_) { /* 宿主禁用存储时退回本次页面状态 */ }

  if (params.get("intro") === "skip" || deepLinked || alreadySeen || dismissedForever) {
    intro.classList.add("is-closed");
    intro.setAttribute("aria-hidden", "true");
    intro.inert = true;
    return;
  }

  document.body.classList.add("intro-active");
  intro.inert = false;
  if (typeof intro.showModal === "function") {
    intro.showModal();
  } else {
    intro.setAttribute("open", "");
    for (const sibling of document.body.children) {
      if (sibling !== intro) sibling.inert = true;
    }
  }
  const onSkip = () => closeGrimoireIntro({ skip: true, motionIsReduced });
  $("intro-open")?.addEventListener("click", () => closeGrimoireIntro({ motionIsReduced }));
  $("intro-skip")?.addEventListener("click", onSkip);
  $("intro-remember")?.addEventListener("click", () => {
    try { window.localStorage.setItem(INTRO_DISMISSED_KEY, "1"); } catch (_) {}
    onSkip();
  });
  intro.addEventListener("cancel", (event) => {
    event.preventDefault();
    onSkip();
  });
  intro.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    const focusable = [$("intro-open"), $("intro-skip"), $("intro-remember")]
      .filter((node) => node && !node.disabled);
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });
  if (typeof motionIsReduced === "function" && motionIsReduced()) {
    intro.classList.add("motion-reduced");
  }
  const initialFocus = $("intro-open");
  if (initialFocus) initialFocus.focus({ preventScroll: true });
}

export function replayGrimoireIntro() {
  try {
    window.sessionStorage.removeItem(INTRO_SEEN_KEY);
    window.localStorage.removeItem(INTRO_DISMISSED_KEY);
  } catch (_) {}
  const url = new URL(window.location.href);
  url.searchParams.delete("intro");
  url.searchParams.delete("tab");
  window.location.assign(url.toString());
}

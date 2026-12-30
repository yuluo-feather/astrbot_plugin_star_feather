// 星羽涟漪点击反馈引擎（DPR 自适应 Canvas · 零 DOM 抖动 · 空闲 0% CPU）
// 设计意象：
// - 月晕涟漪（径向柔光扩散环 + 极细星轨虚弧）
// - 四芒星辉（点击瞬间微旋绽放并柔和收束）
// - 羽屑微落（香槟金 / 月光银贝塞尔曲线羽片，随夜风轻摆）
// - 闪烁星尘（多尺寸柔光微粒）

import { drawStyledFeather } from "./feather-draw.js";

const REDUCED_QUERY = "(prefers-reduced-motion: reduce)";

const PRESETS = {
  soft: {
    duration: 560,
    maxRadius: 34,
    ringWidth: 1.5,
    starSize: 8,
    feathers: 1,
    motes: 5,
    goldRatio: 0.45,
    arcAlpha: 0.32,
  },
  card: {
    duration: 720,
    maxRadius: 52,
    ringWidth: 2,
    starSize: 12,
    feathers: 2,
    motes: 8,
    goldRatio: 0.65,
    arcAlpha: 0.48,
  },
  reveal: {
    duration: 840,
    maxRadius: 68,
    ringWidth: 2.2,
    starSize: 15,
    feathers: 3,
    motes: 11,
    goldRatio: 0.72,
    arcAlpha: 0.56,
  },
  ritual: {
    duration: 980,
    maxRadius: 88,
    ringWidth: 2.5,
    starSize: 18,
    feathers: 4,
    motes: 14,
    goldRatio: 0.85,
    arcAlpha: 0.66,
  },
};

function easeOutCubic(t) {
  return 1 - Math.pow(1 - t, 3);
}

function easeOutQuint(t) {
  return 1 - Math.pow(1 - t, 5);
}

function clamp01(value) {
  return Math.max(0, Math.min(1, value));
}

function drawFourPointStar(ctx, x, y, outerR, innerR, angle, color, alpha) {
  if (alpha <= 0.005 || outerR <= 0.2) return;
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.beginPath();
  for (let i = 0; i < 8; i += 1) {
    const r = i % 2 === 0 ? outerR : innerR;
    const a = (Math.PI / 4) * i;
    const px = Math.cos(a) * r;
    const py = Math.sin(a) * r;
    if (i === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  }
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.globalAlpha = alpha;
  ctx.fill();
  ctx.restore();
}

export class StarFeatherRipple {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.effects = [];
    this.rafId = 0;
    this.dpr = 1;
    this.width = 0;
    this.height = 0;
    this.reducedMotion = window.matchMedia(REDUCED_QUERY);
    this.enabled = true;

    this._onResize = () => this.resize();
    this._onPointerDown = (event) => this.handlePointerDown(event);
    this._onFrame = (now) => this.tick(now);

    this.resize();
    window.addEventListener("resize", this._onResize, { passive: true });
    document.addEventListener("pointerdown", this._onPointerDown, { passive: true });
  }

  resize() {
    if (!this.canvas || !this.ctx) return;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.width = window.innerWidth;
    this.height = window.innerHeight;
    this.canvas.width = Math.max(1, Math.round(this.width * this.dpr));
    this.canvas.height = Math.max(1, Math.round(this.height * this.dpr));
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
  }

  handlePointerDown(event) {
    if (!this.enabled || this.reducedMotion.matches) return;
    if (event.button !== 0) return;
    const rawTarget = event.target instanceof Element ? event.target : null;
    if (!rawTarget) return;
    if (rawTarget.closest("input, textarea, select, option, [contenteditable='true']")) return;

    const target = rawTarget.closest(
      "button, a, .card-cell, .pick-card, .spread-card, .spread-choice, .user, .spirit-badge",
    );
    if (target && target.matches(":disabled, [aria-disabled='true']")) return;

    let kind = "soft";
    if (target) {
      if (target.id === "preview-draw" || target.id === "hero-start" || target.id === "intro-open") {
        kind = "ritual";
      } else if (target.closest(".pick-card")) {
        kind = "reveal";
      } else if (target.closest(".card-cell, .spread-card, .spread-choice")) {
        kind = "card";
      }
    }
    this.emit(event.clientX, event.clientY, kind);
  }

  emit(x, y, kind = "soft") {
    if (!this.enabled || !this.ctx || this.reducedMotion.matches) return;
    const preset = PRESETS[kind] || PRESETS.soft;
    const now = performance.now();

    const motes = [];
    for (let i = 0; i < preset.motes; i += 1) {
      const baseAngle = (Math.PI * 2 * i) / preset.motes;
      const angle = baseAngle + (Math.random() - 0.5) * 0.55;
      const speed = preset.maxRadius * (0.55 + Math.random() * 0.85);
      const isGold = Math.random() < preset.goldRatio;
      motes.push({
        angle,
        dist: speed,
        size: 1.1 + Math.random() * 1.9,
        twinklePhase: Math.random() * Math.PI * 2,
        twinkleSpeed: 6 + Math.random() * 8,
        driftY: -6 + Math.random() * 16,
        color: isGold ? "#f2dfb0" : "#e3ebfc",
        delay: Math.random() * 0.08,
      });
    }

    const feathers = [];
    for (let i = 0; i < preset.feathers; i += 1) {
      const side = i % 2 === 0 ? 1 : -1;
      const angle = (Math.random() * Math.PI * 2);
      const travel = preset.maxRadius * (0.48 + Math.random() * 0.52);
      const isGold = i === 0 || Math.random() < preset.goldRatio;
      feathers.push({
        vx: Math.cos(angle) * travel,
        vy: Math.sin(angle) * travel * 0.65 - 12,
        gravity: 28 + Math.random() * 18,
        swayAmp: 6 + Math.random() * 8,
        swayFreq: 4 + Math.random() * 3,
        phase: Math.random() * Math.PI * 2,
        baseRot: side * (0.35 + Math.random() * 0.7),
        spin: side * (0.8 + Math.random() * 1.4),
        length: 11 + Math.random() * 6.5,
        variant: isGold ? "gold" : "silver",
        styleIndex: i % 2,
        delay: i * 0.035,
      });
    }

    this.effects.push({
      x,
      y,
      kind,
      preset,
      start: now,
      starRot: Math.random() * Math.PI * 0.5,
      arcStart: Math.random() * Math.PI * 2,
      motes,
      feathers,
    });

    // 防止连点堆积过多粒子
    if (this.effects.length > 10) {
      this.effects.splice(0, this.effects.length - 10);
    }

    if (!this.rafId) {
      this.rafId = window.requestAnimationFrame(this._onFrame);
    }
  }

  tick(now) {
    const ctx = this.ctx;
    if (!ctx) {
      this.rafId = 0;
      return;
    }

    ctx.clearRect(0, 0, this.width, this.height);
    const alive = [];

    for (const fx of this.effects) {
      const elapsed = now - fx.start;
      const p = clamp01(elapsed / fx.preset.duration);
      if (p >= 1) continue;
      alive.push(fx);
      this.renderEffect(ctx, fx, p);
    }

    this.effects = alive;
    if (this.effects.length > 0) {
      this.rafId = window.requestAnimationFrame(this._onFrame);
    } else {
      ctx.clearRect(0, 0, this.width, this.height);
      this.rafId = 0;
    }
  }

  renderEffect(ctx, fx, p) {
    const { x, y, preset } = fx;
    const ease = easeOutCubic(p);
    const easeFast = easeOutQuint(p);
    const radius = 6 + (preset.maxRadius - 6) * ease;
    const fade = Math.pow(1 - p, 1.45);

    // 1. 柔和月晕光环（羽化径向渐变，告别生硬实线边框）
    const glowR = radius * 1.15;
    const grad = ctx.createRadialGradient(x, y, Math.max(0.5, radius * 0.48), x, y, glowR);
    grad.addColorStop(0, "rgba(230, 210, 156, 0)");
    grad.addColorStop(0.62, `rgba(230, 210, 156, ${(0.18 * fade).toFixed(4)})`);
    grad.addColorStop(0.84, `rgba(220, 232, 252, ${(0.22 * fade).toFixed(4)})`);
    grad.addColorStop(1, "rgba(220, 232, 252, 0)");

    ctx.save();
    ctx.beginPath();
    ctx.arc(x, y, glowR, 0, Math.PI * 2);
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.restore();

    // 2. 极细星轨虚弧（双段不对称弧线，有天象仪的呼吸感）
    const arcAlpha = preset.arcAlpha * fade;
    if (arcAlpha > 0.01) {
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(fx.arcStart + p * 0.72);
      ctx.strokeStyle = `rgba(238, 222, 178, ${arcAlpha.toFixed(4)})`;
      ctx.lineWidth = Math.max(0.6, preset.ringWidth * 0.55 * (1 - p * 0.5));
      ctx.lineCap = "round";

      ctx.beginPath();
      ctx.arc(0, 0, radius, 0, Math.PI * 0.68);
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(0, 0, radius, Math.PI * 1.02, Math.PI * 1.62);
      ctx.stroke();

      if (fx.kind === "ritual" || fx.kind === "reveal") {
        const innerR = Math.max(4, radius * 0.64);
        ctx.strokeStyle = `rgba(218, 230, 252, ${(arcAlpha * 0.75).toFixed(4)})`;
        ctx.setLineDash([2, 6]);
        ctx.beginPath();
        ctx.arc(0, 0, innerR, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.restore();
    }

    // 3. 中心四芒星辉（前 65% 生命周期内闪烁绽放并收束）
    if (p < 0.72) {
      const sp = clamp01(p / 0.72);
      const starEnv = sp < 0.22 ? sp / 0.22 : Math.pow(1 - (sp - 0.22) / 0.78, 1.5);
      const starR = preset.starSize * (0.45 + 0.75 * easeFast) * (1 - sp * 0.35);
      drawFourPointStar(
        ctx,
        x,
        y,
        starR,
        starR * 0.22,
        fx.starRot + sp * 0.45,
        "#fff5dc",
        starEnv * 0.92,
      );
      // 交叉小银芒
      drawFourPointStar(
        ctx,
        x,
        y,
        starR * 0.62,
        starR * 0.14,
        fx.starRot + Math.PI / 4 - sp * 0.35,
        "#dce6fa",
        starEnv * 0.58,
      );
    }

    // 4. 闪烁星尘微粒
    for (const mote of fx.motes) {
      if (p < mote.delay) continue;
      const mp = clamp01((p - mote.delay) / (1 - mote.delay));
      const me = easeOutCubic(mp);
      const mx = x + Math.cos(mote.angle) * mote.dist * me;
      const my = y + Math.sin(mote.angle) * mote.dist * me + mote.driftY * mp * mp;
      const twinkle = 0.55 + 0.45 * Math.sin(mote.twinklePhase + mp * mote.twinkleSpeed);
      const alpha = Math.pow(1 - mp, 1.3) * twinkle * 0.92;
      if (alpha <= 0.01) continue;

      ctx.save();
      ctx.globalAlpha = alpha;
      ctx.fillStyle = mote.color;
      ctx.beginPath();
      ctx.arc(mx, my, mote.size * (1 - mp * 0.45), 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    // 5. 飘落金羽 / 月白羽屑
    for (const f of fx.feathers) {
      if (p < f.delay) continue;
      const fp = clamp01((p - f.delay) / (1 - f.delay));
      const fe = easeOutCubic(fp);
      const sway = Math.sin(f.phase + fp * f.swayFreq) * f.swayAmp * fp;
      const fxPos = x + f.vx * fe + sway;
      const fyPos = y + f.vy * fe + f.gravity * fp * fp;
      const rot = f.baseRot + f.spin * fp + Math.sin(f.phase + fp * f.swayFreq) * 0.25;
      const alpha = fp < 0.16 ? fp / 0.16 : Math.pow(1 - (fp - 0.16) / 0.84, 1.25);
      drawStyledFeather(ctx, fxPos, fyPos, f.length * 1.65 * (0.9 + fp * 0.22), rot, {
        variant: f.variant,
        styleIndex: f.styleIndex,
        alpha: alpha * 0.92,
        flutter: 0.72 + 0.28 * Math.cos(f.phase + fp * f.swayFreq * 1.2),
      });
    }
  }

  destroy() {
    if (this.rafId) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = 0;
    }
    window.removeEventListener("resize", this._onResize);
    document.removeEventListener("pointerdown", this._onPointerDown);
  }
}

let instance = null;

export function initRippleFeedback() {
  const canvas = document.getElementById("ripple-canvas");
  if (!canvas) return null;
  if (!instance) instance = new StarFeatherRipple(canvas);
  return instance;
}

export function emitRipple(x, y, kind = "soft") {
  instance?.emit(x, y, kind);
}

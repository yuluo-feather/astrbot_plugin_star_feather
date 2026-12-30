// 背景慢飘星羽层：低密度、极缓慢飘落的精致香槟金 / 月光银羽毛
// 使用 feather-draw.js 的离屏缓存纹理，带自然 S 轨迹摇摆与轻柔 3D 翻面起伏。
import { drawStyledFeather } from "../feather-draw.js";

export class AmbientFeathers {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.feathers = [];
    this.rafId = 0;
    this.lastTime = 0;
    this.width = 0;
    this.height = 0;
    this.dpr = 1;
    this.running = false;
    this.resize();
    this._seed();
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

  _createFeather(randomY = false) {
    const isGold = Math.random() < 0.62;
    const depth = 0.55 + Math.random() * 0.65; // 远近层次
    return {
      x: Math.random() * this.width,
      y: randomY ? Math.random() * this.height : -50 - Math.random() * 90,
      len: (32 + Math.random() * 24) * depth,
      vy: (9 + Math.random() * 11) * (0.7 + depth * 0.45),
      vx: -3 + Math.random() * 8,
      swayAmp: (18 + Math.random() * 22) * depth,
      swayFreq: 0.42 + Math.random() * 0.36,
      flutterFreq: 0.7 + Math.random() * 0.6,
      phase: Math.random() * Math.PI * 2,
      baseRot: (Math.random() - 0.5) * 1.1 - 0.25,
      rotAmp: 0.28 + Math.random() * 0.32,
      alpha: (0.24 + Math.random() * 0.28) * Math.min(1, depth + 0.15),
      variant: isGold ? "gold" : "silver",
      styleIndex: Math.random() < 0.5 ? 0 : 1,
    };
  }

  _seed() {
    const count = this.width < 680 ? 4 : 7;
    this.feathers = [];
    for (let i = 0; i < count; i += 1) {
      this.feathers.push(this._createFeather(true));
    }
  }

  start() {
    if (this.running || !this.ctx) return;
    this.running = true;
    this.lastTime = performance.now();
    const loop = (now) => {
      if (!this.running) return;
      const dt = Math.min(0.05, (now - this.lastTime) / 1000);
      this.lastTime = now;
      const t = now * 0.001;
      this._update(dt, t);
      this._draw(t);
      this.rafId = window.requestAnimationFrame(loop);
    };
    this.rafId = window.requestAnimationFrame(loop);
  }

  pause() {
    this.running = false;
    if (this.rafId) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = 0;
    }
  }

  stop() {
    this.pause();
    this.ctx?.clearRect(0, 0, this.width, this.height);
  }

  destroy() {
    this.stop();
    this.feathers = [];
  }

  _update(dt, t) {
    for (let i = 0; i < this.feathers.length; i += 1) {
      const f = this.feathers[i];
      f.y += f.vy * dt;
      f.x += (f.vx + Math.sin(t * f.swayFreq + f.phase) * f.swayAmp * 0.42) * dt;
      if (f.y > this.height + 70 || f.x < -90 || f.x > this.width + 90) {
        this.feathers[i] = this._createFeather(false);
      }
    }
  }

  _draw(t) {
    const ctx = this.ctx;
    if (!ctx) return;
    ctx.clearRect(0, 0, this.width, this.height);

    for (const f of this.feathers) {
      const rot = f.baseRot + Math.sin(t * f.swayFreq * 0.92 + f.phase) * f.rotAmp;
      const flutter = 0.62 + 0.38 * Math.cos(t * f.flutterFreq + f.phase * 1.3);
      const edgeFade = f.y < 70
        ? Math.max(0, f.y / 70)
        : f.y > this.height - 110
          ? Math.max(0, (this.height - f.y) / 110)
          : 1;
      const alpha = f.alpha * edgeFade;

      drawStyledFeather(ctx, f.x, f.y, f.len, rot, {
        variant: f.variant,
        styleIndex: f.styleIndex,
        alpha,
        flutter,
      });
    }
  }
}

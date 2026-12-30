// 精致手绘风格星羽绘制与离屏缓存模块
// 参考牌灵（本羽）logo.png 的香槟金羽与月光银羽结构：
// 1. 优雅弯曲、渐细的羽轴（含半透明羽根）
// 2. 基部轻盈绒羽 + 中段不对称分叉羽瓣与自然 V 型缺口（告别“树叶形”轮廓）
// 3. 柔和多段渐变着色 + 柔光边缘
// 4. 沿羽轴斜向延伸的细密弧形羽丝纹理
// 使用高分辨率离屏 Canvas 缓存，既保证细节锐利，又确保 60fps 流畅。

const PALETTES = {
  gold: {
    vaneStart: "rgba(255, 248, 224, 0.25)",
    vaneMid: "rgba(232, 210, 152, 0.88)",
    vaneEnd: "rgba(248, 236, 198, 0.96)",
    vaneEdge: "rgba(208, 178, 114, 0.65)",
    barbLight: "rgba(255, 250, 232, 0.42)",
    barbShade: "rgba(182, 152, 92, 0.36)",
    rachis: "rgba(255, 250, 234, 0.92)",
    rachisShade: "rgba(196, 168, 108, 0.55)",
    glow: "rgba(242, 222, 164, 0.34)",
  },
  silver: {
    vaneStart: "rgba(236, 242, 255, 0.22)",
    vaneMid: "rgba(212, 224, 248, 0.82)",
    vaneEnd: "rgba(244, 248, 255, 0.95)",
    vaneEdge: "rgba(164, 182, 220, 0.58)",
    barbLight: "rgba(255, 255, 255, 0.44)",
    barbShade: "rgba(138, 158, 198, 0.34)",
    rachis: "rgba(250, 252, 255, 0.92)",
    rachisShade: "rgba(156, 174, 214, 0.52)",
    glow: "rgba(216, 228, 252, 0.32)",
  },
};

const SPRITE_W = 220;
const SPRITE_H = 88;
const spriteCache = new Map();

function spineY(t) {
  // 轻微 S 型优雅弧度（t: 0=羽根, 1=羽尖）
  return Math.sin(t * Math.PI * 1.15 - 0.18) * 5.2 - (t - 0.5) * 2.2;
}

function vaneWidthTop(t) {
  if (t <= 0.12) return 0;
  const u = (t - 0.12) / 0.88;
  return Math.pow(Math.sin(u * Math.PI), 0.72) * 18.5 * (1 - u * 0.24);
}

function vaneWidthBottom(t) {
  if (t <= 0.14) return 0;
  const u = (t - 0.14) / 0.86;
  // 下羽瓣略宽，呈现自然不对称羽形
  return Math.pow(Math.sin(u * Math.PI), 0.78) * 22.0 * (1 - u * 0.18);
}

function buildFeatherSprite(variant = "gold", styleIndex = 0) {
  const key = `${variant}:${styleIndex}`;
  if (spriteCache.has(key)) return spriteCache.get(key);

  const canvas = document.createElement("canvas");
  canvas.width = SPRITE_W;
  canvas.height = SPRITE_H;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;

  const p = PALETTES[variant] || PALETTES.gold;
  const ox = 22;
  const oy = SPRITE_H * 0.52;
  const span = 178;

  // 不同变体有不同位置的自然羽瓣缺口
  const topNotches = styleIndex === 0
    ? [{ t: 0.44, depth: 0.56, w: 0.032 }, { t: 0.70, depth: 0.64, w: 0.028 }]
    : [{ t: 0.38, depth: 0.52, w: 0.03 }, { t: 0.62, depth: 0.68, w: 0.032 }, { t: 0.80, depth: 0.58, w: 0.024 }];

  const botNotches = styleIndex === 0
    ? [{ t: 0.35, depth: 0.60, w: 0.036 }, { t: 0.60, depth: 0.54, w: 0.032 }, { t: 0.82, depth: 0.66, w: 0.026 }]
    : [{ t: 0.48, depth: 0.62, w: 0.034 }, { t: 0.73, depth: 0.56, w: 0.03 }];

  const notchFactor = (t, notches) => {
    let f = 1;
    for (const n of notches) {
      const d = Math.abs(t - n.t);
      if (d < n.w) {
        const k = 1 - d / n.w;
        // 锐利 V 型羽瓣裂口
        f = Math.min(f, 1 - (1 - n.depth) * Math.pow(k, 1.45));
      }
    }
    return f;
  };

  // 构建带自然缺口与微锯齿的羽毛外轮廓
  const traceOutline = () => {
    ctx.beginPath();
    const steps = 96;
    const startT = 0.14;
    ctx.moveTo(ox + span * startT, oy + spineY(startT));

    // 上羽瓣（羽根 -> 羽尖）
    for (let i = 1; i <= steps; i += 1) {
      const t = startT + ((1 - startT) * i) / steps;
      const flutter = 1 + Math.sin(t * 44 + styleIndex) * 0.03;
      const w = vaneWidthTop(t) * notchFactor(t, topNotches) * flutter;
      const x = ox + span * t;
      const y = oy + spineY(t) - w;
      ctx.lineTo(x, y);
    }

    // 柔和圆尖过渡
    ctx.lineTo(ox + span + 2, oy + spineY(1));

    // 下羽瓣（羽尖 -> 羽根）
    for (let i = steps; i >= 0; i -= 1) {
      const t = startT + ((1 - startT) * i) / steps;
      const flutter = 1 + Math.cos(t * 39 + styleIndex * 2) * 0.032;
      const w = vaneWidthBottom(t) * notchFactor(t, botNotches) * flutter;
      const x = ox + span * t;
      const y = oy + spineY(t) + w;
      ctx.lineTo(x, y);
    }
    ctx.closePath();
  };

  // 1. 柔和外发光
  ctx.save();
  ctx.shadowColor = p.glow;
  ctx.shadowBlur = 12;
  traceOutline();
  const bodyGrad = ctx.createLinearGradient(ox + 18, oy - 16, ox + span, oy + 14);
  bodyGrad.addColorStop(0, p.vaneStart);
  bodyGrad.addColorStop(0.28, p.vaneMid);
  bodyGrad.addColorStop(0.76, p.vaneEnd);
  bodyGrad.addColorStop(1, "rgba(255, 252, 240, 0.92)");
  ctx.fillStyle = bodyGrad;
  ctx.fill();
  ctx.restore();

  // 2. 羽瓣内部细密斜向羽丝与明暗层次
  ctx.save();
  traceOutline();
  ctx.clip();

  // 下羽瓣微微压暗，做出立体折面感
  const shadeGrad = ctx.createLinearGradient(0, oy - 18, 0, oy + 22);
  shadeGrad.addColorStop(0, "rgba(255,255,255,0.16)");
  shadeGrad.addColorStop(0.48, "rgba(255,255,255,0.02)");
  shadeGrad.addColorStop(0.55, "rgba(28,36,62,0.10)");
  shadeGrad.addColorStop(1, "rgba(28,36,62,0.22)");
  ctx.fillStyle = shadeGrad;
  ctx.fillRect(0, 0, SPRITE_W, SPRITE_H);

  // 绘制两侧细密弧形羽丝（barbs）
  const barbCount = 34;
  ctx.lineCap = "round";
  for (let i = 0; i < barbCount; i += 1) {
    const t = 0.16 + (0.81 * i) / barbCount;
    const sx = ox + span * t;
    const sy = oy + spineY(t);
    const slant = 9 + t * 8;

    // 上羽丝（亮面）
    const topW = vaneWidthTop(t);
    if (topW > 1.2) {
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.quadraticCurveTo(sx + slant * 0.48, sy - topW * 0.56, sx + slant, sy - topW * 1.06);
      ctx.strokeStyle = i % 3 === 0 ? p.barbLight : p.barbShade;
      ctx.lineWidth = i % 4 === 0 ? 0.9 : 0.55;
      ctx.stroke();
    }

    // 下羽丝（微暗面）
    const botW = vaneWidthBottom(t);
    if (botW > 1.2) {
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.quadraticCurveTo(sx + slant * 0.46, sy + botW * 0.58, sx + slant * 1.02, sy + botW * 1.08);
      ctx.strokeStyle = i % 3 === 0 ? p.barbLight : p.barbShade;
      ctx.lineWidth = i % 4 === 0 ? 0.85 : 0.5;
      ctx.stroke();
    }
  }

  // 缺口边缘高光描边（增强层次感）
  traceOutline();
  ctx.strokeStyle = p.vaneEdge;
  ctx.lineWidth = 0.9;
  ctx.stroke();

  ctx.restore();

  // 3. 基部轻盈绒羽（detached fluffy down wisps）
  ctx.save();
  ctx.lineCap = "round";
  const downSeeds = [
    { t: 0.13, ang: -0.95, len: 13 },
    { t: 0.16, ang: -1.12, len: 15 },
    { t: 0.20, ang: -1.04, len: 12 },
    { t: 0.14, ang: 0.98, len: 14 },
    { t: 0.18, ang: 1.08, len: 16 },
    { t: 0.22, ang: 0.92, len: 11 },
  ];
  for (const d of downSeeds) {
    const sx = ox + span * d.t;
    const sy = oy + spineY(d.t);
    const ex = sx + Math.cos(d.ang) * d.len;
    const ey = sy + Math.sin(d.ang) * d.len;
    const cx = sx + Math.cos(d.ang * 0.65) * d.len * 0.55;
    const cy = sy + Math.sin(d.ang * 0.9) * d.len * 0.58;
    ctx.beginPath();
    ctx.moveTo(sx, sy);
    ctx.quadraticCurveTo(cx, cy, ex, ey);
    ctx.strokeStyle = p.vaneEnd;
    ctx.globalAlpha = 0.42;
    ctx.lineWidth = 0.9;
    ctx.stroke();
  }
  ctx.restore();

  // 4. 优雅渐细羽轴（从羽根 0 一路延伸到羽尖 1）
  ctx.save();
  ctx.lineCap = "round";
  const segs = 28;
  for (let i = 0; i < segs; i += 1) {
    const t0 = i / segs;
    const t1 = (i + 1) / segs;
    const x0 = ox + span * t0;
    const y0 = oy + spineY(t0);
    const x1 = ox + span * t1;
    const y1 = oy + spineY(t1);
    const width = Math.max(0.45, (1 - t0 * 0.86) * 2.35);

    ctx.beginPath();
    ctx.moveTo(x0, y0 + 0.5);
    ctx.lineTo(x1, y1 + 0.5);
    ctx.strokeStyle = p.rachisShade;
    ctx.lineWidth = width + 0.5;
    ctx.stroke();

    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.strokeStyle = p.rachis;
    ctx.lineWidth = width * 0.72;
    ctx.stroke();
  }
  ctx.restore();

  spriteCache.set(key, canvas);
  return canvas;
}

/**
 * 在目标 Canvas 上绘制一根带自然起伏感的精致星羽
 * @param {CanvasRenderingContext2D} ctx
 * @param {number} x - 中心 X
 * @param {number} y - 中心 Y
 * @param {number} length - 羽毛显示长度（px）
 * @param {number} angle - 旋转角度（弧度）
 * @param {object} options
 * @param {"gold"|"silver"} [options.variant="gold"]
 * @param {number} [options.styleIndex=0]
 * @param {number} [options.alpha=1]
 * @param {number} [options.flutter=1] - 3D 翻面压扁系数（0.35~1）
 */
export function drawStyledFeather(
  ctx,
  x,
  y,
  length,
  angle,
  { variant = "gold", styleIndex = 0, alpha = 1, flutter = 1 } = {},
) {
  if (alpha <= 0.005 || length <= 1) return;
  const sprite = buildFeatherSprite(variant, styleIndex % 2);
  if (!sprite) return;

  const drawW = length * 1.24;
  const drawH = (drawW * SPRITE_H) / SPRITE_W;

  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.scale(1, Math.max(0.28, flutter));
  ctx.globalAlpha = Math.max(0, Math.min(1, alpha));
  ctx.drawImage(sprite, -drawW * 0.5, -drawH * 0.52, drawW, drawH);
  ctx.restore();
}

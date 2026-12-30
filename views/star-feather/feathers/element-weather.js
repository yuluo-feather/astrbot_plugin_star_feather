// 观星大厅：今日星象元素分布条组件
import { el } from "./dom.js";

const ELEMENT_META = [
  ["major", "大阿卡纳", "elem-major"],
  ["wands", "火·权杖", "elem-wands"],
  ["cups", "水·圣杯", "elem-cups"],
  ["swords", "风·宝剑", "elem-swords"],
  ["pentacles", "土·星币", "elem-pentacles"],
];

export function buildElementWeather(elements) {
  const data = elements || {};
  const total = ELEMENT_META.reduce((acc, [key]) => acc + Number(data[key] || 0), 0);
  if (total <= 0) return null;

  const wrap = el("div", "element-weather");
  wrap.append(el("span", "element-weather-label", "今日星象气象"));
  const bar = el("div", "element-bar");
  const legend = el("div", "element-legend");

  for (const [key, label, cls] of ELEMENT_META) {
    const count = Number(data[key] || 0);
    if (count <= 0) continue;
    const pct = Math.max(4, Math.round((count / total) * 100));
    const seg = el("span", `element-seg ${cls}`);
    seg.style.width = `${pct}%`;
    seg.title = `${label}：${count} 张（${pct}%）`;
    bar.append(seg);

    const item = el("span", `element-item ${cls}`);
    item.append(el("i", "element-dot"), document.createTextNode(`${label} ${count}`));
    legend.append(item);
  }

  wrap.append(bar, legend);
  return wrap;
}

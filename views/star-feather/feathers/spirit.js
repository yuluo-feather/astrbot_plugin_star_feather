// 牌灵（本羽）人设与陪伴语模块
// 零新增后端接口：直接读取 overview.settings.persona 与 daily/detail.persona，
// 让顶栏、观星大厅、抽牌仪式与牌灵低语卡片都能自然呈现「本羽」的气质。
import { el } from "./dom.js";

export const SPIRIT_AVATAR_URL = "./assets/spirit.webp";

export const PERSONA_META = {
  tsundere: {
    label: "傲娇",
    tag: "本羽 · 傲娇",
    greeting: "哼，既然来找本羽了，就先把问题想清楚再抽牌。",
    idle: "牌已经替你理好了……才不是特意等你的呢。",
    shuffling: "别催别催，本羽正认真洗牌呢。",
    dealing: "接好啦，看清楚每一张牌的指向。",
    revealed: "名字是我起的，牌也是我解的。哼，还不错吧。",
    emptySpirit: "（本羽暂时没开口，晚点再来听听看。）",
  },
  gentle: {
    label: "温柔",
    tag: "本羽 · 温柔",
    greeting: "深呼吸一下，把此刻最在意的事轻轻告诉我吧。",
    idle: "选一个适合你的牌阵，我陪你慢慢看。",
    shuffling: "正在替你洗牌，让杂念随星光沉静下来。",
    dealing: "星辉落位了，请接收属于此刻的指引。",
    revealed: "每一张牌都在回应你的真诚，慢慢读就好。",
    emptySpirit: "（今日暂未留声，愿星光静静陪着你。）",
  },
  mystic: {
    label: "神秘",
    tag: "本羽 · 神秘",
    greeting: "月相已转，把未说出口的疑问交给星羽吧。",
    idle: "星轨静候你的叩问，择一牌阵以启镜面。",
    shuffling: "羽翼拂过暗夜，牌序正在重塑因果的影。",
    dealing: "尘埃落定，虚空已为你展开既定之图。",
    revealed: "答案早已写在星图背面，你只是恰好读见了它。",
    emptySpirit: "（星幕尚寂，回声尚未落下。）",
  },
  off: {
    label: "中立",
    tag: "牌灵 · 本羽",
    greeting: "选择牌阵，准备好后即可开启抽牌仪式。",
    idle: "在心中默念你的问题，点击开始抽牌。",
    shuffling: "正在洗牌中……",
    dealing: "正在逐张展开牌面……",
    revealed: "牌面已揭晓，点击任意卡牌可查看完整牌义。",
    emptySpirit: "（今天还没有牌灵的话）",
  },
  random: {
    label: "随机",
    tag: "牌灵 · 本羽",
    greeting: "今晚的本羽会用哪种语气回应你？抽一签就知道了。",
    idle: "选一个牌阵，准备好后把疑问交给星羽吧。",
    shuffling: "星羽正在为你洗牌，别眨眼。",
    dealing: "星光依次落位，牌面即将展开。",
    revealed: "签已落下，点开牌面还能细看正逆位牌义哦。",
    emptySpirit: "（今天还没有牌灵的话）",
  },
};

export function normalizePersona(value) {
  return Object.prototype.hasOwnProperty.call(PERSONA_META, value) ? value : "random";
}

export function getPersonaMeta(value) {
  return PERSONA_META[normalizePersona(value)];
}

export function getPersonaLabel(value) {
  return getPersonaMeta(value).label;
}

/**
 * 构建牌灵低语卡片（头像 + 本羽人设徽章 + 引文）
 */
export function buildSpiritWhisper(text, persona = "off", { compact = false } = {}) {
  const meta = getPersonaMeta(persona);
  const card = el("div", `spirit-whisper${compact ? " spirit-whisper--compact" : ""}`);

  const avatarWrap = el("span", "spirit-avatar-wrap");
  const img = document.createElement("img");
  img.src = SPIRIT_AVATAR_URL;
  img.alt = "牌灵本羽";
  img.className = "spirit-avatar";
  img.width = compact ? 36 : 44;
  img.height = compact ? 36 : 44;
  img.loading = "lazy";
  img.decoding = "async";
  avatarWrap.append(img);

  const body = el("div", "spirit-whisper-body");
  const head = el("div", "spirit-whisper-head");
  head.append(
    el("span", "spirit-whisper-name", "本羽低语"),
    el("span", "spirit-persona-chip", meta.label),
  );
  const quote = el("p", "spirit-whisper-text", text || meta.emptySpirit);
  body.append(head, quote);

  card.append(avatarWrap, body);
  return card;
}

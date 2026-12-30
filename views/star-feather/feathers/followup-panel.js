// WebUI 占卜预览：星羽追问面板组件
import { el } from "./dom.js";
import { makeThumb } from "./card-images.js";

export function buildFollowupPanel(preview, {
  aiEnabled,
  allowClarifier,
  onSubmit,
  onOpenCard,
}) {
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
      turnEl.append(el("div", "followup-q", item.question));
      if (item.clarifier && item.clarifier.id) {
        const cBtn = el("button", "followup-clarifier");
        cBtn.type = "button";
        cBtn.append(makeThumb(item.clarifier.id, item.clarifier.upright, 72, item.clarifier.cn));
        const meta = el("div", "followup-clarifier-meta");
        meta.append(el("span", "followup-clarifier-label", "补抽指示牌"));
        meta.append(el("strong", "", `${item.clarifier.cn} · ${item.clarifier.upright ? "正位" : "逆位"}`));
        cBtn.append(meta);
        cBtn.addEventListener("click", () =>
          onOpenCard(item.clarifier, { upright: Boolean(item.clarifier.upright) }));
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

  if (remaining > 0 && aiEnabled) {
    if (suggested.length) {
      const chips = el("div", "followup-chips");
      for (const s of suggested) {
        const chip = el("button", "followup-chip", s);
        chip.type = "button";
        chip.disabled = Boolean(preview.followupBusy);
        chip.addEventListener("click", () => {
          preview.followupDraft = s;
          onSubmit({
            question: s,
            drawClarifier: Boolean(allowClarifier && preview.followupDrawClarifier && !preview.clarifier),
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
    input.addEventListener("input", () => { preview.followupDraft = input.value; });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.isComposing) {
        event.preventDefault();
        onSubmit({
          question: input.value,
          drawClarifier: Boolean(allowClarifier && preview.followupDrawClarifier && !preview.clarifier),
        });
      }
    });

    const sendBtn = el("button", "primary followup-send");
    sendBtn.type = "button";
    sendBtn.disabled = Boolean(preview.followupBusy);
    sendBtn.textContent = preview.followupBusy ? "细看中…" : "追问";
    sendBtn.addEventListener("click", () => {
      onSubmit({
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

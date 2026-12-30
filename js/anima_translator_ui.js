/**
 * Anima 提示词翻译器 —— LoRA 触发词面板 + 控件/插槽中文名
 *
 * 在 AnimaPromptTranslator 节点上加一个按钮「📦 选择 LoRA / 触发词」，
 * 点开列出 loras 目录里的全部 LoRA，选中后读取训练元数据，
 * 展示触发词与训练标签（带中文释义），点击即可插入提示词。
 *
 * 数据接口（Python 侧注册）：
 *   GET  /anima-translator/loras            LoRA 文件列表
 *   GET  /anima-translator/lora?name=...    单个 LoRA 的触发词 / 训练标签
 *   POST /anima-translator/add_alias        写入词库
 */

import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODE_TYPES = new Set(["AnimaPromptTranslator", "AnimaTextDisplay"]);
const BUTTON_TYPES = new Set(["AnimaPromptTranslator"]);
const API = "/anima-translator";

// 节点控件的中文显示名（只改 label，不改 name —— name 是工作流契约）
const WIDGET_LABELS = {
  text: "中文描述",
  model: "目标模型",
  nsfw: "18+ 模式",
  weights: "标签加权",
  use_llm: "大模型补翻译",
  llm_mode: "翻译模式",
  max_tokens: "最大 Token",
  temperature: "温度",
  seed: "种子",
  llm_prompt: "自定义提示词模板",
  label: "显示标题",
  segment_mode: "分段翻译模式",
  seg_scene: "场景（背景）",
  seg_camera: "视角",
  seg_character: "角色（动作神态）",
  seg_clothes: "服装",
  seg_light: "光影",
};

const WIDGET_TIPS = {
  text: "输入中文画面描述",
  model: "anima=Danbooru 标签串；moss/K2=自然语言描述（对应各自模型风格）",
  nsfw: "打开后启用 NSFW 词条与提示词模板",
  weights: "输出 (tag:1.2) 权重写法",
  use_llm: "词库翻不出的残片交给工作流里的 CLIP 大模型翻译",
  llm_mode: "仅未识别片段：只翻词库没翻出的部分；整句补充：整句都发给大模型",
  max_tokens: "大模型最多生成多少 token",
  temperature: "0 为固定输出，越大越发散",
  seed: "大模型采样种子，固定值可复现",
  llm_prompt: "留空用内置模板，可用 {text} 占位",
  segment_mode: "打开后分别翻译下面五个输入框，再合成最终提示词",
  seg_scene: "环境与背景",
  seg_camera: "镜头角度、景别、构图",
  seg_character: "角色、发型表情、动作姿态",
  seg_clothes: "服装、配饰",
  seg_light: "光线、色调、氛围",
};

// 插槽显示名（只改显示，不改 name —— 工作流里的连线按 name 绑定）
const SLOT_LABELS = {
  clip: "CLIP 大模型",
  positive: "正面提示词",
  negative: "负面提示词",
  report: "翻译报告",
  text: "文本",
  label: "标签",
};

const SLOT_TIPS = {
  clip: "接到 CLIPLoader 输出；不接就纯词典翻译",
  positive: "连到正面 CLIPTextEncode 的 text",
  negative: "连到负面 CLIPTextEncode 的 text",
  report: "命中数、细节数、LLM 状态",
};

const CSS = `
.at-mask{position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:10000;display:flex;align-items:center;justify-content:center;}
.at-panel{width:min(860px,94vw);height:min(720px,90vh);display:flex;flex-direction:column;
  background:var(--comfy-menu-bg,#1e1e1e);color:var(--fg-color,#ddd);
  border:1px solid var(--border-color,#444);border-radius:10px;overflow:hidden;font-size:13px;}
.at-head{display:flex;align-items:center;gap:10px;padding:10px 14px;border-bottom:1px solid var(--border-color,#444);}
.at-head h3{margin:0;font-size:14px;font-weight:600;color:#e8c98a;}
.at-note{flex:1;font-size:12px;color:#9a9a9a;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.at-btn{border:1px solid var(--border-color,#555);background:transparent;color:var(--fg-color,#ccc);
  border-radius:7px;padding:6px 12px;cursor:pointer;font-size:12px;}
.at-btn:hover{border-color:#d9b36c;color:#e8c98a;}
.at-bar{display:flex;gap:8px;padding:10px 14px;border-bottom:1px solid var(--border-color,#333);}
.at-bar input{flex:1;background:#0f1114;color:#ddd;border:1px solid var(--border-color,#444);border-radius:7px;padding:6px 10px;font-size:12px;outline:none;}
.at-bar input:focus{border-color:#d9b36c;}
.at-bar select{flex:1;background:#0f1114;color:#ddd;border:1px solid var(--border-color,#444);border-radius:7px;padding:6px 8px;font-size:12px;}
.at-info{padding:8px 14px;font-size:12px;color:#9a9a9a;border-bottom:1px solid var(--border-color,#333);}
.at-info b{color:#d8d8d8;font-weight:500;}
.at-body{flex:1;overflow:auto;padding:10px 14px;display:flex;flex-direction:column;gap:12px;}
.at-sec{border:1px solid var(--border-color,#3a3a3a);border-radius:8px;padding:8px 10px;}
.at-sec-hd{display:flex;align-items:center;gap:8px;margin-bottom:6px;}
.at-sec-hd .t{font-weight:600;color:#e8c98a;font-size:12.5px;flex:1;}
.at-chips{display:flex;flex-wrap:wrap;gap:6px;}
.at-chip{border:1px solid var(--border-color,#555);background:rgba(255,255,255,.04);color:#ddd;
  border-radius:6px;padding:4px 9px;cursor:pointer;font-size:12px;line-height:1.35;text-align:left;}
.at-chip:hover{border-color:#d9b36c;color:#ffe3a3;}
.at-chip i{display:block;font-style:normal;font-size:11px;color:#9a9a9a;margin-top:1px;}
.at-empty{font-size:12px;color:#8a8a8a;}
.at-input{background:#0f1114;color:#ddd;border:1px solid var(--border-color,#444);border-radius:7px;padding:6px 10px;font-size:12px;outline:none;}
.at-input:focus{border-color:#d9b36c;}
`;

function injectCSS() {
  if (document.getElementById("at-style")) return;
  const s = document.createElement("style");
  s.id = "at-style";
  s.textContent = CSS;
  document.head.appendChild(s);
}

function escapeHtml(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function appendToNode(node, text) {
  if (!text) return;
  const w = (node.widgets || []).find((w) => w.name === "text");
  if (!w) return;
  const cur = String(w.value || "").trim();
  w.value = cur ? cur.replace(/[\s,，]+$/, "") + ", " + text : String(text);
  try { if (typeof w.callback === "function") w.callback(w.value); } catch (e) { /* ignore */ }
  node.setDirtyCanvas(true, true);
  if (app.graph) app.graph.setDirtyCanvas(true, true);
}

let maskEl = null;

function closePanel() {
  if (maskEl) {
    maskEl.remove();
    maskEl = null;
  }
}

async function openPanel(node) {
  injectCSS();
  closePanel();

  const mask = document.createElement("div");
  mask.className = "at-mask";
  mask.innerHTML = `
    <div class="at-panel">
      <div class="at-head">
        <h3>LoRA 触发词</h3>
        <span class="at-note" id="at-note">读取中…</span>
        <button class="at-btn" id="at-close">关闭</button>
      </div>
      <div class="at-bar">
        <input id="at-search" placeholder="筛选 LoRA 文件名…" />
        <select id="at-select"></select>
      </div>
      <div class="at-info" id="at-info"></div>
      <div class="at-body" id="at-body"></div>
    </div>`;
  document.body.appendChild(mask);
  maskEl = mask;

  const $ = (id) => mask.querySelector("#" + id);
  $("at-close").onclick = closePanel;
  mask.addEventListener("click", (e) => { if (e.target === mask) closePanel(); });
  const onKey = (e) => { if (e.key === "Escape") { closePanel(); document.removeEventListener("keydown", onKey); } };
  document.addEventListener("keydown", onKey);

  // ---- 列表 ----
  let all = [];
  try {
    const r = await api.fetchApi(API + "/loras", { cache: "no-store" });
    const j = await r.json();
    all = j.loras || [];
  } catch (e) {
    $("at-note").textContent = "读取 LoRA 列表失败";
    return;
  }
  if (!all.length) {
    $("at-note").textContent = "loras 目录为空";
    return;
  }

  const sel = $("at-select");
  const fill = (kw) => {
    const k = (kw || "").toLowerCase();
    const list = all.filter((n) => !k || n.toLowerCase().includes(k));
    sel.innerHTML = list.map((n) =>
      `<option value="${escapeHtml(n)}">${escapeHtml(n.split(/[\\/]/).pop())}</option>`).join("");
  };
  fill("");
  $("at-search").addEventListener("input", () => { fill($("at-search").value); loadLora(); });
  sel.addEventListener("change", () => loadLora());

  function chip(tag, cn) {
    const b = document.createElement("button");
    b.className = "at-chip";
    b.innerHTML = `${escapeHtml(tag)}${cn ? `<i>${escapeHtml(cn)}</i>` : ""}`;
    b.title = "点击插入到提示词";
    b.onclick = () => appendToNode(node, tag);
    return b;
  }

  function section(title, items, note) {
    // items: [{tag, cn}] 或 [{tag}]
    const sec = document.createElement("div");
    sec.className = "at-sec";
    const hd = document.createElement("div");
    hd.className = "at-sec-hd";
    hd.innerHTML = `<span class="t">${escapeHtml(title)}</span>` +
      `<button class="at-btn" data-act="all">全部插入</button>`;
    sec.appendChild(hd);

    const chips = document.createElement("div");
    chips.className = "at-chips";
    if (!items || !items.length) {
      const e = document.createElement("span");
      e.className = "at-empty";
      e.textContent = note || "（无）";
      chips.appendChild(e);
    } else {
      items.forEach((it) => chips.appendChild(chip(it.tag, it.cn)));
    }
    sec.appendChild(chips);

    hd.querySelector('[data-act="all"]').onclick = () => {
      const txt = (items || []).map((it) => it.tag).filter(Boolean).join(", ");
      if (txt) appendToNode(node, txt);
    };
    return sec;
  }

  function render(d) {
    $("at-info").innerHTML =
      `架构 <b>${escapeHtml(d.arch)}</b> · 底模 <b>${escapeHtml(d.base || "未知")}</b> · ` +
      `rank <b>${escapeHtml(d.rank || "?")}</b> · alpha <b>${escapeHtml(d.alpha || "?")}</b> · ` +
      `张量 <b>${d.tensor_count}</b> · ${d.size_mb} MB`;

    const body = $("at-body");
    body.innerHTML = "";

    // 触发词 = trigger_word + 角色标签
    const trigs = [];
    const seen = new Set();
    [...(d.triggers || []), ...(d.char_tags || [])].forEach((t) => {
      if (t && !seen.has(t)) { seen.add(t); trigs.push({ tag: t }); }
    });
    body.appendChild(section("触发词（训练预设）", trigs,
      d.has_meta ? "（此 LoRA 没写触发词，靠下面的训练标签激活）" : "（没有训练元数据）"));

    // 手动触发词（用于原 LoRA 没有触发词的情况）
    const manual = (d.manual_triggers || []).map((t) => ({ tag: t }));
    const manualSec = section("手动触发词（自己写，保存在本地）", manual, "（还没有手动触发词）");
    const editRow = document.createElement("div");
    editRow.className = "at-chips";
    editRow.style.marginTop = "6px";
    const inp = document.createElement("input");
    inp.className = "at-input";
    inp.style.flex = "1";
    inp.placeholder = "输入触发词，逗号分隔，如 si \(arknights\)";
    inp.value = (d.manual_triggers || []).join(", ");
    const saveBtn = document.createElement("button");
    saveBtn.className = "at-btn";
    saveBtn.textContent = "保存触发词";
    saveBtn.onclick = async () => {
      const words = inp.value.split(/[,，]/).map((x) => x.trim()).filter(Boolean);
      try {
        const r = await api.fetchApi(API + "/lora_trigger", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: d.name, triggers: words }),
        });
        const j = await r.json();
        if (j.ok) { $("at-note").textContent = "已保存手动触发词"; loadLora(); }
        else { $("at-note").textContent = "保存失败"; }
      } catch (e) { $("at-note").textContent = "保存失败"; }
    };
    editRow.appendChild(inp);
    editRow.appendChild(saveBtn);
    manualSec.appendChild(editRow);
    body.appendChild(manualSec);

    // 训练标签 + 中文
    const tags = (d.explained || []).map((e) => ({ tag: e.tag, cn: e.cn }));
    body.appendChild(section("训练标签（点击插入）", tags, "（没有训练标签库）"));

    // 词库行
    const sec = document.createElement("div");
    sec.className = "at-sec";
    sec.innerHTML = `<div class="at-sec-hd"><span class="t">写入本地词库</span></div>`;
    const row = document.createElement("div");
    row.className = "at-chips";
    const btn = document.createElement("button");
    btn.className = "at-btn";
    btn.textContent = "把当前 LoRA 写进词库（别名 = 文件名）";
    btn.onclick = async () => {
      const tag = (d.manual_triggers && d.manual_triggers[0]) ||
        (d.char_tags && d.char_tags[0]) ||
        (d.triggers && d.triggers[0]) ||
        (d.top_tags && d.top_tags[0]) || "";
      if (!tag) { $("at-note").textContent = "没有可写入的触发词"; return; }
      const alias = d.name.split(/[\\/]/).pop().replace(/\.safetensors$/i, "")
        .replace(/_/g, " ").trim();
      try {
        const r = await api.fetchApi(API + "/add_alias", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ alias, tag }),
        });
        const j = await r.json();
        $("at-note").textContent = j.added
          ? `✓ 已写入词库：${alias} → ${tag}`
          : `· 未写入（${j.reason || "已存在"}）`;
      } catch (e) {
        $("at-note").textContent = "写入词库失败";
      }
    };
    row.appendChild(btn);
    sec.appendChild(row);
    body.appendChild(sec);
  }

  async function loadLora() {
    const name = sel.value;
    if (!name) { $("at-body").innerHTML = ""; return; }
    $("at-note").textContent = "解析中…";
    let d;
    try {
      const r = await api.fetchApi(API + "/lora?name=" + encodeURIComponent(name), { cache: "no-store" });
      d = await r.json();
    } catch (e) {
      $("at-note").textContent = "解析请求失败";
      return;
    }
    if (d.error) {
      $("at-note").textContent = d.error;
      $("at-body").innerHTML = "";
      return;
    }
    $("at-note").textContent = "";
    render(d);
  }

  loadLora();
}



/* ── 预设面板 ─────────────────────────────────────────────── */

let presetMask = null;

function closePreset() {
  if (presetMask) { presetMask.remove(); presetMask = null; }
}

function insertText(node, text) {
  const w = (node.widgets || []).find((w) => w.name === "text");
  if (!w) return;
  const cur = String(w.value || "").trim();
  w.value = cur ? cur.replace(/[\s,，]+$/, "") + ", " + text : text;
  try { if (typeof w.callback === "function") w.callback(w.value); } catch (e) { /* ignore */ }
  node.setDirtyCanvas(true, true);
  if (app.graph) app.graph.setDirtyCanvas(true, true);
}

async function openPresetPanel(node) {
  injectCSS();
  closePreset();

  const mask = document.createElement("div");
  mask.className = "at-mask";
  mask.innerHTML = `
    <div class="at-panel" style="width:min(920px,94vw);height:min(760px,92vh)">
      <div class="at-head">
        <h3>🎭 预设场合</h3>
        <span class="at-note" id="pt-note">读取中…</span>
        <button class="at-btn" id="pt-new" title="把当前「中文描述」存成预设">＋ 保存当前为预设</button>
        <button class="at-btn" id="pt-close">关闭</button>
      </div>
      <div class="at-bar">
        <input id="pt-search" placeholder="筛选预设名 / 分类…" />
        <select id="pt-cat" style="flex:0 0 160px"><option value="">全部分类</option></select>
      </div>
      <div class="at-body" id="pt-body"></div>
      <div class="at-sec" id="pt-editor" style="margin:0 14px 12px;display:none">
        <div class="at-sec-hd">
          <span class="t" id="pe-title">新增预设</span>
          <button class="at-btn" id="pe-save">保存</button>
          <button class="at-btn" id="pe-cancel">取消</button>
        </div>
        <div style="display:flex;gap:8px;margin-bottom:8px">
          <input id="pe-name" class="at-input" placeholder="预设名称" style="flex:1" />
          <input id="pe-cat" class="at-input" placeholder="分类（默认：自定义）" style="flex:0 0 180px" />
        </div>
        <textarea id="pe-text" class="at-input" placeholder="中文描述" style="width:100%;height:80px;box-sizing:border-box"></textarea>
      </div>
    </div>`;
  document.body.appendChild(mask);
  presetMask = mask;

  const $ = (id) => mask.querySelector("#" + id);
  $("pt-close").onclick = closePreset;
  mask.addEventListener("click", (e) => { if (e.target === mask) closePreset(); });
  document.addEventListener("keydown", function onKey(e) {
    if (e.key === "Escape") { closePreset(); document.removeEventListener("keydown", onKey); }
  });

  let all = [];
  let editingId = null;

  async function reload() {
    try {
      const r = await api.fetchApi(API + "/presets", { cache: "no-store" });
      const j = await r.json();
      all = j.presets || [];
    } catch (e) {
      all = [];
    }
    // 重建分类下拉
    const catSel = $("pt-cat");
    const cur = catSel.value;
    catSel.innerHTML = '<option value="">全部分类</option>';
    [...new Set(all.map((p) => p.category || "其他"))].forEach((c) => {
      const o = document.createElement("option");
      o.value = c; o.textContent = c; catSel.appendChild(o);
    });
    if (cur) catSel.value = cur;
    render();
  }

  function render() {
    const kw = ($("pt-search").value || "").toLowerCase();
    const cat = $("pt-cat").value;
    const list = all.filter((p) => {
      if (cat && (p.category || "其他") !== cat) return false;
      if (kw && !((p.name || "").toLowerCase().includes(kw) || (p.text || "").toLowerCase().includes(kw))) return false;
      return true;
    });
    const body = $("pt-body");
    body.innerHTML = "";
    if (!list.length) {
      const e = document.createElement("div");
      e.className = "at-empty"; e.textContent = "没有匹配的预设";
      body.appendChild(e);
      return;
    }
    list.forEach((p) => {
      const sec = document.createElement("div");
      sec.className = "at-sec";
      const hd = document.createElement("div");
      hd.className = "at-sec-hd";
      const badge = p.custom ? '<span class="at-empty" style="color:#7aa2ff">自定义</span>' : "";
      hd.innerHTML = `<span class="t">${escapeHtml(p.name)}</span>
        <span class="at-empty">${escapeHtml(p.category || "")}</span>${badge}
        <button class="at-btn" data-act="use">填入中文框</button>
        <button class="at-btn" data-act="append">追加</button>`;
      if (p.custom) {
        hd.innerHTML += `<button class="at-btn" data-act="edit">编辑</button>
          <button class="at-btn" data-act="del">删除</button>`;
      }
      const desc = document.createElement("div");
      desc.className = "at-empty";
      desc.style.padding = "0 4px 4px";
      desc.style.whiteSpace = "pre-wrap";
      desc.textContent = p.text;
      sec.appendChild(hd);
      sec.appendChild(desc);
      hd.querySelector('[data-act="use"]').onclick = () => {
        const w = (node.widgets || []).find((w) => w.name === "text");
        if (w) {
          w.value = p.text;
          try { if (typeof w.callback === "function") w.callback(w.value); } catch (e) {}
          node.setDirtyCanvas(true, true);
          if (app.graph) app.graph.setDirtyCanvas(true, true);
        }
        $("pt-note").textContent = "已填入：" + p.name;
      };
      hd.querySelector('[data-act="append"]').onclick = () => {
        insertText(node, p.text);
        $("pt-note").textContent = "已追加：" + p.name;
      };
      const editBtn = hd.querySelector('[data-act="edit"]');
      if (editBtn) editBtn.onclick = () => openEditor(p);
      const delBtn = hd.querySelector('[data-act="del"]');
      if (delBtn) delBtn.onclick = async () => {
        await api.fetchApi(API + "/presets/delete", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: p.id }),
        });
        $("pt-note").textContent = "已删除：" + p.name;
        reload();
      };
      body.appendChild(sec);
    });
  }

  function openEditor(p) {
    editingId = p && p.id ? p.id : null;
    $("pe-title").textContent = editingId ? "编辑预设" : "新增预设";
    $("pe-name").value = p ? p.name : "";
    $("pe-cat").value = p ? (p.category || "") : "";
    $("pe-text").value = p ? (p.text || "") : "";
    $("pt-editor").style.display = "";
    $("pe-name").focus();
  }

  $("pt-new").onclick = () => {
    const w = (node.widgets || []).find((w) => w.name === "text");
    const cur = w ? String(w.value || "").trim() : "";
    openEditor(cur ? { name: "", category: "自定义", text: cur } : null);
  };
  $("pe-cancel").onclick = () => { $("pt-editor").style.display = "none"; editingId = null; };
  $("pe-save").onclick = async () => {
    const name = $("pe-name").value.trim();
    const text = $("pe-text").value.trim();
    const category = $("pe-cat").value.trim() || "自定义";
    if (!name || !text) { $("pt-note").textContent = "名称和描述都要填"; return; }
    try {
      await api.fetchApi(API + "/presets/save", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: editingId || "", name, text, category }),
      });
    } catch (e) {
      $("pt-note").textContent = "保存失败";
      return;
    }
    $("pt-editor").style.display = "none";
    editingId = null;
    $("pt-note").textContent = "已保存：" + name;
    reload();
  };

  $("pt-search").addEventListener("input", render);
  $("pt-cat").addEventListener("change", render);
  $("pt-note").textContent = "";
  reload();
}

function addButton(node) {
  if (node.__atLoraBtn) return;
  node.__atLoraBtn = true;
  const b = node.addWidget("button", "📦 选择 LoRA / 触发词", null, () => openPanel(node));
  b.serialize = false;
  b.tooltip = "选择 LoRA，提取训练集预设的触发词";
  const p = node.addWidget("button", "🎭 预设场合", null, () => openPresetPanel(node));
  p.serialize = false;
  p.tooltip = "从预设的中文描述里挑一个场景";
}


// ── 分段翻译模式的五个输入框：只在 segment_mode 打开时显示 ──────────
const SEG_WIDGETS = ["seg_scene", "seg_camera", "seg_character", "seg_clothes", "seg_light"];
const SEG_HIDE_KEYS = ["text", ...SEG_WIDGETS];   // 分段模式时隐藏全局 text

function applySegmentVisibility(node) {
  const wm = (node.widgets || []).find((w) => w.name === "segment_mode");
  const on = !!(wm && wm.value);
  for (const w of (node.widgets || [])) {
    if (SEG_WIDGETS.includes(w.name)) {
      w.hidden = !on;
    } else if (w.name === "text") {
      // 分段模式下隐藏「中文描述」，避免两个输入框同时出现
      w.hidden = on;
    }
  }
  // 重新排版
  if (typeof node.computeSize === "function") {
    const sz = node.computeSize();
    if (sz) node.size = [Math.max(node.size[0], sz[0]), sz[1]];
  }
  if (node.setDirtyCanvas) node.setDirtyCanvas(true, true);
  if (app.graph) app.graph.setDirtyCanvas(true, true);
}

function wireSegmentToggle(node) {
  const wm = (node.widgets || []).find((w) => w.name === "segment_mode");
  if (!wm || wm.__atSegWired) return;
  wm.__atSegWired = true;
  const orig = wm.callback;
  wm.callback = function (v) {
    const r = orig ? orig.apply(this, arguments) : undefined;
    applySegmentVisibility(node);
    return r;
  };
}

function localizeWidgets(node) {
  for (const w of (node.widgets || [])) {
    if (WIDGET_LABELS[w.name]) w.label = WIDGET_LABELS[w.name];
    if (WIDGET_TIPS[w.name]) w.tooltip = WIDGET_TIPS[w.name];
  }
}

function localizeSlots(node) {
  for (const slot of [...(node.inputs || []), ...(node.outputs || [])]) {
    const lb = SLOT_LABELS[slot.name];
    if (lb) {
      slot.label = lb;
      slot.localized_name = lb;
    }
    if (SLOT_TIPS[slot.name]) slot.tooltip = SLOT_TIPS[slot.name];
  }
}

app.registerExtension({
  name: "Anima.Translator.LoRAPanel",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (!NODE_TYPES.has(nodeData.name)) return;
    const onCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const r = onCreated ? onCreated.apply(this, arguments) : undefined;
      localizeWidgets(this);
      localizeSlots(this);
      if (BUTTON_TYPES.has(nodeData.name)) addButton(this);
      wireSegmentToggle(this);
      applySegmentVisibility(this);
      return r;
    };
    // 读取工作流时 inputs/outputs 会被重建，配置完再刷一次标签
    const onConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const r = onConfigure ? onConfigure.apply(this, arguments) : undefined;
      localizeWidgets(this);
      localizeSlots(this);
      wireSegmentToggle(this);
      applySegmentVisibility(this);
      return r;
    };
  },
});

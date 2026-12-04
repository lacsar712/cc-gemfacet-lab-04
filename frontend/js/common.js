/* 宝石切磨鉴证台 · 公共 */
window.GF = {
  LABELS: {
    id: "编号", stone_no: "原石号", origin: "产地", carat_raw: "原克拉", status: "状态", note: "备注",
    plan_no: "规划号", cut_style: "切向款式", rough_no: "粗磨号", grit: "砂轮目数",
    facet_no: "精琢号", face_count: "琢面数", clarity_no: "鉴级号", grade: "净度分",
    rank: "净度档", weigh_no: "复称号", carat_final: "终克拉", mount_no: "镶托号",
    mount_style: "镶托款式", cert_no: "证书号", created_at: "创建", updated_at: "更新", actor: "操作人",
  },
  STATUS_CLASS: {
    "已点收": "st-ok", "待点收": "st-warn",
    "正式切向": "st-ok", "试切": "st-warn",
    "粗磨完工": "st-ok", "粗磨中": "st-warn", "待开磨": "st-warn",
    "精琢齐": "st-ok", "精琢中": "st-warn",
    "净度已过": "st-ok", "待鉴": "st-warn", "退琢": "st-bad",
    "已复称": "st-ok", "未复称": "st-warn",
    "已出证": "st-ok", "草稿出证": "st-warn",
    "已封存": "st-ok", "草稿证书": "st-warn", "作废": "st-bad",
    "VVS": "st-ok", "VS": "st-warn", "SI": "st-warn", "FL": "st-ok", "待定": "st-warn", "退琢档": "st-bad",
  },
  STAGES: ["入库", "规划", "粗磨", "精琢", "鉴级", "复称", "出证", "封存"],
  NAV: [
    { href: "/stones", key: "stones", label: "原石入库", stage: 0 },
    { href: "/plans", key: "plans", label: "切向规划", stage: 1 },
    { href: "/roughs", key: "roughs", label: "粗磨台", stage: 2 },
    { href: "/facets", key: "facets", label: "精琢面", stage: 3 },
    { href: "/clarities", key: "clarities", label: "净度鉴级", stage: 4 },
    { href: "/carats", key: "carats", label: "克拉复称", stage: 5 },
    { href: "/mounts", key: "mounts", label: "镶托出证", stage: 6 },
    { href: "/certificates", key: "certificates", label: "证书封存", stage: 7 },
  ],
  esc(v) {
    return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
  },
  async api(method, url, body) {
    const opt = { method, headers: { "Content-Type": "application/json" }, credentials: "same-origin" };
    if (body !== undefined) opt.body = JSON.stringify(body);
    const res = await fetch(url, opt);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || data.message || res.statusText);
    return data;
  },
  flash(msg, bad) {
    const bar = document.getElementById("flash-bar");
    if (!bar) return;
    bar.textContent = msg;
    bar.classList.remove("hidden");
    bar.style.borderColor = bad ? "var(--bad)" : "var(--ok)";
  },
  renderNav(active) {
    const host = document.getElementById("gem-aside");
    if (!host) return;
    const stages = this.STAGES.map((s, i) =>
      `<span class="${this.NAV.find(n=>n.key===active)?.stage===i?"active":""}">${this.esc(s)}</span>`
    ).join("");
    const links = this.NAV.map((n) =>
      `<a class="${n.key===active?"active":""}" href="${n.href}">${this.esc(n.label)}</a>`
    ).join("");
    host.innerHTML = `<nav class="gem-rail-stage">${stages}</nav>` +
      `<nav class="gem-rail-nav"><span class="brand">切磨鉴证台</span>${links}<a href="#" id="btn-logout">退出</a></nav>`;
    document.getElementById("btn-logout")?.addEventListener("click", async (e) => {
      e.preventDefault();
      await this.api("POST", "/api/logout", {});
      location.href = "/login";
    });
  },
  async loadSession(active) {
    this.renderNav(active);
    const banner = document.getElementById("session-banner");
    try {
      const s = await this.api("GET", "/api/session");
      if (!s.ok) { location.href = "/login"; return null; }
      if (banner) banner.textContent = `${s.user.label}（${s.user.username}）· ${s.can_write ? "可写" : "只读"}`;
      if (!s.can_write) {
        document.querySelectorAll("[data-write-only]").forEach((el) => {
          el.disabled = true;
          if (el.tagName === "FORM") el.querySelectorAll("input,button").forEach((x) => { x.disabled = true; });
        });
      }
      return s;
    } catch (ex) {
      if (banner) banner.textContent = String(ex.message || ex);
      location.href = "/login";
      return null;
    }
  },
  renderTable(host, items, keys) {
    if (!host) return;
    if (!items?.length) { host.innerHTML = "<p class='muted'>暂无数据</p>"; return; }
    const ks = keys?.length ? keys : Object.keys(items[0]);
    const head = ks.map((k) => `<th>${this.esc(this.LABELS[k]||k)}</th>`).join("");
    const body = items.map((row) => `<tr>${ks.map((k) => {
      const v = row[k];
      if (k === "status" || k === "rank") return `<td><span class="${this.STATUS_CLASS[v]||""}">${this.esc(v)}</span></td>`;
      return `<td>${this.esc(v)}</td>`;
    }).join("")}</tr>`).join("");
    host.innerHTML = `<table class="data"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
  },
  async loadTriageHint(hostId) {
    const host = document.getElementById(hostId);
    if (!host) return;
    try {
      const data = await this.api("GET", "/api/gem/triage");
      const items = (data.items || []).slice(0, 5);
      if (!items.length) {
        host.innerHTML = "<p class='muted'>当前无琢链阻断原石</p>";
        return;
      }
      host.innerHTML = "<ul>" + items.map((it) =>
        `<li><strong>${this.esc(it.stone_no)}</strong> · ${it.blocker_count} 项阻断 · ${(it.top||[]).map((t)=>this.esc(t)).join("；")}</li>`
      ).join("") + "</ul>";
    } catch (ex) {
      host.innerHTML = `<p class='muted'>${this.esc(ex.message || ex)}</p>`;
    }
  },
  bindPage(cfg) {
    const run = async () => {
      await this.loadSession(cfg.active);
      const refresh = async () => {
        try {
          const data = await this.api("GET", cfg.apiBase);
          this.renderTable(document.getElementById("data-table"), data.items || [], cfg.preferredKeys);
          const box = document.getElementById("summary-box");
          if (box) box.textContent = JSON.stringify({ summary: data.summary, page: data.page }, null, 2);
          await this.loadTriageHint("triage-hint");
        } catch (ex) { this.flash(String(ex.message || ex), true); }
      };
      document.getElementById("btn-refresh")?.addEventListener("click", refresh);
      document.getElementById("btn-cross")?.addEventListener("click", async () => {
        const stone = document.getElementById("cross-stone")?.value?.trim();
        if (!stone) { this.flash("请填写原石号", true); return; }
        try {
          const data = await this.api("GET", `/api/stone/${encodeURIComponent(stone)}/cross`);
          const report = await this.api("GET", `/api/stone/${encodeURIComponent(stone)}/report`);
          const out = document.getElementById("cross-out");
          if (out) out.textContent = JSON.stringify({ cross: data, report }, null, 2);
        } catch (ex) { this.flash(String(ex.message || ex), true); }
      });
      document.getElementById("action-form")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const body = {};
        for (const [k, v] of fd.entries()) body[k] = (cfg.formMap && cfg.formMap[k]) ? cfg.formMap[k](v) : v;
        try {
          await this.api("POST", cfg.apiBase, body);
          this.flash("写入成功", false);
          e.target.reset();
          await refresh();
        } catch (ex) { this.flash(String(ex.message || ex), true); }
      });
      await refresh();
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run);
    else run();
  },
};

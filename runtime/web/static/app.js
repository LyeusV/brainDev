// LyeusV brain web view. No framework, no network outside this server. Every text from the brain is put in
// the page with textContent (never as HTML). Parts: Texts (TR/EN), Api, Theme, Views (one per panel), App.
"use strict";

// ---------- small DOM helper ----------
function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === undefined || child === null || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

function store(key, value) {  // per-browser conveniences only (theme, language, last panel)
  try {
    if (value === undefined) return localStorage.getItem("brainWeb." + key);
    localStorage.setItem("brainWeb." + key, value);
  } catch (e) { return null; }
  return null;
}

// ---------- texts ----------
const Texts = {
  all: {}, lang: "en",
  async load() {
    this.all = await (await fetch("/i18n.json", { credentials: "same-origin" })).json();
    const saved = store("lang");
    this.lang = saved && this.all[saved] ? saved : ((navigator.language || "").toLowerCase().startsWith("tr") ? "tr" : "en");
  },
  t(key, vars) {
    let s = (this.all[this.lang] || {})[key] ?? (this.all.en || {})[key] ?? key;
    for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll("{" + k + "}", String(v));
    return s;
  },
  toggle() {
    this.lang = this.lang === "tr" ? "en" : "tr";
    store("lang", this.lang);
  },
};
const t = (key, vars) => Texts.t(key, vars);

// ---------- server ----------
class ApiError extends Error {
  constructor(code, detail) { super(code); this.code = code; this.detail = detail || ""; }
}

const Api = {
  csrf: "",
  async call(method, path, body) {
    let response;
    try {
      response = await fetch(path, {
        method, credentials: "same-origin",
        headers: method === "POST" ? { "Content-Type": "application/json", "X-Brain-CSRF": this.csrf } : {},
        body: method === "POST" ? JSON.stringify(body || {}) : undefined,
      });
    } catch (e) { throw new ApiError("network"); }
    let data = null;
    try { data = await response.json(); } catch (e) { data = null; }
    if (!response.ok) throw new ApiError((data && data.error) || "other", data && data.detail);
    return data;
  },
  get(path) { return this.call("GET", path); },
  post(path, body) { return this.call("POST", path, body); },
};

function errorText(e) {
  const key = "error." + (e && e.code ? e.code : "other");
  const text = t(key) === key ? t("error.other") + ": " + (e && e.code) : t(key);
  return e && e.detail ? text + " (" + e.detail + ")" : text;
}

let toastTimer = 0;
function toast(message) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 5000);
}

// ---------- theme ----------
const Theme = {
  current() {
    const set = document.documentElement.dataset.theme;
    if (set) return set;
    return window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  },
  init() {
    const saved = store("theme");
    if (saved === "light" || saved === "dark") document.documentElement.dataset.theme = saved;
  },
  toggle() {
    const next = this.current() === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    store("theme", next);
  },
};

// ---------- shared view parts ----------
const fmt = (n) => (typeof n === "number" ? n.toLocaleString(Texts.lang === "tr" ? "tr-TR" : "en-US") : (n ?? ""));

function card(title, ...children) {
  return h("section", { class: "card" }, title ? h("h2", { text: title }) : null, ...children);
}

function emptyLine(key) { return h("p", { class: "muted", text: t(key || "empty") }); }

function notePreview(path) {  // a path button that opens the note's text below it
  const holder = h("div");
  const button = h("button", {
    type: "button", class: "linkButton path", text: path,
    onclick: async () => {
      if (holder.firstChild) { holder.replaceChildren(); return; }
      try {
        const note = await Api.get("/api/search?path=" + encodeURIComponent(path));
        holder.replaceChildren(
          note.truncated ? h("p", { class: "muted small", text: t("search.truncated") }) : "",
          h("pre", { class: "note", text: note.text }));
      } catch (e) { toast(errorText(e)); }
    },
  });
  return h("div", {}, button, holder);
}

function bar(value, limit) {
  const fill = h("span");
  fill.style.width = Math.min(100, Math.round((100 * value) / Math.max(1, limit))) + "%";
  return h("div", { class: "bar" + (value > limit ? " over" : "") }, fill);
}

// ---------- views: one per panel; render(data, app) -> Node ----------
const Views = {
  overview: {
    render(d, app) {
      const doc = d.doctor;
      const health = card(t("overview.health"),
        h("div", { class: "big", text: doc.needYou ? t("overview.needYou", { n: doc.needYou }) : t("overview.allFine") }),
        doc.items.length ? h("ul", { class: "list" }, doc.items.map((i) =>
          h("li", { class: "row" }, h("span", { class: "level " + i.level, text: i.level }), h("span", { class: "grow", text: i.message })))) : "",
        doc.more ? h("p", { class: "muted small", text: t("more", { n: doc.more }) + " · " + t("overview.doctorHint") }) : "");
      const today = d.today.items;
      return h("div", {},
        h("div", { class: "grid" },
          card(t("overview.brain"), h("div", { class: "big", text: d.brain }), h("div", { class: "muted small", text: t("overview.version") + " " + d.version })),
          card(t("overview.inbox"), h("div", { class: "big", text: String(d.inbox) }), h("div", { class: "muted small", text: t("overview.inboxCount", { n: d.inbox }) })),
          card(t("panel.tasks"), h("div", { class: "big", text: String(today.filter((i) => !i.done).length) }),
            h("div", { class: "muted small", text: t("tasks.open", { n: today.filter((i) => !i.done).length }) }))),
        health,
        card(t("overview.today"), today.length ? h("ul", { class: "list" }, today.map((i) =>
          h("li", { class: i.done ? "done" : "", text: (i.done ? "✓ " : "○ ") + i.text }))) : emptyLine("tasks.none"),
        h("p", {}, h("button", { type: "button", class: "ghost small", text: t("panel.tasks"), onclick: () => app.show("tasks") }))),
        card(t("overview.cards"), d.cards.length ? h("ul", { class: "list" }, d.cards.map((c) =>
          h("li", {}, h("div", { class: "row center" }, h("strong", { text: c.date + " " + c.time }),
            c.agent ? h("span", { class: "tag", text: c.agent }) : "", h("span", { class: "grow", text: c.topic })),
          h("div", { class: "muted small", text: c.text.split("\n").filter(Boolean).slice(0, 3).join(" · ") })))) : emptyLine()));
    },
  },

  tasks: {
    render(d, app) {
      const input = h("input", { type: "text", maxlength: "500", placeholder: t("tasks.placeholder"), "aria-label": t("tasks.placeholder") });
      const form = h("form", {
        class: "add",
        onsubmit: async (ev) => {
          ev.preventDefault();
          const text = input.value.trim();
          if (!text) return;
          try { app.draw("tasks", await Api.post("/api/tasks/add", { text })); } catch (e) { toast(errorText(e)); }
        },
      }, input, h("button", { type: "submit", text: t("tasks.add") }));
      if (app.readOnly) input.disabled = true;
      const days = d.days.map((day) => card(day.today ? t("tasks.today") + " · " + day.day : day.day,
        day.items.length ? h("ul", { class: "list" }, day.items.map((i) => {
          const box = h("input", { type: "checkbox", "aria-label": i.text });
          box.checked = i.done;
          box.disabled = app.readOnly;
          box.addEventListener("change", async () => {
            try {
              app.draw("tasks", await Api.post("/api/tasks/setDone", { day: day.day, line: i.line, text: i.text, done: box.checked }));
            } catch (e) { toast(errorText(e)); app.show("tasks"); }
          });
          return h("li", {}, h("label", { class: "row" }, box, h("span", { class: "grow" + (i.done ? " done" : ""), text: i.text })));
        })) : emptyLine("tasks.none"),
        h("div", { class: "path", text: day.path })));
      return h("div", {}, h("p", { class: "muted", text: t("tasks.open", { n: d.openCount }) }), app.readOnly ? "" : form, days);
    },
  },

  review: {
    render(d) {
      return h("div", {},
        card(t("review.inbox") + " (" + d.inbox.length + ")", d.inbox.length ? h("ul", { class: "list" }, d.inbox.map((i) =>
          h("li", {}, h("div", { class: "row center" }, h("strong", { class: "grow", text: i.title }),
            i.captured ? h("span", { class: "tag", text: t("review.captured") + " " + i.captured }) : ""), notePreview(i.path)))) : emptyLine()),
        card(t("review.threads") + " (" + d.threads.length + ")", d.threads.length ? h("ul", { class: "list" }, d.threads.map((th) =>
          h("li", {}, h("div", { class: "row center" }, h("strong", { class: "grow", text: th.topic }),
            th.status ? h("span", { class: "tag" + (th.stale ? " warn" : ""), text: th.status + (th.stale ? " · " + t("review.stale.tag") : "") }) : ""),
          th.next ? h("div", { class: "muted small", text: t("review.next") + ": " + th.next }) : ""))) : emptyLine()),
        card(t("review.due") + " (" + d.due.length + ")", d.due.length ? h("ul", { class: "list" }, d.due.map((n) =>
          h("li", {}, h("div", { class: "row center" }, h("strong", { class: "grow", text: n.title }),
            h("span", { class: "tag" + (n.late ? " warn" : ""), text: n.reviewAt + (n.late ? " · " + t("review.late", { n: n.late }) : "") })),
          notePreview(n.path)))) : emptyLine()),
        card(t("review.stale") + " (" + d.stale.length + ")", d.stale.length ? h("ul", { class: "list" }, d.stale.map((p) =>
          h("li", {}, h("div", { class: "row center" }, h("strong", { class: "grow", text: p.title }),
            h("span", { class: "tag warn", text: t("review.unchanged", { n: p.days }) })), notePreview(p.path)))) : emptyLine()));
    },
  },

  search: {
    query: "",
    load() { return Promise.resolve({ q: this.query, results: null }); },
    render(d, app) {
      const results = h("div");
      const input = h("input", { type: "search", placeholder: t("search.placeholder"), "aria-label": t("search.placeholder"), value: this.query });
      let timer = 0;
      const run = async () => {
        this.query = input.value.trim();
        if (this.query.length < 2) { results.replaceChildren(); return; }
        try {
          const r = await Api.get("/api/search?q=" + encodeURIComponent(this.query));
          if (r.q !== input.value.trim()) return;  // an older answer
          results.replaceChildren(card(t("search.results", { n: r.results.length }),
            r.results.length ? h("ul", { class: "list" }, r.results.map((x) =>
              h("li", {}, notePreview(x.path), h("div", { class: "small", text: x.snippet })))) : emptyLine("search.none"),
            r.more ? h("p", { class: "muted small", text: t("search.more") }) : ""));
        } catch (e) { toast(errorText(e)); }
      };
      input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 250); });
      setTimeout(() => { input.focus(); if (this.query) run(); }, 0);
      return h("div", {}, h("div", { class: "card" }, input), results);
    },
  },

  sessions: {
    render(d) {
      const entry = (head, tags, text, path) => h("li", {},
        h("div", { class: "row center" }, h("strong", { class: "grow", text: head }), tags),
        h("details", {}, h("summary", { class: "small", text: t("open") }), h("pre", { class: "note", text: text }), h("div", { class: "path", text: path })));
      return h("div", {},
        card(t("sessions.live") + " (" + d.live.length + ")", d.live.length ? h("ul", { class: "list" }, d.live.map((c) =>
          entry(c.date + " " + c.time + (c.topic ? " · " + c.topic : ""), c.agent ? h("span", { class: "tag", text: c.agent }) : "", c.text, c.path))) : emptyLine()),
        card(t("sessions.diary", { n: d.days }) + " (" + d.diary.length + ")", d.diary.length ? h("ul", { class: "list" }, d.diary.map((e) =>
          entry(e.date + " · " + e.heading, "", e.text, e.path))) : emptyLine()));
    },
  },

  usage: {
    render(d) {
      const start = d.sessionStart;
      const rows = d.items.slice().sort((a, b) => b.chars - a.chars).map((i) =>
        h("tr", {}, h("td", { text: t("loads." + i.loads) }),
          h("td", {}, i.item, i.trimmed ? h("span", { class: "tag warn", text: t("usage.trimmed") }) : "", i.largest ? h("span", { class: "tag", text: t("usage.largest") }) : ""),
          h("td", { class: "num", text: fmt(i.chars) }), h("td", { class: "num", text: fmt(i.tokens) })));
      const real = d.real;
      const avg = real.average || {};
      const keys = ["calls", "input", "cacheWrite", "cacheRead", "output", "firstInput", "brainTokens", "cost"];
      return h("div", {},
        h("div", { class: "grid" },
          card(t("usage.sessionStart"), h("div", { class: "big", text: t("tokens", { n: fmt(start.tokens) }) }),
            h("div", { class: "muted small", text: t("chars", { n: fmt(start.chars) }) + " · " + t("usage.estimate", { n: d.charsPerToken }) }),
            bar(start.chars, d.contextBudget))),
        card(t("usage.items"), h("div", { class: "tableWrap" }, h("table", {},
          h("thead", {}, h("tr", {}, h("th", { text: t("usage.loads") }), h("th", { text: t("usage.item") }),
            h("th", { class: "num", text: t("usage.chars") }), h("th", { class: "num", text: t("usage.tokens") }))),
          h("tbody", {}, rows)))),
        card(t("usage.real", { n: real.days }), real.sessions.length ? h("div", {},
          h("p", { class: "muted", text: t("usage.sessions", { n: real.sessions.length }) + " · " + t("usage.average") }),
          h("div", { class: "tableWrap" }, h("table", {}, h("tbody", {}, keys.filter((k) => avg[k] !== undefined && avg[k] !== null).map((k) =>
            h("tr", {}, h("td", { text: t("usage." + k) }), h("td", { class: "num", text: fmt(avg[k]) }))))))) : emptyLine("usage.noReal")));
    },
  },

  files: {
    render(d) {
      return h("div", {},
        card(t("files.folders"), h("div", { class: "tableWrap" }, h("table", {},
          h("thead", {}, h("tr", {}, h("th", { text: t("files.folder") }), h("th", { class: "num", text: t("files.notes") }), h("th", { class: "num", text: t("files.files") }))),
          h("tbody", {}, d.folders.map((f) => h("tr", {},
            h("td", {}, f.folder + "/", f.hidden ? h("span", { class: "tag", text: t("files.hidden") }) : ""),
            h("td", { class: "num", text: fmt(f.notes) }), h("td", { class: "num", text: fmt(f.files) }))))))),
        card(t("files.broken") + " (" + d.brokenLinks.length + ")", d.brokenLinks.length ? h("ul", { class: "list" },
          d.brokenLinks.map((m) => h("li", { class: "small", text: m }))) : emptyLine("files.noBroken")));
    },
  },

  memory: {
    render(d) {
      return h("div", {}, d.files.map((f) => card(f.title,
        h("div", { class: "row center small" },
          h("span", { class: "path grow", text: f.path }),
          f.exists ? h("span", { class: "tag", text: t("chars", { n: fmt(f.chars) }) }) : h("span", { class: "tag warn", text: t("memory.missing") }),
          f.limit ? h("span", { class: "tag" + (f.chars > f.limit ? " error" : ""), text: t("memory.limit", { n: fmt(f.limit) }) }) : "",
          f.exists ? h("span", { class: "tag " + (f.trimmed ? "warn" : "ok"), text: f.trimmed ? t("memory.trimmed") : t("memory.full") }) : ""),
        f.limit ? bar(f.chars, f.limit) : "",
        f.exists ? h("details", {}, h("summary", { class: "small", text: t("open") }), h("pre", { class: "note", text: f.text })) : "")));
    },
  },
};

// ---------- app ----------
const App = {
  panels: [], current: "", readOnly: false,
  async start() {
    Theme.init();
    await Texts.load();
    let status;
    try { status = await Api.get("/api/status"); } catch (e) { this.fatal(errorText(e)); return; }
    Api.csrf = status.csrf;
    this.readOnly = status.readOnly;
    this.status = status;
    this.panels = status.panels.filter((p) => Views[p]);
    document.getElementById("langButton").addEventListener("click", () => { Texts.toggle(); this.chrome(); this.show(this.current); });
    document.getElementById("themeButton").addEventListener("click", () => { Theme.toggle(); this.chrome(); });
    document.getElementById("stopButton").addEventListener("click", () => this.stop());
    window.addEventListener("hashchange", () => this.show(location.hash.slice(1)));
    this.chrome();
    setInterval(() => { if (document.visibilityState === "visible") Api.post("/api/ping").catch(() => {}); }, 5 * 60 * 1000);
    const first = location.hash.slice(1) || store("panel") || "overview";
    this.show(this.panels.includes(first) ? first : "overview");
  },
  chrome() {  // header, menu: everything outside the panel
    document.documentElement.lang = Texts.lang;
    document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
    document.getElementById("langButton").textContent = t("lang.switch");
    document.getElementById("themeButton").textContent = Theme.current() === "dark" ? t("theme.toLight") : t("theme.toDark");
    const s = this.status;
    document.getElementById("meta").textContent = [s.brain, "v" + s.version, s.readOnly ? t("readOnly") : "", t("idle", { n: s.idleMinutes })]
      .filter(Boolean).join(" · ");
    document.getElementById("menu").replaceChildren(...this.panels.map((p) =>
      h("a", { href: "#" + p, class: p === this.current ? "active" : "", text: t("panel." + p) })));
  },
  async show(name) {
    if (!this.panels.includes(name)) name = "overview";
    this.current = name;
    store("panel", name);
    if (location.hash.slice(1) !== name) history.replaceState(null, "", "#" + name);
    this.chrome();
    const main = document.getElementById("main");
    main.replaceChildren(h("p", { class: "muted", text: t("loading") }));
    try {
      const view = Views[name];
      const data = view.load ? await view.load() : await Api.get("/api/" + name);
      if (this.current === name) this.draw(name, data);
    } catch (e) {
      if (this.current === name) main.replaceChildren(h("p", { class: "muted", text: errorText(e) }));
    }
  },
  draw(name, data) {
    document.getElementById("main").replaceChildren(
      h("div", { class: "row center" }, h("h1", { class: "grow", text: t("panel." + name) }),
        Views[name].load ? "" : h("button", { type: "button", class: "ghost small", text: t("refresh"), onclick: () => this.show(name) })),
      Views[name].render(data, this));
  },
  async stop() {
    if (!confirm(t("stop.confirm"))) return;
    try { await Api.post("/api/stop"); } catch (e) { /* stopping: the answer may not come */ }
    this.fatal(t("stopped"));
  },
  fatal(message) {
    document.getElementById("main").replaceChildren(h("div", { class: "card" }, h("p", { text: message })));
  },
};

document.addEventListener("DOMContentLoaded", () => App.start());

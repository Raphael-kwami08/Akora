// Loads the page's <script> into a sandbox with a stand-in browser and a fake server.
// No dependencies: runs with `node --test` (Node 18+).
import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
export const PAGE = fs.readFileSync(path.join(here, "..", "index.html"), "utf8");
const SCRIPT = PAGE.match(/<script>([\s\S]*)<\/script>/)[1];

function el(id = "") {
  const attrs = {};
  return {
    id, dataset: {}, style: {}, value: "", textContent: "", innerHTML: "", hidden: false, disabled: false,
    classes: new Set(), listeners: {},
    classList: { add() {}, remove() {}, contains() { return false }, toggle(c, on) { on ? this.owner.classes.add(c) : this.owner.classes.delete(c) }, owner: null },
    setAttribute(k, v) { attrs[k] = v }, getAttribute(k) { return attrs[k] },
    addEventListener(t, f) { this.listeners[t] = f }, replaceChildren() { this.innerHTML = "" },
    querySelector() { return null }, querySelectorAll() { return [] }, closest() { return null },
    focus() { this.focused = true }, remove() {}, appendChild() {}, scrollIntoView() {},
  };
}
const mk = (id) => { const e = el(id); e.classList.owner = e; return e };

/** options.routes: { '/api/detect': async (body) => ({status, json, headers, blob}) ... } */
export async function loadPage({ routes = {}, storage = {}, hash = "" } = {}) {
  const els = new Map(), calls = [];
  const staticIds = new Set(["theme", "menuToggle", "mobileMenu", "modalWrap", "modal", "app"]);
  const app = mk("app"), modalBox = mk("modal");
  els.set("app", app); els.set("modal", modalBox);
  const live = () => app.innerHTML + modalBox.innerHTML + (els.get("toolStatus")?.innerHTML ?? "") + (els.get("recentList")?.innerHTML ?? "");
  const get = (id) => {
    if (!els.has(id)) {
      const present = staticIds.has(id) || live().includes(`id="${id}"`);
      if (!present) return null;
      els.set(id, mk(id));
    }
    return els.get(id);
  };
  const byClass = new Map();
  const document = {
    getElementById: get,
    querySelector(sel) {
      if (sel === "#app") return app;
      if (sel === "[data-choice]") return modalBox.innerHTML.includes("data-choice") ? mk("choice") : null;
      if (sel.startsWith(".") && live().includes(sel.slice(1))) { if (!byClass.has(sel)) byClass.set(sel, mk(sel)); return byClass.get(sel) }
      return null;
    },
    querySelectorAll() { return [] },
    createElement: (t) => mk(t), head: mk("head"), documentElement: mk("html"), title: "Akora",
    addEventListener() {},
  };
  const store = new Map(Object.entries(storage));
  const localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) };
  let blobCount = 0; const revoked = [];
  const fetchStub = async (url, opts = {}) => {
    const body = opts.body ? JSON.parse(opts.body) : undefined;
    calls.push({ url, body });
    const route = routes[url];
    if (!route) return { ok: false, status: 404, headers: { get: () => null }, json: async () => ({}), blob: async () => ({}) };
    const r = await route(body);
    if (r instanceof Error) throw r;
    const headers = r.headers || {};
    return { ok: (r.status ?? 200) < 400, status: r.status ?? 200,
      headers: { get: (n) => headers[n] ?? headers[n.toLowerCase()] ?? null },
      json: async () => r.json ?? {}, blob: async () => r.blob ?? { size: 10 } };
  };
  const ctx = {
    document, localStorage, fetch: fetchStub, console,
    window: { scrollTo() {}, addEventListener() {}, setTimeout },
    location: { hash, pathname: "/", search: "" }, history: { replaceState() {} },
    URL: { createObjectURL: () => `blob:test-${++blobCount}`, revokeObjectURL: (u) => revoked.push(u) },
    setTimeout, requestAnimationFrame: (f) => f(), Event: class {},
    decodeURIComponent, encodeURIComponent, Promise, Error, Array, Object, String, Number, JSON, Math,
  };
  ctx.window.document = document;
  vm.createContext(ctx);
  vm.runInContext(SCRIPT, ctx);
  await new Promise((r) => setTimeout(r, 15));          // let loadConfig() finish
  const run = (code) => vm.runInContext(code, ctx);
  const modals = [];
  ctx.modal = (title, body, actions) => { modals.push({ title, body, actions }) };
  return { ctx, run, els: { get, app, modalBox }, calls, modals, revoked, store,
           status: () => (get("toolStatus")?.innerHTML ?? "") };
}

export const ok = (json, extra = {}) => async () => ({ status: 200, json, ...extra });
export const err = (status, detail, headers = {}) => async () => ({ status, json: { detail }, headers });

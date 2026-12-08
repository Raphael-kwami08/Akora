import test from "node:test";
import assert from "node:assert/strict";
import { loadPage, ok, err, PAGE } from "./harness.mjs";

const speakRoute = () => async () => ({ status: 200, headers: { "Content-Type": "audio/wav" }, blob: { size: 44 } });
const base = (extra = {}) => ({
  "/api/features": ok({ provider: "mock", demo: false, dialogue: { enabled: false, languages: ["tw", "gaa"] } }),
  "/api/languages": ok({ languages: [], max_text_length: 500 }),
  "/api/voices": ok({ default: "female", voices: [{ id: "female" }, { id: "male" }] }),
  ...extra,
});
const detectAs = (action, extra = {}) => ok({ action, detected_language: null, confidence: 0.9, message: "msg", options: [], ...extra });
const CONFIG = ["/api/features", "/api/languages", "/api/voices"];
const actions = (p) => p.calls.map((c) => c.url).filter((u) => !CONFIG.includes(u));

test("text that matches the language goes straight to speech", async () => {
  const p = await loadPage({ routes: base({ "/api/detect": detectAs("speak", { detected_language: "tw" }), "/api/speak": speakRoute() }) });
  await p.ctx.detect("Me ma wo akye");
  assert.deepEqual(actions(p), ["/api/detect", "/api/speak"]);
  assert.deepEqual(p.calls.find((c) => c.url === "/api/detect").body, { text: "Me ma wo akye", selected_language: "tw" });
  assert.deepEqual(p.calls.find((c) => c.url === "/api/speak").body, { text: "Me ma wo akye", language: "tw", voice: "female" });
  const html = p.status();
  assert.match(html, /<audio controls src="blob:test-1">/);
  assert.match(html, /download="akora-tw-female\.wav"/);
  assert.match(html, /AI-generated speech/);
  assert.equal(p.run("state.clips.length"), 1);
  assert.equal(p.run("busy"), false);
});

test("the chosen voice and language are sent", async () => {
  const p = await loadPage({ storage: { "akora-voice": "male", "akora-lang": "Ga" },
    routes: base({ "/api/detect": detectAs("speak"), "/api/speak": speakRoute() }) });
  await p.ctx.detect("Ojekoo");
  assert.deepEqual(p.calls.find((c) => c.url === "/api/speak").body, { text: "Ojekoo", language: "gaa", voice: "male" });
  assert.match(p.status(), /akora-gaa-male\.wav/);
});

test("English is translated first, shown for review, and the edited text is what gets spoken", async () => {
  const p = await loadPage({ routes: base({
    "/api/detect": detectAs("translate_then_speak"),
    "/api/translate": ok({ translated_text: "Me ma wo akye <b>" }),
    "/api/speak": speakRoute() }) });
  await p.ctx.detect("Good morning");
  assert.deepEqual(p.calls.find((c) => c.url === "/api/translate").body, { text: "Good morning", source_language: "en", target_language: "tw" });
  const review = p.modals.at(-1);
  assert.equal(review.title, "Review your translation");
  assert.ok(review.body.includes("Me ma wo akye &lt;b&gt;"), "translation must be HTML-escaped inside the box");
  assert.ok(!review.body.includes("<b>"));
  assert.equal(p.calls.filter((c) => c.url === "/api/speak").length, 0, "no speech before the user approves");
  p.els.modalBox.innerHTML = review.body;                 // the spy captured the modal; render it into the stand-in
  p.els.get("translated").value = "  Me ma wo akye pa ara  ";
  await review.actions[0][1]();
  assert.deepEqual(p.calls.find((c) => c.url === "/api/speak").body, { text: "Me ma wo akye pa ara", language: "tw", voice: "female" });
});

test("a different Ghanaian language offers switch or translate", async () => {
  const p = await loadPage({ storage: { "akora-lang": "Ewe" }, routes: base({
    "/api/detect": detectAs("mismatch_prompt", { detected_language: "tw" }),
    "/api/translate": ok({ translated_text: "x" }), "/api/speak": speakRoute() }) });
  await p.ctx.detect("ɛte sɛn na wo ho te sɛn");
  const m = p.modals.at(-1);
  assert.equal(m.title, "Language doesn’t match");
  assert.match(m.body, /Twi/); assert.match(m.body, /Ewe/);
  assert.deepEqual([...m.actions.map((a) => a[0])], ["Switch to Twi", "Keep Ewe and translate"]);
  await m.actions[0][1]();                                    // switch
  assert.equal(p.run("state.lang"), "Twi");
  assert.equal(p.calls.at(-1).body.language, "tw");
  p.run("state.lang='Ewe'");
  await p.ctx.detect("ɛte sɛn na wo ho te sɛn");
  await p.modals.at(-1).actions[1][1]();                      // keep Ewe and translate
  assert.deepEqual(p.calls.filter((c) => c.url === "/api/translate").at(-1).body,
    { text: "ɛte sɛn na wo ho te sɛn", source_language: "tw", target_language: "ee" });
});

test("unclear text asks the user to confirm, with four choices", async () => {
  const p = await loadPage({ routes: base({ "/api/detect": detectAs("confirm_language", { message: "We could not identify the language." }),
    "/api/translate": ok({ translated_text: "t" }), "/api/speak": speakRoute() }) });
  await p.ctx.detect("zzz");
  const m = p.modals.at(-1);
  assert.equal(m.title, "Confirm the language");
  assert.deepEqual([...m.actions.map((a) => a[0])], ["This is Twi", "This is Ewe", "This is Ga", "This is English"]);
  await m.actions[0][1]();                                    // same as selected -> speak
  assert.ok(p.calls.some((c) => c.url === "/api/speak"));
  await m.actions[3][1]();                                    // English -> translate
  assert.ok(p.calls.some((c) => c.url === "/api/translate"));
  await m.actions[1][1]();                                    // Ewe while Twi selected -> mismatch prompt
  assert.equal(p.modals.at(-1).title, "Language doesn’t match");
});

test("server errors are shown plainly and the page recovers", async () => {
  const cases = [
    [err(429, "Too many requests. Please wait a moment and try again.", { "Retry-After": "42" }), /Please slow down[\s\S]*42 seconds/],
    [err(429, "Daily free limit reached. Please come back tomorrow.", { "Retry-After": "36000" }), /Daily free limit[\s\S]*10 hours/],
    [err(422, "Text is too long (600 characters). The limit is 500."), /Please check your text[\s\S]*too long/],
    [err(502, "The speech service is temporarily unavailable. Please try again."), /speech service is busy[\s\S]*temporarily unavailable/],
  ];
  for (const [route, pattern] of cases) {
    const p = await loadPage({ routes: base({ "/api/detect": detectAs("speak"), "/api/speak": route }) });
    await p.ctx.detect("Me ma wo akye");
    assert.match(p.status(), pattern);
    assert.match(p.status(), /class="status error"/);
    assert.equal(p.run("busy"), false, "the page must accept another request after an error");
    assert.equal(p.run("state.clips.length"), 0);
  }
});

test("an unreachable server explains how to open the page", async () => {
  const p = await loadPage({ routes: base({ "/api/detect": async () => new Error("network down") }) });
  await p.ctx.detect("Me ma wo akye");
  assert.match(p.status(), /Can’t reach Akora/);
  assert.match(p.status(), /localhost:8000/);
});

test("a second request while one is running is ignored", async () => {
  let release; const gate = new Promise((r) => (release = r));
  const p = await loadPage({ routes: base({
    "/api/detect": async () => { await gate; return { status: 200, json: { action: "speak", detected_language: "tw", confidence: 1, message: "", options: [] } } },
    "/api/speak": speakRoute() }) });
  const first = p.ctx.detect("Me ma wo akye");
  const second = p.ctx.detect("Me ma wo akye");
  release(); await Promise.all([first, second]);
  assert.equal(p.calls.filter((c) => c.url === "/api/detect").length, 1);
});

test("empty text does nothing", async () => {
  const p = await loadPage({ routes: base() });
  await p.ctx.detect("   ");
  assert.equal(p.calls.filter((c) => c.url === "/api/detect").length, 0);
});

test("only the voices the server offers are shown, and a saved choice is corrected", async () => {
  const p = await loadPage({ storage: { "akora-voice": "male" },
    routes: base({ "/api/voices": ok({ default: "female", voices: [{ id: "female" }] }) }) });
  assert.deepEqual([...p.run("offered")], ["female"]);
  assert.equal(p.run("state.voice"), "female");
  assert.equal(p.store.get("akora-voice"), "female");
  p.run("selectVoice('male')");                               // not offered: ignored
  assert.equal(p.run("state.voice"), "female");
});

test("the text limit comes from the server", async () => {
  const p = await loadPage({ routes: base({ "/api/languages": ok({ languages: [], max_text_length: 120 }) }) });
  assert.equal(p.run("MAX_CHARS"), 120);
  assert.equal(p.els.get("counter").textContent, "0 / 120");
});

test("demo mode shows its notice; a failing features request leaves everything working", async () => {
  const demo = await loadPage({ routes: base({ "/api/features": ok({ demo: true, dialogue: { enabled: false } }) }) });
  assert.equal(demo.run("demoMode"), true);
  const broken = await loadPage({ routes: { ...base(), "/api/features": async () => new Error("down") } });
  assert.equal(broken.run("demoMode"), false);
  assert.equal(broken.run("dialogueFeatureEnabled"), false);
});

test("recent clips are capped at six and their audio is released", async () => {
  const p = await loadPage({ routes: base({ "/api/detect": detectAs("speak"), "/api/speak": speakRoute() }) });
  for (let i = 0; i < 8; i++) await p.ctx.detect(`Me ma wo akye ${i}`);
  assert.equal(p.run("state.clips.length"), 6);
  assert.equal(p.revoked.length, 2, "the two oldest clips must be released");
  p.run("state.clips.splice(0).forEach(c=>URL.revokeObjectURL(c.url))");
  assert.equal(p.revoked.length, 8);
});

test("user text is escaped wherever it is shown", async () => {
  const evil = `<img src=x onerror=alert(1)>`;
  const p = await loadPage({ routes: base({ "/api/detect": detectAs("speak"), "/api/speak": speakRoute() }) });
  await p.ctx.detect(evil);
  assert.ok(!p.status().includes(evil));
  assert.match(p.status(), /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.ok(!(p.els.get("recentList")?.innerHTML ?? "").includes(evil));
});

test("the dialogue 'coming soon' page still works and never calls a speech endpoint", async () => {
  const p = await loadPage({ hash: "#/dialogue", routes: base() });
  assert.match(p.els.app.innerHTML, /Dialogue Studio is coming soon/);
  assert.equal(p.calls.filter((c) => c.url === "/api/speak" || c.url === "/api/detect").length, 0);
});

test("the copy no longer claims the page is an offline prototype", () => {
  for (const phrase of ["Translation is not connected", "no audio file is available", "No text is uploaded by this prototype",
                        "planned product", "Concept interface", "Prototype entries"]) {
    assert.ok(!PAGE.includes(phrase), phrase);
  }
});

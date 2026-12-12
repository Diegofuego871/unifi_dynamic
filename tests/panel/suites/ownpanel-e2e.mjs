// Eigenes Panel (2.21.0, HA ab 2026.9): Nachbau von ha-panel-custom mit
// embed_iframe und handle_safe_area (sim/own-frame.js). Prüft Abstände
// (Statusleiste, Home-Balken, Ränder im Querformat), den eigenen Menüknopf
// mit Mitteilungs-Punkt, die Fenster am Handy, das Aufwerten von vorab
// gesetzten Eigenschaften und dass das iframe-Panel (HA vor 2026.9) davon
// unberührt bleibt.
import { chromium } from "playwright-core";
import { launchOptions, outDir } from "../lib.mjs";

const OUT = outDir;
const BASE = "http://127.0.0.1:8950/ha-sim-dialog.html";
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  -> " + detail : ""}`);
};

const browser = await chromium.launch(launchOptions);
const PHONE = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, isMobile: true, hasTouch: true };
const DESKTOP = { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 };

async function open(query, ctxOpts = PHONE) {
  const ctx = await browser.newContext(ctxOpts);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  // Fehlende Dateien meldet das response-Ereignis mit Adresse (favicon.ico der Simulation zählt nicht)
  page.on("console", (m) => { if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) errors.push(m.text()); });
  page.on("response", (r) => { if (r.status() >= 400) errors.push(`${r.status()} ${r.url()}`); });
  await page.goto(`${BASE}?${query}`);
  const frame = await (await page.waitForSelector("#panel-frame")).contentFrame();
  await frame.waitForFunction(() => {
    const el = document.querySelector("unifi-dynamic-panel");
    return el && el.shadowRoot && el.shadowRoot.querySelectorAll("tbody tr[data-key]").length > 0;
  }, null, { timeout: 10000 });
  await page.waitForTimeout(250);
  const ev = (body) => frame.evaluate(new Function(`const el=document.querySelector("unifi-dynamic-panel");const r=el.shadowRoot;${body}`));
  return { ctx, page, frame, errors, ev };
}

// Zeile antippen wie am Handy (öffnet die Geräteansicht)
async function tapRow(page, ev) {
  const pt = await ev(`const td=r.querySelector('tbody tr[data-key] td:nth-child(3)'); td.scrollIntoView({block:"center"}); const b=td.getBoundingClientRect(); return {x:b.left+b.width/2, y:b.top+b.height/2};`);
  await page.waitForTimeout(400);
  const box = await (await page.$("#panel-frame")).boundingBox();
  await page.touchscreen.tap(box.x + pt.x, box.y + pt.y);
  await page.waitForTimeout(400);
}

const STATE = `
  const q = (s) => r.querySelector(s);
  const rect = (s) => q(s).getBoundingClientRect().toJSON();
  return {
    own: el.hasAttribute("own-head"), menu: el.hasAttribute("menu"),
    btn: getComputedStyle(q(".ha-menubar")).display === "flex" ? "grid" : "none", btnRect: rect(".ha-menu-btn"),
    has: q(".ha-menu-btn").classList.contains("has"),
    dot: getComputedStyle(q(".ha-menu-dot")).display, dotColor: getComputedStyle(q(".ha-menu-dot")).backgroundColor,
    brand: getComputedStyle(q(".brand-icon")).display,
    toolbar: rect(".toolbar"), content: rect(".content"),
    contentPb: parseFloat(getComputedStyle(q(".content")).paddingBottom),
    hostPad: getComputedStyle(el).padding,
    hostH: el.getBoundingClientRect().height, docH: document.documentElement.clientHeight,
    docScrollH: document.documentElement.scrollHeight,
    placeholder: q(".search").placeholder,
    label: q(".ha-menu-btn").getAttribute("aria-label"),
    docOverscroll: getComputedStyle(document.documentElement).overscrollBehaviorX,
    bodyOverscroll: getComputedStyle(document.body).overscrollBehaviorX,
  };`;

// --- 1. Handy (iPhone, Statusleiste 47px, Home-Balken 34px) ---------------
{
  const { ctx, page, errors, ev } = await open("own=1&inset=47,34&notes=1");
  const s = await ev(STATE);
  console.log("Handy:", JSON.stringify(s));
  check("Handy: eigenes Panel erkannt (own-head)", s.own);
  check("Handy: Menüknopf in eigener Leiste, Logo bleibt in der Werkzeugleiste (wie Device Panel)", s.menu && s.btn === "grid" && s.brand !== "none", `${s.btn}/${s.brand}`);
  check("Handy: Menüknopf mit 44px Trefferfläche", s.btnRect.width === 44 && s.btnRect.height === 44, JSON.stringify(s.btnRect));
  check("Handy: Menüknopf beschriftet (Deutsch)", s.label === "Seitenleiste von Home Assistant anzeigen", s.label);
  check("Handy: Werkzeugleiste unter der Leiste mit dem Menüknopf (47+44px)", s.toolbar.top === 91, `top=${s.toolbar.top}`);
  check("Handy: Dokument federt nicht nach (overscroll-behavior: none)", s.docOverscroll === "none" && s.bodyOverscroll === "none", `${s.docOverscroll}/${s.bodyOverscroll}`);
  check("Handy: Menüknopf direkt unter der Statusleiste, links", s.btnRect.top === 47 && s.btnRect.left === 2, JSON.stringify(s.btnRect));
  check("Handy: Panel füllt das ganze iframe, Dokument scrollt nicht", s.hostH === 844 && s.docH === 844 && s.docScrollH === 844, `${s.hostH}/${s.docH}/${s.docScrollH}`);
  check("Handy: Tabelle reicht bis an den unteren Rand", s.content.bottom === 844, `bottom=${s.content.bottom}`);
  check("Handy: Ende der Tabelle hält den Home-Balken frei (12+34px)", s.contentPb === 46, `pb=${s.contentPb}`);
  check("Handy: Punkt für offene Mitteilung sichtbar", s.has && s.dot === "block", `${s.has}/${s.dot}`);
  check("Handy: Farbe des Punkts aus HA übernommen (--accent-color)", s.dotColor === "rgb(255, 87, 34)", s.dotColor);
  check("Handy: Sprache aus hass", s.placeholder.startsWith("In allen"), s.placeholder);

  // Ganz nach unten scrollen: letzte Zeile über dem Home-Balken
  const last = await ev(`const c=r.querySelector(".content"); c.scrollTop=c.scrollHeight; const rows=r.querySelectorAll("tbody tr[data-key]"); return rows[rows.length-1].getBoundingClientRect().bottom;`);
  check("Handy: letzte Zeile ganz unten über dem Home-Balken", last <= 844 - 34, `bottom=${last}`);
  await ev(`r.querySelector(".content").scrollTop=0;`);

  // Alias-Spalte bleibt beim seitlichen Scrollen an ihrer Ruheposition
  // (2.21.3): kein Springen um den Rand von 12px, der Rand bleibt abgedeckt
  const side = await ev(`const c=r.querySelector(".content"); const td=()=>r.querySelector("tbody tr[data-key] td:first-child"); const th=()=>r.querySelector("thead tr.head-row th:first-child");
    c.scrollLeft=0; const rest=[td().getBoundingClientRect().left, th().getBoundingClientRect().left];
    c.scrollLeft=6; const small=[td().getBoundingClientRect().left, th().getBoundingClientRect().left];
    c.scrollLeft=300; const far=[td().getBoundingClientRect().left, th().getBoundingClientRect().left, c.scrollLeft];
    const shadow=getComputedStyle(td()).boxShadow; c.scrollLeft=0;
    return { rest, small, far, shadow };`);
  check("Handy: Alias-Spalte steht beim seitlichen Scrollen still (Rand 12px + Tabellenkante bleibt)",
    side.far[2] > 0 && [...side.rest, ...side.small, side.far[0], side.far[1]].every((x) => x === 13), JSON.stringify(side));
  check("Handy: Rand links der Alias-Spalte in Hintergrundfarbe abgedeckt", side.shadow.includes("rgb(17, 17, 17)"), side.shadow);

  // Mitteilungen: entfernt -> Punkt weg, neu -> Punkt wieder da
  await page.evaluate(() => window.__pushNotes({ type: "removed", notifications: { n1: {} } }));
  const off = await ev(`return r.querySelector(".ha-menu-btn").classList.contains("has")`);
  await page.evaluate(() => window.__pushNotes({ type: "added", notifications: { n2: { notification_id: "n2" } } }));
  const on = await ev(`return r.querySelector(".ha-menu-btn").classList.contains("has")`);
  check("Handy: Punkt folgt den Mitteilungen (entfernt, neu)", off === false && on === true, `${off}/${on}`);
  const subs = await page.evaluate(() => (window.__noteSubCalls || []).map((m) => m.type));
  check("Handy: genau ein Abo persistent_notification/subscribe", subs.length === 1 && subs[0] === "persistent_notification/subscribe", JSON.stringify(subs));

  // Menüknopf öffnet die Seitenleiste von HA (Ereignis an das Element, HA leitet weiter)
  await page.screenshot({ path: `${OUT}/e2e-own-phone.png` });
  const frameBox = await (await page.$("#panel-frame")).boundingBox();
  await page.touchscreen.tap(frameBox.x + s.btnRect.x + 22, frameBox.y + s.btnRect.y + 22);
  await page.waitForTimeout(100);
  const toggles = await page.evaluate(() => window.__menuToggles);
  check("Handy: Tipp auf Menüknopf sendet hass-toggle-menu an HA", toggles.length === 1 && toggles[0] === "hass-toggle-menu", JSON.stringify(toggles));

  // Geräteansicht: Blatt von unten, unter der Statusleiste, Knopfleiste über dem Home-Balken
  await tapRow(page, ev);
  const d = await ev(`const d=r.querySelector("dialog.device"); const a=d.querySelector(".dlg-actions"); const b=d.getBoundingClientRect();
    return { open: d.open, top: b.top, bottom: b.bottom, maxH: getComputedStyle(d).maxHeight, pb: a ? parseFloat(getComputedStyle(a).paddingBottom) : null };`);
  console.log("Geräteansicht:", JSON.stringify(d));
  check("Handy: Geräteansicht beginnt 44px unter der Statusleiste", d.open && Math.abs(d.top - (47 + 44)) < 1, JSON.stringify(d));
  check("Handy: Geräteansicht reicht bis an den unteren Rand", Math.abs(d.bottom - 844) < 1, `bottom=${d.bottom}`);
  check("Handy: Knopfleiste der Geräteansicht hält den Home-Balken frei (16+34px)", d.pb === 50, `pb=${d.pb}`);
  await page.screenshot({ path: `${OUT}/e2e-own-phone-device.png` });
  await ev(`r.querySelector("dialog.device").close();`);

  // Einstellungen: feste Höhe, nie über die Statusleiste
  await ev(`r.querySelector(".gear-btn").click();`);
  await page.waitForTimeout(400);
  const st = await ev(`const d=r.querySelector("dialog.settings"); const b=d.getBoundingClientRect(); return { open: d.open, top: b.top, h: b.height };`);
  check("Handy: Einstellungen 44px unter der Statusleiste bis an den Rand", st.open && Math.abs(st.top - 91) < 1 && Math.abs(st.h - (844 - 91)) < 1, JSON.stringify(st));
  await ev(`r.querySelector("dialog.settings").close();`);

  // Filter-Blatt
  await ev(`r.querySelector(".filter-btn").click();`);
  await page.waitForTimeout(300);
  const f = await ev(`const d=r.querySelector("dialog.filters"); const b=d.getBoundingClientRect(); return { open: d.open, top: b.top, bottom: b.bottom, pb: parseFloat(getComputedStyle(d).paddingBottom) };`);
  check("Handy: Filter-Blatt hält den Home-Balken frei (18+34px)", f.open && f.pb === 52 && Math.abs(f.bottom - 844) < 1, JSON.stringify(f));
  check("Handy: Filter-Blatt mind. 44px unter der Statusleiste", f.top >= 91 - 0.5, `top=${f.top}`);
  await ev(`r.querySelector("dialog.filters").close();`);

  // HA ersetzt hass bei jeder Änderung: Panel bleibt, kein zweites Abo
  await page.evaluate(() => {
    const ha = document.querySelector("home-assistant").hass;
    window.__setProps({ hass: { ...ha } });
  });
  await page.waitForTimeout(100);
  const subs2 = await page.evaluate(() => (window.__noteSubCalls || []).length);
  check("Handy: neues hass-Objekt ohne zweites Abo", subs2 === 1, `abos=${subs2}`);

  // Breite Ansicht laut HA (narrow=false, Seitenleiste angedockt): Knopf weg, Abo beendet
  await page.evaluate(() => window.__setNarrow(false));
  await page.waitForTimeout(100);
  const wide = await ev(`return { menu: el.hasAttribute("menu"), btn: getComputedStyle(r.querySelector(".ha-menubar")).display === "flex" ? "grid" : "none", brand: getComputedStyle(r.querySelector(".brand-icon")).display }`);
  const unsubs = await page.evaluate(() => window.__noteUnsubs);
  check("narrow=false: Menüknopf weg, Logo bleibt, Abo beendet", !wide.menu && wide.btn === "none" && wide.brand !== "none" && unsubs === 1, JSON.stringify({ ...wide, unsubs }));
  await page.evaluate(() => window.__setNarrow(true));
  await page.waitForTimeout(100);
  check("narrow=true: Menüknopf wieder da", await ev(`return el.hasAttribute("menu")`));

  check("Handy: keine Fehler", errors.length === 0, errors.join(" | "));
  await ctx.close();
}

// --- 2. Desktop: Menüknopf nur bei ausgeblendeter Seitenleiste ------------
{
  const { ctx, errors, ev } = await open("own=1&inset=0,0", DESKTOP);
  const s = await ev(STATE);
  check("Desktop angedockt: kein Menüknopf, Logo sichtbar", s.own && !s.menu && s.btn === "none" && s.brand !== "none", JSON.stringify({ menu: s.menu, btn: s.btn, brand: s.brand }));
  check("Desktop: Werkzeugleiste ganz oben (ohne Statusleiste)", s.toolbar.top === 0, `top=${s.toolbar.top}`);
  check("Desktop: kein Abo der Mitteilungen ohne Menüknopf", (await ctx.pages()[0].evaluate(() => (window.__noteSubCalls || []).length)) === 0);
  check("Desktop: keine Fehler", errors.length === 0, errors.join(" | "));
  await ctx.close();
}
{
  const { ctx, errors, ev } = await open("own=1&sidebar=always_hidden", DESKTOP);
  const s = await ev(STATE);
  check("Desktop Seitenleiste ausgeblendet: Menüknopf sichtbar", s.menu && s.btn === "grid", JSON.stringify({ menu: s.menu, btn: s.btn }));
  check("Desktop Seitenleiste ausgeblendet: keine Fehler", errors.length === 0, errors.join(" | "));
  await ctx.close();
}
for (const [query, name] of [["own=1&inset=47,34&kiosk=1", "Kioskmodus"], ["own=1&inset=47,34&hassidebar=1", "App zeigt Seitenleiste selbst"]]) {
  const { ctx, ev } = await open(query);
  const s = await ev(STATE);
  check(`${name}: kein Menüknopf`, s.own && !s.menu && s.btn === "none", JSON.stringify({ menu: s.menu, btn: s.btn }));
  await ctx.close();
}

// --- 3. Querformat: Ränder links und rechts -------------------------------
{
  const { ctx, errors, ev } = await open("own=1&inset=0,21,47,47", { viewport: { width: 844, height: 390 }, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
  const s = await ev(STATE);
  check("Querformat: Ränder links und rechts freigehalten (47px), oben kein Zusatzabstand", s.hostPad === "0px 47px", s.hostPad);
  check("Querformat: Werkzeugleiste beginnt nach dem linken Rand", s.toolbar.left === 47 && s.toolbar.right === 844 - 47, JSON.stringify(s.toolbar));
  check("Querformat: keine Fehler", errors.length === 0, errors.join(" | "));
  await ctx.close();
}

// --- 4. Eigenschaften vor dem Definieren des Elements gesetzt -------------
{
  const { ctx, page, errors, ev } = await open("own=1&inset=47,34&early=1");
  const s = await ev(STATE);
  const rows = await ev(`return r.querySelectorAll("tbody tr[data-key]").length`);
  check("Früh gesetzte Eigenschaften gehen durch die Setter (Daten geladen, Menüknopf da)", rows === 40 && s.menu && s.btn === "grid", JSON.stringify({ rows, menu: s.menu }));
  const own = await ev(`return ["hass","narrow","panel","route"].filter((k) => Object.prototype.hasOwnProperty.call(el, k) && (k === "hass" || k === "narrow"))`);
  check("Früh gesetzte Eigenschaften verdecken die Setter nicht mehr", own.length === 0, JSON.stringify(own));
  await page.evaluate(() => window.__setNarrow(false));
  check("Früh gesetzt: narrow wirkt danach über den Setter", !(await ev(`return el.hasAttribute("menu")`)));
  check("Früh gesetzt: keine Fehler", errors.length === 0, errors.join(" | "));
  await ctx.close();
}

// --- 5. iframe-Panel (HA vor 2026.9) bleibt wie bisher --------------------
{
  const { ctx, page, errors, ev } = await open("notes=1");
  const s = await ev(STATE);
  check("iframe-Panel: kein own-head, kein Menüknopf, Logo sichtbar", !s.own && !s.menu && s.btn === "none" && s.brand !== "none", JSON.stringify({ own: s.own, menu: s.menu, btn: s.btn, brand: s.brand }));
  check("iframe-Panel: kein Innenabstand am Element (auch kein Zusatzabstand oben)", s.hostPad === "0px", s.hostPad);
  check("iframe-Panel: Dokument federt nicht nach", s.docOverscroll === "none" && s.bodyOverscroll === "none", `${s.docOverscroll}/${s.bodyOverscroll}`);
  check("iframe-Panel: Tabellenende wie bisher (12px)", s.contentPb === 12, `pb=${s.contentPb}`);
  check("iframe-Panel: kein Abo der Mitteilungen", (await page.evaluate(() => (window.__noteSubCalls || []).length)) === 0);
  await tapRow(page, ev);
  const d = await ev(`const d=r.querySelector("dialog.device"); return { open: d.open, pb: parseFloat(getComputedStyle(d.querySelector(".dlg-actions")).paddingBottom) };`);
  check("iframe-Panel: Knopfleiste der Geräteansicht wie bisher (16px)", d.open && d.pb === 16, JSON.stringify(d));
  await ev(`r.querySelector("dialog.device").close(); r.querySelector(".gear-btn").click();`);
  await page.waitForTimeout(400);
  const st = await ev(`const d=r.querySelector("dialog.settings"); const b=d.getBoundingClientRect(); return { open: d.open, h: b.height, top: b.top, vh: window.innerHeight };`);
  check("iframe-Panel: Einstellungen wie bisher 92% hoch", st.open && Math.abs(st.h - st.vh * 0.92) < 1, JSON.stringify(st));
  await ev(`r.querySelector("dialog.settings").close();`);
  check("iframe-Panel: --warning-color aus HA übernommen", (await ev(`return document.documentElement.style.getPropertyValue("--warning-color")`)) === "#ff9800");
  check("iframe-Panel: keine Fehler", errors.length === 0, errors.join(" | "));
  await ctx.close();
}

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} bestanden`);
process.exit(failed.length ? 1 : 0);

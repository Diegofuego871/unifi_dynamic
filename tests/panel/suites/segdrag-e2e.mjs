// Reiterleisten mit gleitender Kapsel (2.22.0, wie in Alarmageddon, seg.js):
// Zähler/Filter in der Werkzeugleiste, Umschalter im Filter-Blatt, Reiter
// und Zeitraum im Statistik-Fenster. Tipp gleitet mit Nachfedern, der
// gewählte Reiter lässt sich mit dem Finger greifen und ziehen, Loslassen
// wählt den Reiter unter der Kapsel. Kurze, senkrechte und Maus-Gesten wählen
// nichts. Ein Neuzeichnen mitten in der Fahrt springt nicht zurück.
import { chromium } from "playwright-core";
import { launchOptions } from "../lib.mjs";

const J = JSON.stringify;
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  -> " + detail : ""}`);
};
const browser = await chromium.launch(launchOptions);

async function open(query, ctxOpts) {
  const ctx = await browser.newContext(ctxOpts);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) errors.push(m.text()); });
  await page.goto(`http://127.0.0.1:8950/ha-sim-dialog.html?${query}`);
  const frame = await (await page.waitForSelector("#panel-frame")).contentFrame();
  await frame.waitForFunction(() => document.querySelector("unifi-dynamic-panel")?.shadowRoot?.querySelectorAll("tbody tr[data-key]").length > 0, null, { timeout: 10000 });
  await page.waitForTimeout(300);
  const ev = (body) => frame.evaluate(new Function(`const el=document.querySelector("unifi-dynamic-panel");const r=el.shadowRoot;${body}`));
  const waitFor = async (body, ms = 3000) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (await ev(body)) return true;
      await page.waitForTimeout(40);
    }
    return false;
  };
  return { ctx, page, frame, errors, ev, waitFor };
}

const SEL = ":is(.on, .active)";
// Geste vom gewählten Reiter der Leiste `bar` zum Reiter `to` (oder um dx/dy); keep = nicht loslassen
const gesture = (s, bar, { to = null, dx = 0, dy = 0, type = "touch", keep = false }) => s.ev(`
  const b=r.querySelector(${J(bar)} + ' > button${SEL}'); const q=b.getBoundingClientRect(); const x0=q.left+q.width/2, y0=q.top+q.height/2;
  let W=${dx}, H=${dy};
  ${to ? `const t=r.querySelector(${J(to)}).getBoundingClientRect(); W=t.left+t.width/2-x0; H=t.top+t.height/2-y0;` : ""}
  const o=(x, y) => ({ bubbles: true, composed: true, pointerId: 21, pointerType: ${J(type)}, isPrimary: true, button: 0, clientX: x, clientY: y });
  b.dispatchEvent(new PointerEvent('pointerdown', o(x0, y0)));
  window.__sg={ o, x0, y0, W, H };
  for (let i=1; i<=8; i++) window.dispatchEvent(new PointerEvent('pointermove', o(x0 + W*i/8, y0 + H*i/8)));
  if (!${keep}) window.dispatchEvent(new PointerEvent('pointerup', o(x0 + W, y0 + H)));
  return 1`);
const release = (s) => s.ev("const g=window.__sg; window.dispatchEvent(new PointerEvent('pointerup', g.o(g.x0 + g.W, g.y0 + g.H))); return 1");
// Die Kapsel steht (nach dem Nachfedern) beim gewählten Reiter
const pillAtOn = (s, bar) => s.waitFor(`const b=r.querySelector(${J(bar)}); const p=b?.querySelector(':scope > .udc-pill'); const on=b?.querySelector(':scope > button${SEL}');
  if (!p || !on || b.hasAttribute('data-seg-hold')) return false; const m=new DOMMatrixReadOnly(getComputedStyle(p).transform);
  return Math.abs(m.m41 - on.offsetLeft) < 1.5 && Math.abs(p.offsetWidth - on.offsetWidth) < 1.5 && !p.getAnimations().length`, 4000);
const pillX = (s, bar) => s.ev(`return new DOMMatrixReadOnly(getComputedStyle(r.querySelector(${J(bar)} + ' > .udc-pill')).transform).m41`);
const onVal = (s, bar, attr) => s.ev(`return r.querySelector(${J(bar)} + ' > button${SEL}')?.dataset[${J(attr)}] || ''`);

const STATS = '[data-seg="stats"]';
const PHONE = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true };

// --- 1. Handy: Zähler in der Werkzeugleiste ---------------------------------
{
  const s = await open("own=1&inset=47,34", PHONE);
  const base = await s.ev(`const b=r.querySelector('${STATS}'); const p=b.querySelector(':scope > .udc-pill'); const on=b.querySelector(':scope > button${SEL}');
    return { pill: !!p, n: b.querySelectorAll(':scope > .udc-pill').length, on: on?.dataset.filter, bg: p && getComputedStyle(p).backgroundColor, btnBg: getComputedStyle(on).backgroundColor, touch: getComputedStyle(on).touchAction, aria: p?.getAttribute('aria-hidden') }`);
  check("Zähler: genau eine Kapsel beim gewählten Teil, Hintergrund nur an der Kapsel", base.pill && base.n === 1 && base.on === "all" && base.btnBg === "rgba(0, 0, 0, 0)" && base.bg !== "rgba(0, 0, 0, 0)" && base.aria === "true", J(base));
  check("Zähler: gewählter Teil waagrecht dem Finger (touch-action pan-y)", base.touch === "pan-y", base.touch);
  check("Zähler: Kapsel steht zu Beginn genau am gewählten Teil", await pillAtOn(s, STATS));

  // Tipp: Kapsel gleitet (Zwischenstand unterwegs), dann am Ziel
  const x0 = await pillX(s, STATS);
  await s.ev(`r.querySelector('${STATS} > button[data-filter="offline"]').click(); return 1`);
  await s.page.waitForTimeout(90);
  const mid = await s.ev(`const p=r.querySelector('${STATS} > .udc-pill'); return { x: new DOMMatrixReadOnly(getComputedStyle(p).transform).m41, to: r.querySelector('${STATS} > button[data-filter="offline"]').offsetLeft, go: p.classList.contains('go') }`);
  check("Zähler: Tipp lässt die Kapsel gleiten (unterwegs zwischen Start und Ziel)", mid.x > x0 + 10 && mid.x < mid.to - 5 && mid.go, J({ x0, ...mid }));
  check("Zähler: danach am neuen Teil", (await onVal(s, STATS, "filter")) === "offline" && (await pillAtOn(s, STATS)));
  // Nachfedern: Kurve mit Überschwingen
  check("Zähler: Kurve mit Nachfedern (cubic-bezier 0.3, 1.35, 0.5, 1)", (await s.ev(`return getComputedStyle(r.querySelector('${STATS} > .udc-pill')).transitionTimingFunction`)).includes("cubic-bezier(0.3, 1.35, 0.5, 1)"));

  // Ziehen: mitten in der Geste folgt die Kapsel, Reiter darunter leuchtet, gewählt ist noch nichts
  const p0 = await pillX(s, STATS);
  await gesture(s, STATS, { to: `${STATS} > button[data-filter="all"]`, keep: true });
  const g = await s.ev(`const b=r.querySelector('${STATS}'); const p=b.querySelector(':scope > .udc-pill');
    return { hold: b.hasAttribute('data-seg-hold'), drag: b.classList.contains('udc-seg-drag'), near: b.querySelector('.udc-seg-near')?.dataset.filter || '', x: new DOMMatrixReadOnly(getComputedStyle(p).transform).m41, to: b.querySelector('[data-filter="all"]').offsetLeft, on: b.querySelector(':scope > button${SEL}').dataset.filter, rows: el.shadowRoot.querySelectorAll('tbody tr[data-key]').length }`);
  check("Zähler: gegriffene Kapsel folgt dem Finger, Teil darunter leuchtet, noch nichts gewählt", g.hold && g.drag && g.near === "all" && g.x < p0 - 20 && Math.abs(g.x - g.to) < 30 && g.on === "offline" && g.rows === 6, J({ ...g, p0 }));
  await release(s);
  check("Zähler: losgelassen über \"Geräte\": alle gewählt, 40 Zeilen", await s.waitFor(`return r.querySelector('${STATS} > button${SEL}')?.dataset.filter === 'all' && r.querySelectorAll('tbody tr[data-key]').length === 40`));
  check("Zähler: Kapsel federt an den neuen Teil, nichts bleibt gehalten", await pillAtOn(s, STATS));

  // Weit über das Ende: der letzte Teil, Kapsel bleibt in der Leiste
  await gesture(s, STATS, { dx: 900 });
  check("Zähler: weit nach rechts gezogen: der letzte Teil (offline)", await s.waitFor(`return r.querySelector('${STATS} > button${SEL}')?.dataset.filter === 'offline'`));
  await pillAtOn(s, STATS);
  const inBar = await s.ev(`const b=r.querySelector('${STATS}'); const p=b.querySelector(':scope > .udc-pill'); const m=new DOMMatrixReadOnly(getComputedStyle(p).transform); return m.m41 + p.offsetWidth <= b.clientWidth + 1`);
  check("Zähler: Kapsel bleibt innerhalb der Leiste", inBar);

  // Nicht zu empfindlich
  await gesture(s, STATS, { dx: -5 });
  await s.page.waitForTimeout(150);
  check("Zähler: kurzes Zucken (5 px) ist kein Ziehen", (await onVal(s, STATS, "filter")) === "offline" && !(await s.ev(`return r.querySelector('${STATS}').hasAttribute('data-seg-hold')`)));
  await gesture(s, STATS, { dx: -200, type: "mouse" });
  await s.page.waitForTimeout(150);
  check("Zähler: mit der Maus zieht nichts", (await onVal(s, STATS, "filter")) === "offline");
  await gesture(s, STATS, { dx: -12, dy: -60 });
  await s.page.waitForTimeout(150);
  check("Zähler: zuerst senkrecht (Scrollen): kein Wechsel", (await onVal(s, STATS, "filter")) === "offline");
  await gesture(s, STATS, { dx: -200, keep: true });
  await s.ev("const g=window.__sg; for (let i=1; i<=8; i++) window.dispatchEvent(new PointerEvent('pointermove', g.o(g.x0 - 200 + 200*i/8, g.y0))); g.W=0; return 1");
  await release(s);
  check("Zähler: hin und zurück gezogen: bleibt, Kapsel kehrt zurück", (await onVal(s, STATS, "filter")) === "offline" && (await pillAtOn(s, STATS)));
  // Abgebrochene Geste wählt nichts
  await gesture(s, STATS, { to: `${STATS} > button[data-filter="online"]`, keep: true });
  await s.ev("const g=window.__sg; window.dispatchEvent(new PointerEvent('pointercancel', g.o(g.x0 + g.W, g.y0))); return 1");
  check("Zähler: abgebrochene Geste (pointercancel) wählt nichts, Kapsel federt zurück", (await onVal(s, STATS, "filter")) === "offline" && (await pillAtOn(s, STATS)));
  // Nach dem Ziehen: ein echter Klick auf denselben Teil kurz danach wird geschluckt (gehört zur Geste)
  await gesture(s, STATS, { to: `${STATS} > button[data-filter="online"]` });
  await s.waitFor(`return r.querySelector('${STATS} > button${SEL}')?.dataset.filter === 'online'`);
  check("Zähler: nach dem Loslassen genau ein Wechsel (online)", (await onVal(s, STATS, "filter")) === "online");

  // Nach dem Ziehen schickt der Browser oft keinen Klick: ein echter Tipp
  // gleich danach (unter 500 ms) auf einen anderen Teil derselben Leiste
  // muss trotzdem wirken (2.23.1, Befund aus /code-review)
  await pillAtOn(s, STATS);
  await gesture(s, STATS, { to: `${STATS} > button[data-filter="all"]` });
  const tp = await s.ev(`const q=r.querySelector('${STATS} > button[data-filter="offline"]').getBoundingClientRect(); return { x: q.left + q.width / 2, y: q.top + q.height / 2 }`);
  await s.page.touchscreen.tap(tp.x, tp.y);
  check("Zähler: echter Tipp gleich nach dem Ziehen wird nicht geschluckt", await s.waitFor(`return r.querySelector('${STATS} > button${SEL}')?.dataset.filter === 'offline'`, 1500), await onVal(s, STATS, "filter"));
  await pillAtOn(s, STATS);

  // --- Filter-Blatt (Fenster) ---------------------------------------------
  await pillAtOn(s, STATS);
  await s.ev(`r.querySelector('${STATS} > button[data-filter="online"]').click(); return 1`); // zurück auf alle
  await s.ev(`r.querySelector('.filter-btn').click(); return 1`);
  await s.page.waitForTimeout(400);
  const CONN = 'dialog.filters [data-seg="f-conn"]';
  check("Filter-Blatt: Kapsel beim gewählten Umschalter (Alle)", (await onVal(s, CONN, "value")) === "all" && (await pillAtOn(s, CONN)));
  await gesture(s, CONN, { to: `${CONN} > button[data-value="wired"]` });
  check("Filter-Blatt: von \"Alle\" nach \"Kabel\" gezogen (Blatt wird neu gezeichnet)", await s.waitFor(`return r.querySelector('${CONN} > button${SEL}')?.dataset.value === 'wired'`));
  check("Filter-Blatt: Kapsel steht danach bei \"Kabel\"", await pillAtOn(s, CONN));
  // Tipp im neu gezeichneten Blatt gleitet von der alten Lage (FLIP über Neuzeichnen)
  const SEEN = 'dialog.filters [data-seg="f-seen"]';
  await pillAtOn(s, SEEN);
  const s0 = await pillX(s, SEEN);
  await s.ev(`r.querySelector('${SEEN} > button[data-value="7d"]').click(); return 1`);
  await s.page.waitForTimeout(90);
  const sm = await s.ev(`const b=r.querySelector('${SEEN}'); const p=b.querySelector(':scope > .udc-pill'); return { x: new DOMMatrixReadOnly(getComputedStyle(p).transform).m41, to: b.querySelector('[data-value="7d"]').offsetLeft }`);
  check("Filter-Blatt: neu gezeichnet und trotzdem gleitend (nicht gesprungen)", sm.x > s0 + 10 && sm.x < sm.to - 5, J({ s0, ...sm }));
  await pillAtOn(s, SEEN);
  await s.ev(`r.querySelector('dialog.filters').close(); return 1`);
  check("Handy: keine Fehler", s.errors.length === 0, s.errors.join(" | "));
  await s.page.screenshot({ path: `${process.env.UDC_TEST_OUT || new URL("../output", import.meta.url).pathname}/e2e-segdrag-phone.png` });
  await s.ctx.close();
}

// --- 2. Statistik-Fenster: Reiter und Zeitraum, Neuzeichnen mitten in der Fahrt
{
  const s = await open("own=1&inset=47,34&ping=1", PHONE);
  await s.ev(`r.querySelector('tbody tr[data-key] td:nth-child(3)').click(); return 1`);
  await s.page.waitForTimeout(300);
  // Ein Client mit WLAN und Ping (Reiter: Verfügbarkeit, WLAN, Antwortzeit)
  const row = await s.ev(`const d=r.querySelector('dialog.device'); if (d.open) d.close(); const tr=[...r.querySelectorAll('tbody tr[data-key]')].find((t) => t.dataset.mac === 'aa:bb:cc:dd:ee:01'); tr.querySelector('td:nth-child(3)').click(); return !!tr`);
  await s.waitFor(`return r.querySelector('dialog.device').open && !!r.querySelector('dialog.device [data-dlg="stat"][data-kind="avail"]')`);
  await s.ev(`r.querySelector('dialog.device [data-dlg="stat"][data-kind="avail"]').click(); return 1`);
  const TABS = 'dialog.stat-dlg [data-seg="stat-tabs"]';
  const RANGE = 'dialog.stat-dlg [data-seg="range"]';
  const ok = await s.waitFor(`return r.querySelector('dialog.stat-dlg').open && !!r.querySelector('${TABS} > button.on') && !!r.querySelector('${RANGE} > button${SEL}')`, 5000);
  check("Statistik: Reiter und Zeitraum mit Kapsel", row && ok && (await pillAtOn(s, TABS)) && (await pillAtOn(s, RANGE)));
  // Zeitraum: Tipp zeichnet das Fenster sofort neu (und nochmals, wenn die Daten kommen)
  await s.page.evaluate(() => { window.__historyDelay = 120; });
  const r0 = await pillX(s, RANGE);
  await s.ev(`window.__pills = new Set([r.querySelector('${RANGE} > .udc-pill')]); r.querySelector('${RANGE} > button[data-range="30d"]').click(); return 1`);
  const xs = [];
  for (let i = 0; i < 8; i++) {
    await s.page.waitForTimeout(35);
    xs.push(await s.ev(`const p=r.querySelector('${RANGE} > .udc-pill'); if (p) window.__pills.add(p); return p ? Math.round(new DOMMatrixReadOnly(getComputedStyle(p).transform).m41) : -1`));
  }
  const redrawn = await s.ev("return window.__pills.size");
  const to = await s.ev(`return r.querySelector('${RANGE} > button[data-range="30d"]').offsetLeft`);
  const back = xs.some((x, i) => i > 0 && x < xs[i - 1] - 2 && xs[i - 1] < to - 2);
  check("Zeitraum: Leiste wurde während der Fahrt neu gezeichnet (neue Kapsel)", redrawn >= 2, `Kapseln=${redrawn}`);
  check("Zeitraum: Kapsel gleitet über Neuzeichnen hinweg, springt nie zurück", !back && xs.every((x) => x >= r0) && xs.some((x) => x > r0 + 5 && x < to - 5), J({ r0, xs, to }));
  check("Zeitraum: danach bei 30 Tagen", (await onVal(s, RANGE, "range")) === "30d" && (await pillAtOn(s, RANGE)));
  // Reiter ziehen
  const kinds = await s.ev(`return [...r.querySelectorAll('${TABS} > button')].map((b) => b.dataset.kind)`);
  const last = kinds.at(-1);
  await gesture(s, TABS, { to: `${TABS} > button[data-kind="${last}"]` });
  check(`Statistik-Reiter: gezogen zu "${last}"`, await s.waitFor(`return r.querySelector('${TABS} > button.on')?.dataset.kind === ${J(last)}`, 5000), J(kinds));
  check("Statistik-Reiter: Kapsel danach am Reiter", await pillAtOn(s, TABS));
  check("Statistik: keine Fehler", s.errors.length === 0, s.errors.join(" | "));
  await s.ctx.close();
}

// --- 3. Computer (Maus): Klick gleitet, iframe-Panel -------------------------
{
  const s = await open("", { viewport: { width: 1280, height: 800 } });
  check("Computer (iframe-Panel): Kapsel beim gewählten Zähler", await pillAtOn(s, STATS));
  const box = await (await s.page.$("#panel-frame")).boundingBox();
  const b = await s.ev(`const q=r.querySelector('${STATS} > button[data-filter="online"]').getBoundingClientRect(); return { x: q.left + q.width / 2, y: q.top + q.height / 2 }`);
  await s.page.mouse.click(box.x + b.x, box.y + b.y);
  check("Computer: Mausklick wählt und die Kapsel gleitet hin", await s.waitFor(`return r.querySelector('${STATS} > button${SEL}')?.dataset.filter === 'online'`) && (await pillAtOn(s, STATS)));
  check("Computer: keine Fehler", s.errors.length === 0, s.errors.join(" | "));
  await s.ctx.close();
}

// --- 4. Bewegung reduzieren: sofort am Ziel ---------------------------------
{
  const s = await open("own=1&inset=47,34", { ...PHONE, reducedMotion: "reduce" });
  await s.ev(`r.querySelector('${STATS} > button[data-filter="offline"]').click(); return 1`);
  await s.page.waitForTimeout(40);
  const at = await s.ev(`const b=r.querySelector('${STATS}'); const p=b.querySelector(':scope > .udc-pill'); return Math.abs(new DOMMatrixReadOnly(getComputedStyle(p).transform).m41 - b.querySelector('[data-filter="offline"]').offsetLeft) < 1`);
  check("Bewegung reduzieren: Kapsel sofort am Ziel", at);
  await s.ctx.close();
}


// --- 5. Filter-Blatt: Variante D und am Griff herunterziehen (2.23.0) -------
{
  const s = await open("own=1&inset=47,34", PHONE);
  const openSheet = async () => {
    await s.ev(`r.querySelector('.filter-btn').click(); return 1`);
    await s.page.waitForTimeout(350);
  };
  await openSheet();
  const lay = await s.ev(`const d=r.querySelector('dialog.filters'); const dr=d.getBoundingClientRect();
    const seen=[...d.querySelectorAll('[data-seg="f-seen"] > button')]; const conn=[...d.querySelectorAll('[data-seg="f-conn"] > button')];
    return { clip: seen.some((b) => b.scrollWidth > b.clientWidth + 1 || b.getBoundingClientRect().right > dr.right - 1),
      above: conn.every((b) => { const i=b.querySelector('svg').getBoundingClientRect(), t=b.querySelector('span').getBoundingClientRect(); return i.bottom <= t.top + 1; }),
      noIcSeen: seen.every((b) => !b.querySelector('svg')) }`);
  check("Filter-Blatt: \"Zuletzt gesehen\" passt ganz ins Blatt", !lay.clip, J(lay));
  check("Filter-Blatt: Verbindung mit Symbol über dem Text, Zeitwerte ohne Symbol", lay.above && lay.noIcSeen, J(lay));

  // Ziehen per Finger an einem Punkt (langsam, Schritte mit Pause)
  const drag = async (sel, dy, { steps = 8, pause = 30, keep = false, cancel = false } = {}) => {
    await s.ev(`const d=r.querySelector('dialog.filters'); const g=d.querySelector(${J(sel)}).getBoundingClientRect();
      const o=(y) => ({ bubbles: true, composed: true, pointerId: 31, pointerType: 'touch', isPrimary: true, button: 0, clientX: g.left + g.width / 2, clientY: y });
      window.__sd={ o, y0: g.top + g.height / 2, el: d.querySelector(${J(sel)}) };
      window.__sd.el.dispatchEvent(new PointerEvent('pointerdown', o(window.__sd.y0))); return 1`);
    for (let i = 1; i <= steps; i++) {
      await s.ev(`const g=window.__sd; g.el.dispatchEvent(new PointerEvent('pointermove', g.o(g.y0 + ${dy} * ${i} / ${steps}))); return 1`);
      if (pause) await s.page.waitForTimeout(pause);
    }
    if (!keep) await s.ev(`const g=window.__sd; g.el.dispatchEvent(new PointerEvent(${J(cancel ? "pointercancel" : "pointerup")}, g.o(g.y0 + ${dy}))); return 1`);
  };
  const ty = () => s.ev(`return new DOMMatrixReadOnly(getComputedStyle(r.querySelector('dialog.filters')).transform).m42`);
  const isOpen = () => s.ev(`return r.querySelector('dialog.filters').open`);

  await drag(".sheet-grab", 90, { keep: true });
  const midY = await ty();
  check("Blatt: folgt dem Finger am Griff nach unten", Math.abs(midY - 90) < 2, `y=${midY}`);
  await s.ev(`const g=window.__sd; g.el.dispatchEvent(new PointerEvent('pointerup', g.o(g.y0 + 90))); return 1`);
  await s.page.waitForTimeout(600);
  check("Blatt: wenig gezogen (90px, langsam) federt zurück und bleibt offen", (await isOpen()) && Math.abs(await ty()) < 1, `y=${await ty()}`);

  await drag(".sheet-grab", -80);
  await s.page.waitForTimeout(600);
  check("Blatt: nach oben gibt es kaum nach und bleibt offen", (await isOpen()) && Math.abs(await ty()) < 1);
  await drag(".sheet-grab", -80, { keep: true });
  check("Blatt: nach oben höchstens 12px", (await ty()) >= -12.5, `y=${await ty()}`);
  await s.ev(`const g=window.__sd; g.el.dispatchEvent(new PointerEvent('pointerup', g.o(g.y0 - 80))); return 1`);
  await s.page.waitForTimeout(600);

  await drag(".sheet-grab", 260, { cancel: true });
  await s.page.waitForTimeout(600);
  check("Blatt: abgebrochene Geste schliesst nicht", (await isOpen()) && Math.abs(await ty()) < 1);

  await drag(".sheet-grab", 260);
  await s.page.waitForTimeout(450);
  check("Blatt: weit am Griff heruntergezogen schliesst es", !(await isOpen()));
  await openSheet();
  check("Blatt: beim nächsten Öffnen wieder an seinem Platz", (await isOpen()) && Math.abs(await ty()) < 1);

  await drag(".sheet-head h3", 60, { steps: 3, pause: 0 });
  await s.page.waitForTimeout(450);
  check("Blatt: mit Schwung an der Kopfzeile (60px schnell) schliesst es", !(await isOpen()));
  await openSheet();

  // Knopf in der Kopfzeile bleibt Knopf; Ziehen in einem Eingabefeld bewegt nichts
  await s.ev(`r.querySelector('dialog.filters [data-fcol="name"]').value='x'; r.querySelector('dialog.filters [data-fcol="name"]').dispatchEvent(new Event('input', { bubbles: true })); return 1`);
  await drag('[data-fcol="name"]', 200);
  await s.page.waitForTimeout(450);
  check("Blatt: Ziehen in einem Eingabefeld bewegt das Blatt nicht", (await isOpen()) && Math.abs(await ty()) < 1);
  await s.ev(`r.querySelector('dialog.filters [data-fclear]').click(); return 1`);
  await s.page.waitForTimeout(200);
  check("Blatt: \"Alle entfernen\" in der Kopfzeile wirkt weiterhin", (await s.ev(`return r.querySelector('dialog.filters [data-fcol="name"]').value`)) === "" && (await isOpen()));
  check("Blatt: Griff ist zum Ziehen gedacht (touch-action none)", (await s.ev(`return getComputedStyle(r.querySelector('dialog.filters .sheet-grab')).touchAction`)) === "none");
  check("Blatt: keine Fehler", s.errors.length === 0, s.errors.join(" | "));
  await s.ctx.close();
}


// --- 6. Wieder eingehängt: Kapsel folgt weiter Breitenänderungen (2.23.1) --
{
  const s = await open("own=1&inset=47,34", PHONE);
  await pillAtOn(s, STATS);
  await s.ev(`const p=el.parentNode; el.remove(); p.appendChild(el); return 1`);
  await s.page.waitForTimeout(300);
  await s.page.setViewportSize({ width: 560, height: 844 });
  await s.page.waitForTimeout(700);
  const st = await s.ev(`const b=r.querySelector('${STATS}'); const p=b.querySelector(':scope > .udc-pill'); const on=b.querySelector(':scope > button${SEL}');
    return { pw: p.offsetWidth, ow: on.offsetWidth, px: Math.round(new DOMMatrixReadOnly(getComputedStyle(p).transform).m41), ox: on.offsetLeft }`);
  check("Wieder eingehängt: Kapsel passt sich der neuen Breite an", Math.abs(st.pw - st.ow) < 1.5 && Math.abs(st.px - st.ox) < 1.5, J(st));
  check("Wieder eingehängt: keine Fehler", s.errors.length === 0, s.errors.join(" | "));
  await s.ctx.close();
}

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} bestanden`);
process.exit(failed.length ? 1 : 0);

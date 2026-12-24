// LOG-13 (seit 2.24.0): Zeitangaben folgen der Profileinstellung von Home
// Assistant. Standard "local" (Browser) bleibt unverändert, "server" nutzt
// die Zeitzone von Home Assistant, auch für die Markierungen im Verlauf.
import { chromium } from "playwright-core";
import { launchOptions } from "../lib.mjs";
const b = await chromium.launch(launchOptions);
let ok = true;
const check = (l, c, i = "") => { ok &&= !!c; console.log(`${c ? "PASS" : "FAIL"} ${l}${i ? " - " + i : ""}`); };
const R = `document.querySelector("unifi-dynamic-panel").shadowRoot`;
const ctx = await b.newContext({ viewport: { width: 1400, height: 1000 }, timezoneId: "Europe/Zurich" });
const p = await ctx.newPage();
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
await p.goto("http://127.0.0.1:8950/ha-sim-dialog.html");
const f = await (await p.waitForSelector("#panel-frame")).contentFrame();
await f.waitForFunction(new Function(`return ${R}?.querySelectorAll("tbody tr[data-key]").length > 0`));
const ev = (code) => f.evaluate(new Function(`const r=${R}; const P=document.querySelector("unifi-dynamic-panel");` + code));
// 2026-01-15 12:00 UTC: Zürich 13:00, Kiritimati (UTC+14) 02:00 am 16.
const AT = Date.UTC(2026, 0, 15, 12, 0, 0);
const setTz = (mode) => ev(`P.hass = { ...P.hass, locale: { ...(P.hass.locale || {}), time_zone: ${JSON.stringify(mode)} }, config: { ...(P.hass.config || {}), time_zone: "Pacific/Kiritimati" } }; return true;`);

await setTz("local");
check("local: Browserzeit", (await ev(`return P._formatAvailTime(${AT}, false)`)) === "13:00", await ev(`return P._formatAvailTime(${AT}, false)`));
check("local: zuletzt gesehen in Browserzeit", (await ev(`return P._formatSeen(${AT / 1000})`)).includes("13:00"), await ev(`return P._formatSeen(${AT / 1000})`));
await setTz("server");
check("server: Zeit von Home Assistant", (await ev(`return P._formatAvailTime(${AT}, false)`)) === "02:00", await ev(`return P._formatAvailTime(${AT}, false)`));
check("server: zuletzt gesehen mit Datum der Zone", (await ev(`return P._formatSeen(${AT / 1000})`)).startsWith("16.1.2026"), await ev(`return P._formatSeen(${AT / 1000})`));
// Markierungen über 24 h: volle Stunden der Zone, alle 3 Stunden
const ticks = await ev(`return P._availTicks(${AT - 86400000}, ${AT}, "24h").map((t) => [t.label, new Date(t.at).getUTCMinutes()])`);
check("server: Stundenmarken der Zone", ticks.length > 3 && ticks.every(([l, m]) => /^\d\d:00$/.test(l) && Number(l.slice(0, 2)) % 3 === 0 && m === 0), JSON.stringify(ticks));
// Fenster bis 20:00 UTC, damit Mitternacht (10:00 UTC) mitten im Balken liegt
// (Marken nahe am rechten Rand blendet das Panel aus).
const END = AT + 8 * 3600000;
check("server: Marke 00:00 = Mitternacht in Kiritimati (10:00 UTC)", (await ev(`return P._availTicks(${END - 86400000}, ${END}, "24h").some((t) => t.label === "00:00" && new Date(t.at).getUTCHours() === 10)`)));
// Halbe Stunde Versatz (Indien): Marken bleiben auf der vollen Stunde der Zone
await ev(`P.hass = { ...P.hass, config: { ...P.hass.config, time_zone: "Asia/Kolkata" } }; return true;`);
const ind = await ev(`return P._availTicks(${AT - 86400000}, ${AT}, "24h").map((t) => new Date(t.at).getUTCMinutes())`);
check("server: Zone mit halber Stunde (Marken auf :30 UTC)", ind.length > 3 && ind.every((m) => m === 30), JSON.stringify(ind));
// 7 Tage: Wochentage an Mitternacht der Zone
const week = await ev(`return P._availTicks(${AT - 7 * 86400000}, ${AT}, "7d").map((t) => [t.label, new Date(t.at).getUTCHours(), new Date(t.at).getUTCMinutes()])`);
check("server: 7 Tage, Mitternacht der Zone (18:30 UTC)", week.length >= 5 && week.every(([, h, m]) => h === 18 && m === 30), JSON.stringify(week));
// Ungültige Zone: Rückfall auf den Browser
await ev(`P.hass = { ...P.hass, config: { ...P.hass.config, time_zone: "Nicht/Vorhanden" } }; return true;`);
check("ungültige Zone: Browserzeit", (await ev(`return P._formatAvailTime(${AT}, false)`)) === "13:00");
check("keine JS-Fehler", errors.length === 0, errors.join("; "));
await b.close();
console.log(ok ? "ALL PASS" : "SOME FAILED");
process.exit(ok ? 0 : 1);

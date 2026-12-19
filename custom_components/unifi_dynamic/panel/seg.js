/**
 * Gleitende Kapsel der Reiterleisten (.udc-seg), seit 2.22.0 (Wunsch des
 * Nutzers, wie in Alarmageddon): übernommen aus Alarmageddon
 * (panel/seg.js), dort gemeinsam für Panel und Dashboard-Karte. Hier ein
 * Baustein für alle Leisten des Panels, nie eine zweite Fassung.
 *
 * Die gewählte Fläche ist ein eigenes Element (.udc-pill, vom Baustein
 * gesetzt), das beim Wechsel zum neuen Reiter gleitet und nachfedert. Die
 * Leisten dürfen bei jedem Aufbau neu gezeichnet werden; der Baustein
 * merkt sich je Leiste (Fenster | data-seg) die letzte Lage und fährt von
 * dort los (FLIP), mitten in der Fahrt von der echten Lage. Mit dem Finger
 * (nicht der Maus) lässt sich der gewählte Reiter greifen und ziehen; beim
 * Loslassen wird der Reiter unter der Kapsel per click() gewählt.
 *
 * Abweichung zu Alarmageddon: der gewählte Reiter trägt hier je nach
 * Leiste "on" oder "active" (beide gelten); der Schlüssel nimmt bei
 * Fenstern ohne id die erste Klasse des Fensters.
 */

export const SEG_DRAG_MIN = 8; // so viele Pixel, bevor die gegriffene Kapsel dem Finger folgt (darunter ist es ein Tipp)

// Reiterleisten wie in Device Panel (_initSeg dort): Die gewählte Fläche ist ein eigenes Element (.udc-pill, vom Panel gesetzt), das beim
// Wechsel zum neuen Reiter gleitet. Die Leisten werden bei jedem Aufbau neu gezeichnet; darum merkt sich das Panel je Leiste die letzte Lage
// der Kapsel und fährt von dort los (FLIP). Mitten in der Fahrt neu gezeichnet: von der echten Lage weiterfahren. Ohne Bewegung (erstes
// Zeichnen, Grössenänderung, "Bewegung reduzieren") steht die Kapsel sofort am Ziel. Ohne gewählten Knopf keine Kapsel.
export function installSeg(host, root) {
  // ----- Kapsel greifen und ziehen (1.163.0) -----
  // Jede Reiterleiste mit Kapsel (.udc-seg, auch die Hauptreiter): der gewählte Reiter lässt sich mit dem Finger (oder Stift) greifen; nach
  // SEG_DRAG_MIN Pixeln waagrecht folgt die Kapsel dem Finger (nur innerhalb der Leiste), der Reiter unter ihr leuchtet, und beim Loslassen
  // wird er gewählt wie mit einem Tipp; die Kapsel federt von ihrer Lage an seinen Platz (dieselbe Fahrt wie beim Tippen). Geht der Finger
  // zuerst senkrecht, scrollt die Seite und nichts passiert. Ein Tipp bleibt ein Tipp. Die Maus zieht nie (dort genügt der Klick).
  // Knöpfe mit data-seg-skip (eine Aktion in der Leiste, kein Reiter) sind nie Ziel; Leisten, die schon jemand führt (data-seg-hold), nie greifbar.
  host._segBtns = (bar) => {
    return [...bar.querySelectorAll(":scope > button")].filter((b) => !b.hasAttribute("data-seg-skip") && b.offsetWidth > 0);
  };

  host._segGrab = (ev) => {
    if (ev.pointerType === "mouse" || host._segDrag) return;
    const btn = ev.target?.closest?.(".udc-seg > button:is(.on, .active)");
    const bar = btn?.parentElement;
    if (!bar || bar.hasAttribute("data-seg-hold") || btn.disabled || host._segBtns(bar).length < 2) return;
    const pill = bar.querySelector(":scope > .udc-pill");
    if (!pill) return;
    host._segDrag = { id: ev.pointerId, bar, key: host._segKeyOf(bar), btn, pill, sx: ev.clientX, sy: ev.clientY, mode: null, off: 0, cur: null };
  };

  host._segFind = (g) => {
    if (g.bar.isConnected) return g.bar;
    // Neu gezeichnet: dieselbe Leiste (Fenster und Name) wieder suchen
    const bar = [...root.querySelectorAll(".udc-seg")].find((b) => host._segKeyOf(b) === g.key) || null;
    if (bar) {
      g.bar = bar;
      g.pill = bar.querySelector(":scope > .udc-pill") || g.pill;
      bar.setAttribute("data-seg-hold", "");
      bar.classList.add("udc-seg-drag");
    }
    return bar;
  };

  host._segMove = (ev) => {
    const g = host._segDrag;
    if (!g || ev.pointerId !== g.id) return;
    const dx = ev.clientX - g.sx, dy = ev.clientY - g.sy;
    if (!g.mode) {
      // Eine Zeile: zuerst senkrecht ist Scrollen. Mehrere Zeilen (1.164.1, Meldung des Nutzers 2026-12-06: "nur links und rechts, nicht herunter
      // oder diagonal"): jede Richtung zieht, die Seite scrollt dort über die übrigen Reiter
      g.rows = g.bar.hasAttribute("data-seg-rows");
      if (!g.rows && Math.abs(dy) > SEG_DRAG_MIN && Math.abs(dy) > Math.abs(dx)) {
        host._segDrag = null;
        return;
      }
      if ((g.rows ? Math.hypot(dx, dy) : Math.abs(dx)) < SEG_DRAG_MIN) return;
      g.mode = "drag";
      const r0 = g.bar.getBoundingClientRect();
      g.off = g.sx - r0.left - g.btn.offsetLeft + g.bar.scrollLeft; // wo der Finger die Kapsel gepackt hat
      g.offY = g.sy - r0.top - g.btn.offsetTop + g.bar.scrollTop;
      g.bar.setAttribute("data-seg-hold", "");
      g.bar.classList.add("udc-seg-drag");
      try { g.bar.setPointerCapture(ev.pointerId); } catch (_e) { /* nur Komfort */ }
    }
    const bar = host._segFind(g);
    if (!bar) return;
    const btns = host._segBtns(bar);
    if (!btns.length) return;
    const left = Math.min(...btns.map((b) => b.offsetLeft)), right = Math.max(...btns.map((b) => b.offsetLeft + b.offsetWidth));
    if (g.rows) {
      // Mehrere Zeilen: die Kapsel folgt dem Finger frei in der Leiste und behält dabei die Grösse des gegriffenen Reiters (ein breiter Reiter
      // unterwegs liesse sie sonst wachsen und seitlich stecken bleiben); gewählt wird der Reiter, über dem ihre Mitte liegt, sonst der mit dem
      // nächsten Rand. Die Grösse des Ziels nimmt sie beim Loslassen mit dem Nachfedern an.
      const br = bar.getBoundingClientRect();
      const top = Math.min(...btns.map((b) => b.offsetTop)), bottom = Math.max(...btns.map((b) => b.offsetTop + b.offsetHeight));
      const w = g.btn.offsetWidth, h = g.btn.offsetHeight;
      const x = Math.max(left, Math.min(right - w, ev.clientX - br.left + bar.scrollLeft - g.off));
      const y = Math.max(top, Math.min(bottom - h, ev.clientY - br.top + bar.scrollTop - g.offY));
      const cx = x + w / 2, cy = y + h / 2;
      const dist = (b) => {
        const ox = Math.max(b.offsetLeft - cx, 0, cx - b.offsetLeft - b.offsetWidth), oy = Math.max(b.offsetTop - cy, 0, cy - b.offsetTop - b.offsetHeight);
        return Math.hypot(ox, oy) * 1000 + Math.hypot(b.offsetLeft + b.offsetWidth / 2 - cx, b.offsetTop + b.offsetHeight / 2 - cy);
      };
      const near = btns.reduce((a, b) => (dist(b) < dist(a) ? b : a));
      g.cur = { x, y, w, h };
      g.near = near;
      for (const b of btns) b.classList.toggle("udc-seg-near", b === near);
      const pill = bar.querySelector(":scope > .udc-pill") || g.pill;
      pill.style.transition = "none";
      pill.style.width = `${g.cur.w}px`;
      pill.style.height = `${g.cur.h}px`;
      pill.style.transform = `translate(${g.cur.x}px, ${g.cur.y}px)`;
      return;
    }
    const w0 = g.cur?.w ?? g.btn.offsetWidth;
    const x = Math.max(left, Math.min(right - w0, ev.clientX - bar.getBoundingClientRect().left + bar.scrollLeft - g.off));
    const cx = x + w0 / 2;
    // Breite gleitend zwischen den zwei Reitern, zwischen denen die Mitte der Kapsel steht; Höhe und Zeile vom nächsten Reiter
    const mid = (b) => b.offsetLeft + b.offsetWidth / 2;
    const near = btns.reduce((a, b) => (Math.abs(mid(b) - cx) < Math.abs(mid(a) - cx) ? b : a));
    const row = btns.filter((b) => b.offsetTop === near.offsetTop);
    const i = row.findIndex((b) => mid(b) > cx);
    const a = row[Math.max(0, i < 0 ? row.length - 1 : i - 1)], b2 = row[i < 0 ? row.length - 1 : i];
    const k = a === b2 ? 0 : Math.max(0, Math.min(1, (cx - mid(a)) / (mid(b2) - mid(a))));
    const w = a.offsetWidth + (b2.offsetWidth - a.offsetWidth) * k;
    g.cur = { x: Math.max(left, Math.min(right - w, cx - w / 2)), y: near.offsetTop, w, h: near.offsetHeight };
    g.near = near;
    for (const b of btns) b.classList.toggle("udc-seg-near", b === near);
    const pill = bar.querySelector(":scope > .udc-pill") || g.pill;
    pill.style.transition = "none";
    pill.style.width = `${g.cur.w}px`;
    pill.style.height = `${g.cur.h}px`;
    pill.style.transform = `translate(${g.cur.x}px, ${g.cur.y}px)`;
  };

  host._segDrop = (ev, pick) => {
    const g = host._segDrag;
    if (!g || ev.pointerId !== g.id) return;
    host._segDrag = null;
    if (g.mode !== "drag") return; // ein Tipp: der Klick tut, was er immer tut
    const bar = host._segFind(g) || g.bar;
    host._segNoClick = { until: Date.now() + 500, key: host._segKeyOf(bar) };
    try { bar.releasePointerCapture(ev.pointerId); } catch (_e) { /* schon frei */ }
    bar.removeAttribute("data-seg-hold");
    bar.classList.remove("udc-seg-drag");
    for (const b of bar.querySelectorAll(":scope > button.udc-seg-near")) b.classList.remove("udc-seg-near");
    const pill = bar.querySelector(":scope > .udc-pill");
    if (pill) {
      pill.style.transition = "";
      void pill.offsetWidth;
    }
    // Von der Lage unter dem Finger losfahren (wie eine Fahrt, die mitten drin neu gezeichnet wird), mit dem Nachfedern der Kapsel
    if (g.cur) host._segLast.set(host._segKeyOf(bar), { ...g.cur, live: { ...g.cur }, start: null, t: Date.now() });
    const target = pick && g.near && g.near.isConnected && !g.near.disabled && !g.near.matches(".on, .active") ? g.near : null;
    if (target) target.click();
    window.requestAnimationFrame(() => host._segSync?.());
  };

  host._segLast = new Map();
  const reduced = () => Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
  // Schlüssel je Leiste: Fenster | Name der Leiste (data-seg); jede Leiste braucht einen eigenen, sonst teilen sich Leisten die Lage
  const keyOf = (bar) => {
    const dlg = bar.closest("dialog");
    return `${dlg ? dlg.id || dlg.classList[0] || "dialog" : "page"}|${bar.dataset.seg || ""}`;
  };
  const apply = (pill, r) => {
    pill.style.width = `${r.w}px`;
    pill.style.height = `${r.h}px`;
    pill.style.transform = `translate(${r.x}px, ${r.y}px)`;
  };
  const instant = (pill, r) => {
    pill.style.transition = "none";
    apply(pill, r);
    void pill.offsetWidth;
    pill.style.transition = "";
  };
  host._segSync = (still = false) => {
    for (const bar of root.querySelectorAll(".udc-seg")) {
      const on = bar.querySelector(":scope > button:is(.on, .active)");
      if (!on && bar.offsetWidth) {
        bar.querySelector(":scope > .udc-pill")?.remove();
        host._segLast.delete(keyOf(bar));
      }
      if (!on || !bar.offsetWidth) continue; // unsichtbar (Fenster zu): die Lage wird beim Öffnen gesetzt
      // Je Beobachter einmal (2.23.1): nach stop() und erneutem installSeg
      // (Panel wieder eingehängt) beobachtet der neue Beobachter auch die
      // Leisten, die schon da waren - sonst folgte die Kapsel dort keiner
      // Breitenänderung mehr (Drehen, Fenstergrösse).
      if (bar._segSeen !== host._segRO) {
        bar._segSeen = host._segRO;
        host._segRO.observe(bar);
      }
      bar._segW = bar.offsetWidth;
      // Mehrere Zeilen (zum Beispiel die Modi am Handy in zwei Reihen): dort gehört der gewählte Reiter dem Finger in jede Richtung (CSS touch-action)
      const tops = new Set([...bar.querySelectorAll(":scope > button")].filter((b) => b.offsetWidth > 0).map((b) => b.offsetTop));
      bar.toggleAttribute("data-seg-rows", tops.size > 1);
      const rect = { x: on.offsetLeft, y: on.offsetTop, w: on.offsetWidth, h: on.offsetHeight };
      const key = keyOf(bar);
      const prev = host._segLast.get(key);
      let pill = bar.querySelector(":scope > .udc-pill");
      const fresh = !pill;
      if (fresh) {
        pill = host.ownerDocument.createElement("i");
        pill.className = "udc-pill";
        pill.setAttribute("aria-hidden", "true");
        bar.appendChild(pill);
      }
      // Der Besitzer führt die Kapsel selbst (Wischen zwischen Stockwerken im Plan, 1.162.0): nur ihre Lage beim gewählten Knopf merken, nichts bewegen
      if (bar.hasAttribute("data-seg-hold")) {
        if (fresh) instant(pill, rect);
        host._segLast.set(key, { ...rect, live: null, start: null, t: 0 });
        continue;
      }
      const same = (a, b) => a.x === b.x && a.y === b.y && a.w === b.w && a.h === b.h;
      const moved = Boolean(prev) && !same(prev, rect);
      const now = Date.now();
      // Mitten in der Fahrt neu gezeichnet (Daten treffen gleich nach dem Tipp ein): von der echten Lage der alten Kapsel weiterfahren
      const flying = Boolean(prev?.live) && now - prev.t < 340;
      // Dasselbe Ziel, die Fahrt läuft schon (eine zweite Zeichnung gleich danach, bevor die Lage mitgeschrieben ist): nichts anfassen.
      // Wurde die Leiste dabei neu gezeichnet (neue Kapsel), von der Lage weiterfahren, die zuletzt bekannt war.
      const running = Boolean(prev) && !moved && prev.t > 0 && now - prev.t < 340;
      if (running && !fresh) continue;
      const from = flying ? prev.live : moved ? prev : running ? prev.live || prev.start : null;
      const animate = Boolean(from) && !still && !reduced();
      if (!animate) instant(pill, rect);
      else if (fresh) {
        instant(pill, from);
        apply(pill, rect);
      } else apply(pill, rect);
      if (animate) {
        pill.classList.add("go");
        window.clearTimeout(pill._goT);
        pill._goT = window.setTimeout(() => pill.classList.remove("go"), 320);
      }
      const entry = { ...rect, live: null, start: moved ? prev : prev?.start || null, t: moved ? now : prev?.t || 0 };
      host._segLast.set(key, entry);
      if (animate) {
        // Lage der Kapsel während der Fahrt mitschreiben (Bild für Bild), damit ein Neuzeichnen dort ansetzen kann
        const t0 = performance.now();
        const track = () => {
          if (host._segLast.get(key) !== entry || !pill.isConnected || performance.now() - t0 > 340) {
            if (host._segLast.get(key) === entry) entry.live = null;
            return;
          }
          const m = new DOMMatrixReadOnly(getComputedStyle(pill).transform);
          entry.live = { x: m.m41, y: m.m42, w: pill.offsetWidth, h: pill.offsetHeight };
          window.requestAnimationFrame(track);
        };
        window.requestAnimationFrame(track);
      }
    }
  };
  // Nur bei echter Breitenänderung (Fenster öffnet, Drehen); die erste Meldung beim Beobachten ist keine
  host._segRO = new ResizeObserver((entries) => {
    for (const e of entries) if (!e.target.isConnected) host._segRO.unobserve(e.target);
    if (entries.some((e) => e.target.isConnected && e.target.offsetWidth > 0 && e.target.offsetWidth !== e.target._segW)) host._segSync(true);
  });
  // Änderungen, die nur die Kapsel betreffen, ignorieren (sonst Endlosschleife)
  host._segMO = new MutationObserver((muts) => {
    if (muts.every((m) => m.target.classList?.contains("udc-pill") || [...m.addedNodes, ...m.removedNodes].every((n) => n.classList?.contains("udc-pill")))) return;
    host._segSync();
  });
  host._segMO.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
  host._segKeyOf = keyOf;
  // Kapsel greifen (1.163.0, Wunsch des Nutzers 2026-12-06): den gewählten Reiter mit dem Finger packen, hinüberziehen und loslassen
  // Ein neuer Finger beendet die Sperre für den Klick nach dem Ziehen
  // (2.23.1): nach einer Bewegung schickt der Browser oft gar keinen Klick,
  // dann schluckte die Sperre sonst den nächsten echten Tipp in der Leiste.
  const onDown = (ev) => {
    host._segNoClick = null;
    host._segGrab(ev);
  };
  const onMove = (ev) => host._segMove(ev);
  const onUp = (ev) => host._segDrop(ev, true);
  const onCancel = (ev) => host._segDrop(ev, false);
  // Der Klick, den der Browser nach dem Loslassen auf den gegriffenen Reiter schickt, gehört zur Geste und tut nichts; nur in dieser Leiste,
  // jeder andere Klick gilt sofort
  const onClick = (ev) => {
    const no = host._segNoClick;
    if (!no || !ev.isTrusted) return;
    const bar = ev.target?.closest?.(".udc-seg");
    if (no.until > Date.now() && bar && host._segKeyOf(bar) === no.key) {
      ev.stopPropagation();
      ev.preventDefault();
    }
    host._segNoClick = null;
  };
  root.addEventListener("pointerdown", onDown, { passive: true });
  window.addEventListener("pointermove", onMove, { passive: true });
  window.addEventListener("pointerup", onUp);
  window.addEventListener("pointercancel", onCancel);
  root.addEventListener("click", onClick, true);
  // Die Karte fürs Dashboard kommt und geht mit ihrer Seite: dann hört der Baustein ganz auf (das Panel lebt so lange wie sein iframe)
  return {
    stop() {
      root.removeEventListener("pointerdown", onDown, { passive: true });
      window.removeEventListener("pointermove", onMove, { passive: true });
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onCancel);
      root.removeEventListener("click", onClick, true);
      host._segRO?.disconnect();
      host._segMO?.disconnect();
      host._segDrag = null;
    },
  };
}

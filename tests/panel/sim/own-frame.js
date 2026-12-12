// Nachbau des Laders von Home Assistant für eigene Panels mit embed_iframe
// (custom-panel.js, Frontend 20260930): lädt module_url als Modul, erzeugt
// nach dessen load-Ereignis das Element, setzt panel, hass, narrow und route
// als Eigenschaften und leitet hass-toggle-menu an die Elternseite weiter.
// ?early=1 erzeugt das Element und setzt die Eigenschaften, bevor das Modul
// geladen ist (Element noch nicht definiert, Eigenschaften verdecken die
// Setter der Klasse).
(function () {
  const P = window.parent;
  const cfg = P.__ownPanel;
  const style = document.createElement("style");
  style.innerHTML = "body { margin: 0; background-color: var(--primary-background-color, #fafafa); color: var(--primary-text-color, #212121); }";
  document.head.appendChild(style);

  function props() {
    return {
      panel: { url_path: "unifi-dynamic", config: { _panel_custom: { name: cfg.name, embed_iframe: true, handle_safe_area: true } } },
      hass: P.document.querySelector("home-assistant").hass,
      narrow: P.__narrow,
      route: { prefix: "/unifi-dynamic", path: "" },
    };
  }

  function create() {
    const el = document.createElement(cfg.name);
    el.addEventListener("hass-toggle-menu", (ev) => P.__menuToggles.push(ev.type));
    P.__setProps = (p) => Object.assign(el, p);
    Object.assign(el, props());
    document.body.appendChild(el);
    return el;
  }

  function start() {
    P.__syncSafeArea();
    let el = cfg.early ? create() : null;
    const script = document.createElement("script");
    script.type = "module";
    script.src = cfg.module_url;
    script.onload = () => {
      if (!el) el = create();
      P.__moduleLoaded = true;
    };
    script.onerror = () => { P.__moduleFailed = true; };
    document.body.appendChild(script);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
})();

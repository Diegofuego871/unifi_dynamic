/**
 * Einstieg als eigenes Panel (seit 2.21.0, Home Assistant ab 2026.9).
 *
 * Home Assistant legt für das Panel ein iframe an (embed_iframe), lädt
 * dieses Modul darin (module_url) und erzeugt danach das Element
 * <unifi-dynamic-panel>; hass, narrow, route und panel setzt es als
 * Eigenschaften, bei jeder Änderung neu. Mit handle_safe_area schreibt Home
 * Assistant die Abstände (Statusleiste, Home-Balken) als --safe-area-inset-*
 * in dieses Dokument; das Panel hält sie selbst frei und zeichnet seinen
 * Menüknopf selbst (Home Assistant zeichnet keinen Kopf).
 *
 * Das Element muss definiert sein, bevor dieses Modul fertig ist: sonst
 * setzte Home Assistant hass auf ein noch nicht aufgewertetes Element und
 * umginge den Setter der Klasse. Darum das await auf oberster Ebene.
 */

// Gleicher Cache-Buster wie am Einstieg (?v=...), damit nach einem Update
// nie eine alte Datei zum neuen Einstieg geladen wird.
const V = new URL(import.meta.url).search;
const { watchTheme } = await import(`./frame.js${V}`);

// Das Dokument scrollt nie selbst, nur .content im Panel; overscroll-behavior
// (2.21.1): iOS liess das ganze Dokument trotz overflow: hidden ein paar
// Pixel seitlich nachfedern. Bewusst kein
// display am Element: Regeln von aussen schlagen :host im Shadow DOM.
const style = document.createElement("style");
style.textContent = `
  html, body { height: 100%; margin: 0; overflow: hidden; overscroll-behavior: none; background: var(--primary-background-color, #fff); }
  unifi-dynamic-panel { height: 100%; }
`;
document.head.appendChild(style);
watchTheme(window);

// Merkmal für das Panel: eigener Menüknopf und eigene Abstände (im
// iframe-Panel macht beides Home Assistant).
globalThis.__udcOwnHead = true;
await import(`./unifi-dynamic-panel.js${V}`);

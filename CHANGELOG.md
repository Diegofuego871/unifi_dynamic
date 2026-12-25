# Changelog

All notable changes to this integration are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [2.25.0] - 2026-12-25

### Added

- **Error log for controller polls.** Every failed request to `stat/sta`
  (client list) and `stat/device` (access point names) is kept per hub:
  time, endpoint (path only), attempt, kind (`http`, `timeout`, `network`,
  `invalid_json`), status or exception, response time, `Content-Type`,
  `Retry-After` and `Server` headers, the cleaned error text (HTML error
  pages without CSS and scripts, 500 characters), the number of the failed
  poll in a row and the seconds since the last success. Plus hourly
  counters per endpoint (requests, errors by kind, mean and maximum
  response time). Limits: 500 entries, 14 days. Never stored: API key,
  host, request headers, cookies, content of successful responses.
- **Diagnostics download** (Settings → Devices & services → ⋮ → Download
  diagnostics) with version, polling settings, connection state, the error
  log and the counters. API key, host, MAC and IP addresses and client
  names are replaced, in free texts too.

### Changed

- **One retry for short server errors.** After HTTP 500, 502, 503 or 504
  the request is repeated once after 2 seconds (`Retry-After` up to 10
  seconds is respected, a longer one means no retry). Both attempts count
  as one failed poll for "Considered down after (polls)". No retry after a
  timeout, 401, 403 or 429. This bridges such errors; it does not fix their
  cause in the controller.
- **Log:** a failure that recovers at once only goes to the debug log. From
  the third failed poll in a row one warning with endpoint, status,
  response time and the cleaned error text, after the recovery one info
  line with duration and number of failed polls. A rejected API key is
  still reported at once.

### Fixed

- **German texts for the update check were rejected by Home Assistant**
  ("Validation of translation placeholders ... failed") because German and
  English used different placeholders. All languages now use `{store}`.

### Tests

- New: `test_api_log.py` (retry, log rules, error log, limits, restart),
  `test_diagnostics.py` (nothing secret or personal in the export), a check
  that all translations use the same placeholders.

## [2.24.0] - 2026-12-24

### Breaking

- **The actions `purge_now` and `remove_client` are for administrators
  only.** Until now any signed-in user could call them, while the panel and
  all its commands already required administrator rights. Automations and
  scripts without a user keep working. A non-administrator calling an
  action directly (for example from a dashboard button) now gets
  "Unauthorized". The buttons "Never remove" and "Remove now" in a push
  likewise only work for administrators.

### Security

- **New setups verify the controller's certificate.** The switch "Verify SSL
  certificate" is now on by default when adding a hub, so the API key is no
  longer sent to a host whose certificate was not checked. Most UniFi
  consoles use a self-signed certificate; the form then says "Certificate
  could not be verified" and points to the switch. Hubs set up earlier keep
  their setting and keep working.
- **A new host needs the API key again.** In "Reconfigure" and in the
  panel's connection dialog, leaving the key empty keeps the stored key only
  for the same host. Before, the stored key went to any new address.
- **The API key is entered masked when adding a hub**, like everywhere else.

### Fixed

- **Removing a client on one hub no longer removes it on another hub**
  (Home Assistant before 2026.8, several hubs seeing the same device).
- **A long controller outage no longer shortens the purge age.** If the
  controller was unreachable for more than an hour while Home Assistant kept
  running, the first successful poll now credits that gap, as after a
  Home Assistant restart. Clients that were away during the outage are no
  longer removed early.
- **A rejected API key is no longer reported as an outage.** HTTP 401/403
  starts the re-authentication only; no "controller not reachable"
  notification, no gaps in the controller history.
- **The "controller not reachable" notification clears after a reload**
  during an outage, and no second one is sent.
- **Short real interruptions are no longer deleted** after increasing the
  polling interval (the cleanup for a bug up to 2.11.2 now runs once).
- **No ghost hub after a failed setup**: a hub that could not be set up no
  longer appears in the panel.
- **Removing the last hub removes the panel entry and the hub's storage
  files**; adding a hub later brings the panel back.
- **Settings in the panel:** a client protected in the meantime (push
  action, row menu) is no longer lost when saving the protection list; an
  invalid ping interval hidden behind "ping off" no longer blocks saving;
  the ping permission notice is no longer replaced by the reload notice.
- **Times in the panel follow the time zone setting of your profile**
  ("Server time" used to be ignored).
- **MAC addresses are checked strictly** in `remove_client` and push actions
  (values like "0x..." are rejected as invalid).
- **No log warning on re-authentication and "Reconfigure"** on Home
  Assistant 2026.10 and later. The confirmation text is the integration's
  own again ("API key renewed.").
- **Device lookups without the deprecated `DeviceEntry.config_entries`**
  (warning since Home Assistant 2026.10, removal in 2027.10).
- Table row "No clients found" spans all columns; the third star and the
  dust of the "Runner" loader animate as intended; settings switches no
  longer carry a hidden second knob, the column switches are 34 px wide as
  designed.

### Changed

- **Fewer recorder rows with ping on.** The ping entities are written when a
  5-minute block completes (at most every 5 minutes) instead of on every
  controller poll; their 24-hour attributes update every 5 minutes.
- **Less log noise during an outage:** one warning per outage, further
  failed polls only in the debug log.
- **Less work per panel refresh:** per-client figures are recomputed only
  after a new poll or ping round, and the table is only rebuilt when its
  content changes (keyboard focus stays on its row).
- Texts: ping option mentions the 31 days, the action descriptions mention
  the administrator requirement; icons for the Updates and Ping sections;
  README corrected (SSL, 15 WebSocket commands, outage notification).
- Code: duplicate helpers merged, `noqa` comments cleaned up.

### Tests

- New Python tests for several hubs, failed setup, reloads during an
  outage, outage credit, rejected keys, log volume, MAC parsing, device
  entries, re-authentication, certificate errors, the new-host rule,
  administrator checks, ping entity writes and the panel figure cache.
  New panel suite `timezone-e2e`; `settings-e2e`, `rerender-e2e`,
  `connedit-e2e` and `loader-e2e` extended. The test of each fix fails
  against 2.23.2.

## [2.23.2] - 2026-12-24

### Fixed

- **Settings dialog shows only its own hub's load error.** When switching
  quickly from one hub's settings to another's, a late load error from the
  first hub could appear in the second hub's dialog.
- **No ping round after unloading.** A ping round still running when the
  integration was unloaded or reloaded could finish afterwards and save
  results. The first round is now bound to the config entry and a stopped
  pinger discards its round.
- **No daily update check timer after stopping.** If the update check was
  stopped while its first request was still running, a daily timer was
  created anyway.
- **Stricter check of the GitHub release response.** A response that is not
  a JSON object is now treated as an invalid response instead of raising,
  and the release link is only taken over if it points to
  `https://github.com/`.

### Changed

- Less work per poll: the hub summary counts clients without building panel
  rows, the sensor platform computes the entity slug only for new entities,
  and the settings dialog no longer renders its version area while closed.
- CI workflows run with read-only `GITHUB_TOKEN` permissions.
- Removed dead code: unused functions and properties in the backend, unused
  panel branches, texts, CSS rules, an icon and a theme variable, and a
  leftover simulator handler. Comments and docstrings updated.

### Tests

- New Python tests for the update check, the hub summary and ping rounds
  during unloading; `settings-e2e` checks for the version area and for load
  errors of another hub. All red against 2.23.1.

## [2.23.1] - 2026-12-19

### Fixed

- **A tap right after dragging a tab is no longer swallowed.** After dragging
  the capsule, the panel ignored the next click in that bar for half a second,
  expecting the browser to send one for the gesture. On touch screens the
  browser often sends none after the finger moved, so a real tap on another
  part of the same bar within that half second did nothing. A new touch now
  ends this block.
- **The capsule follows width changes again after the panel was re-attached.**
  When the panel element was detached and attached again (for example when
  switching away and back in Home Assistant), the capsules no longer adapted
  to a new width (rotating the phone, resizing the window) and could sit off
  the selected part.
- **Fallback to the iframe panel if the own panel is refused.** If Home
  Assistant accepts `handle_safe_area` in the signature but refuses the own
  panel when registering it, the integration now registers the built-in
  iframe panel as up to 2.20.x instead of leaving the sidebar without an
  entry.

### Tests

- `segdrag-e2e` (50 checks): real tap right after a drag, capsule after
  re-attaching and resizing. Python: fallback to the iframe panel when the
  own panel fails. Red against 2.23.0.

## [2.23.0] - 2026-12-12

### Added

- **Drag the filter sheet down to close it.** The handle at the top of the
  filter sheet on the phone suggested it, now it works: grab the handle (or
  the title row) and drag the sheet down. It follows the finger; released
  after more than 30% of its height (at most 120 px) or with a flick it slides
  out and closes, otherwise it springs back. Upwards it gives only a little.
  The "Clear all" button in the title row stays a button, and dragging in an
  input field does not move the sheet.

### Changed

- **Taller tab bars with icons (variant D of the mockup).** The tab bars are
  a bit taller. The counters in the toolbar carry an icon (device, a green
  check for online, a grey cross for offline, instead of the dots), as does
  the connection filter in the filter sheet (all, Wi-Fi, cable). On a phone
  the icon sits above the text, on wider screens before it. The statistics
  tabs put their icon above the text on a phone as well. Time values (last
  seen, 24 h / 7 days / 30 days) stay without icons.
- In the filter sheet the switches for connection and last seen now sit
  below their label over the full width. "Last seen" with four values was
  too tight next to its label on a phone and got cut off on the right.

### Tests

- `segdrag-e2e` (47 checks): drag the sheet by handle and title (follows the
  finger, springs back when dragged a little, closes when dragged far or
  flicked, hardly moves upwards, a cancelled gesture does not close, back in
  place when opened again), input fields and the "Clear all" button
  unaffected, "Last seen" fits, icons above the text and none for time
  values. `stats-e2e`: icons above the text on a phone and before it on a
  computer, green online icon, taller bar. Red against 2.22.0.

## [2.22.0] - 2026-12-12

### Added

- **Tab bars with a sliding capsule, as in Alarmageddon.** Every tab bar in
  the panel (devices/online/offline in the toolbar, connection and last seen
  in the filter sheet, the tabs and the time range in the statistics window)
  now marks the selected part with a capsule that slides to the new part with
  a slight bounce. On a touch screen the selected part can be grabbed with the
  finger, dragged across (the part under the capsule lights up) and released
  to choose it, like a tap. A short twitch stays a tap, a gesture that starts
  vertically scrolls the page, and the mouse never drags (a click is enough).
  The capsule keeps sliding when the bar is redrawn mid-way (for example when
  the data of a new time range arrives), and with "reduce motion" it jumps
  straight to its place. One shared module (`panel/seg.js`), taken over from
  Alarmageddon.

### Tests

- New suite `segdrag-e2e` (33 checks, finger gestures as pointer events on a
  390 × 844 phone): tap slides with bounce, grab, drag and release in the
  toolbar, the filter sheet and the statistics window, far beyond the end,
  short twitch, vertical first, mouse, there and back, cancelled gesture,
  redraw in mid-flight without jumping back, mouse click on the computer,
  reduced motion. Red against 2.21.3; disabling the tracking of the capsule
  during the slide turns the redraw check red.
- `stats-e2e` waits for the color transition before measuring the accent
  color.

## [2.21.3] - 2026-12-12

### Fixed

- **Alias column no longer jumps when scrolling sideways on the phone.** The
  first column stayed in place while the table scrolled sideways, but it
  stuck to the very edge of the screen, while at rest it sits next to the
  12 px margin. Swiping back and forth therefore moved it by these 12 px. It
  now stays exactly where it sits at rest, with the margin to its left kept
  in the background color (the other columns no longer show through there),
  and the rounded corners of the table look the same at rest and while
  scrolling. Applies to both kinds of panel.

### Tests

- `ownpanel-e2e`, `iframe-e2e`, `filters-e2e`: the alias column keeps its
  position at rest, slightly and far scrolled, and its margin is covered. Red
  against 2.21.2 (the two older checks expected the column at the screen
  edge).

## [2.21.2] - 2026-12-12

### Changed

- **Menu button in its own bar, as in the Device Panel (own panel, Home
  Assistant 2026.9 and later).** On a narrow screen the menu button now sits
  alone in a 44 px bar directly below the status bar; the toolbar with icon,
  search, filter and settings follows below it. The icon of the integration
  stays in the toolbar. This replaces the 20 px gap of 2.21.1.
- **Windows on the phone like in the Device Panel.** Device view, settings
  and statistics start 44 px below the status bar (as high as the bar with the
  menu button, the dimmed background stays visible there) and reach down to
  the bottom edge, rounded at the top. The close button sits within reach of
  the thumb. The button bar of the device view stays at the bottom even with
  little content. The filter sheet starts at least 44 px below the status bar.
  Older versions (iframe panel) and wider screens are unchanged.

### Tests

- `ownpanel-e2e` (51 checks): menu button in its own bar below the status
  bar, icon stays, toolbar below the bar, windows 44 px below the status bar
  down to the bottom edge. Red against 2.21.1.

## [2.21.1] - 2026-12-12

### Changed

- **More room at the top on the phone (own panel, Home Assistant 2026.9 and
  later).** The toolbar with menu button, search, filter and settings now
  starts 20 px further below the status bar, and the windows that slide up
  from the bottom (device view, settings, filter sheet, statistics) start
  56 px below the status bar instead of 18 px. Both are easier to reach with
  the thumb. The space above stays in the background color. Older versions
  (iframe panel) and wider screens are unchanged.

### Fixed

- **The panel can no longer be shifted sideways by a few pixels.** On the
  iPhone the whole page inside the panel could still be pulled slightly to the
  left or right although it is exactly as wide as the screen and never
  scrolls itself. The document of the panel now has no overscroll at all
  (`overscroll-behavior: none`), in the own panel as well as in the iframe
  panel. Only the table area scrolls sideways, as before.

### Tests

- `ownpanel-e2e` (51 checks): toolbar 20 px below the status bar, dialogs
  56 px below it, document without overscroll in both kinds of panel. Red
  against 2.21.0.

## [2.21.0] - 2026-12-12

### Changed

- **Own panel from Home Assistant 2026.9.** Since 2026.8 Home Assistant lets
  an iframe panel end above the home indicator on purpose, so on the iPhone a
  strip stayed empty below the table. From 2026.9 the integration registers
  the panel as a custom panel with `handle_safe_area` (still in an iframe of
  its own): it reaches from the top to the bottom edge of the screen and keeps
  the safe areas free itself. The status bar at the top stays free, the table
  scrolls down to the bottom edge, and its last row as well as the button bars
  of the device view, the settings and the filter sheet stay above the home
  indicator. In landscape the side edges stay free. Dialogs that slide up from
  the bottom start at least 18 px below the status bar.
- **Own menu button.** Home Assistant no longer draws a header bar above the
  panel. On a narrow screen (Companion app) or with the sidebar hidden, a menu
  button takes the place of the icon at the start of the toolbar. It opens the
  sidebar of Home Assistant and shows a dot for pending notifications, like
  Home Assistant's own button. It is never shown in kiosk mode or when the app
  shows the sidebar itself. The title "UniFi Dynamic Clients" above the panel
  is gone with the header bar.
- **Older versions unchanged.** Home Assistant before 2026.9 does not know
  `handle_safe_area`; there the panel stays the built-in iframe panel as up to
  2.20.x, with Home Assistant's header bar and menu button.
- The warning color of the active theme now also reaches the panel (it used
  the default orange before).

### Fixed

- The cleanup of orphaned long-term statistics, planned 5 minutes after start
  (2.18.0), is now cancelled when the last hub is unloaded before it ran.
  Reloading after it ran does not plan it again.

### Tests

- New panel suite for the own panel (`ownpanel-e2e`, 49 checks): the simulator
  now also loads the panel like Home Assistant 2026.10 (iframe written by Home
  Assistant, `entry.js` as module, insets as `--safe-area-inset-*`). Checks
  the insets on phone and in landscape, menu button and dot, forwarding to the
  sidebar, kiosk mode, docked and hidden sidebar, the dialogs above the home
  indicator, properties set before the element is defined, and that the
  iframe panel stays as before. Red against 2.20.1.
- Python tests for the registration (own panel with `handle_safe_area`,
  iframe panel without it, unreadable signature, failing registration) and
  for the planned cleanup of statistics. Red against 2.20.1.
- CI runs the Python tests against Home Assistant 2026.2 (Python 3.13) and
  2026.10 (Python 3.14), with pinned versions.

## [2.20.1] - 2026-12-09

### Fixed

- **Table can no longer be pulled sideways on the phone.** In the Companion
  app (iOS) the device table could be dragged past its left or right edge
  (rubber-band effect), so it slid to the right and left an empty area. The
  table now stops at its side edges; it still scrolls sideways within its
  area, and toolbar, search and counters stay where they are. Scrolling up and
  down keeps the soft bounce (a hard stop in both directions, as in 2.15.3,
  felt unnatural). The page itself was already exactly as wide as the screen;
  only the table area scrolls sideways.
- Test: the table area has no sideways overscroll but keeps the vertical one,
  and the page is not wider than the screen (red against 2.20.0).

## [2.20.0] - 2026-12-05

### Changed

- **"HACS" or "Marketplace", depending on what you have.** Since 2.19.0 every
  text said "Marketplace", also on Home Assistant 2024.12 to 2026.10, which
  only has HACS. The texts now follow the platform of the update entity of the
  integration (`hacs` or `marketplace`); without one, the version of Home
  Assistant decides (Marketplace from 2026.11). This covers the version row in
  the panel ("via HACS" / "via the Marketplace", syncing, "does not know this
  version yet"), the note and link for pre-releases ("Open HACS device" /
  "Open Marketplace device"), the info text of "Check for updates daily" in
  the panel and in the integration options, and the update notice under
  Repairs. If leftovers of HACS stand next to the Marketplace, the Marketplace
  wins, as for the update itself.
- **"Every few hours" everywhere.** The texts disagreed on how often HACS or the
  Marketplace checks for new versions ("every few hours" in the version row,
  "every few days" in the option and the README). All texts now say "every
  few hours".

### Internal

- `update_check.store_kind` / `store_placeholders`; the options flow and the
  repair issue pass `store_de` and `store_en` as placeholders (with the article
  for each language, since placeholders are not translated). The options
  dialog of Home Assistant fills placeholders into field descriptions as well
  (checked in the frontend source).
- Tests: panel suites check the HACS texts with platform `hacs`, the
  Marketplace texts with `marketplace` and the fallback by Home Assistant
  version without an entity; new `tests/test_store_texts.py` for the backend
  (platform, leftovers, disabled entity, options flow, repair issue). All new
  checks fail against 2.19.1.

## [2.19.1] - 2026-12-04

### Fixed

- **Update after moving from HACS to the Marketplace.** If the registry still
  holds the old HACS update entity of the integration (unavailable, without
  versions) next to the new one of the Marketplace, the panel could pick the
  old one: the "Update" button then never appeared and the row kept saying
  that the Marketplace does not know the version yet. The panel now prefers an
  available entity over a leftover one and, if both are available, the
  Marketplace over HACS. The same applies to the "Pre-release" switch. Nothing
  changes when there is only one entity.

### Internal

- Code comments name the same version boundary as the README (HACS up to
  Home Assistant 2026.10, Marketplace from 2026.11).
- Tests: new cases with a leftover HACS entity and switch next to the live
  ones of the Marketplace (red against 2.19.0, green now); the simulator keeps
  the platform of an entity when it is enabled again.

## [2.19.0] - 2026-11-05

### Changed

- **Marketplace instead of HACS.** Since Home Assistant 2026.11 HACS is built
  into Home Assistant as the **Marketplace** (same catalog). The panel and the
  texts of the integration now speak of the Marketplace instead of HACS: the
  version row (installed via the Marketplace, "Syncing with the Marketplace",
  "The Marketplace doesn't know this version yet"), the note for pre-releases
  ("Open Marketplace device"), the texts of the options and of the update
  notice in the repair. On older Home Assistant versions the same catalog is
  still called HACS; the README says so.
- **Marketplace entities recognised.** The update entity of the integration
  and the "Pre-release" switch are recognised under the platform
  `marketplace` (Home Assistant 2026.11 and later) as well as `hacs` (before).
  This covers the "Update" button, the check for a newer version and the
  pre-release logic.
- **README (English and German):** installation via the Marketplace is the
  primary method ("Open your Home Assistant instance" button, search, download),
  with "Add from link" as a fallback and a note for HACS on older versions; the
  badge reads "Marketplace Default".
- Tests: the suites `version` and `statdlg` check the new texts and that the
  platform `marketplace` is recognised for the update entity and the switch
  (red when only `hacs` is known).

## [2.18.0] - 2026-11-01

### Fixed

- **No more orphaned long-term statistics.** The ping sensors ("Ping",
  "Packet loss") write long-term statistics. When the integration removed a
  client's entities, the statistics stayed in the database, and tools such
  as Spook reported "orphaned long-term statistics" (for example
  `sensor.unifi_dynamic_<client>_packet_loss`). Statistics are now deleted
  wherever the integration removes sensors: automatic purge, "Remove client"
  (panel, service, websocket), switching ping off, the cleanup of wireless
  entities of wired-only clients, and removing a hub (integration entry).
  The recorder's own clear function is used; without a recorder nothing
  happens, and errors only go to the log.
  The recorder is declared as an optional dependency (`after_dependencies`
  in `manifest.json`), as hassfest requires for components that use it.

### Added

- **One-time cleanup of old leftovers.** Five minutes after startup the
  integration deletes long-term statistics that are left behind by earlier
  versions: statistics whose name starts with `sensor.unifi_dynamic_` and
  that have neither an entity registry entry nor a state. Statistics of other
  integrations are never touched. A client that was renamed away from the
  `sensor.unifi_dynamic_` prefix cannot be recognised and stays (clear it in
  Developer tools → Statistics if needed).
- Tests: new `tests/test_statistics_cleanup.py` (client removal and hub
  removal clear the sensor statistics; orphan detection only touches our own
  names; no recorder or a recorder error is harmless). The two removal tests
  fail against 2.17.1 and pass now.

## [2.17.1] - 2026-10-21

### Changed

- **No more internal HACS commands.** "Check for updates" and the automatic
  comparison no longer call HACS's own WebSocket commands
  (`hacs/repositories/list`, `hacs/repository/refresh`). Those belong to
  HACS and can change with any HACS release; an integration should not
  drive another integration's internals. The panel now only reloads HACS's
  update entity through the public service `homeassistant.update_entity`
  and installs with `update.install`. Consequence: HACS itself only checks
  every few hours, so a release that has just been published can show up
  in HACS later; until then the row shows the note that HACS does not know
  the version yet. The Python part never used HACS internals.
- README (English and German): installation via HACS is now the primary
  method, with the "Open your Home Assistant instance" button; the custom
  repository route stays as a fallback (the integration is now part of the
  HACS default repositories).
- README header (English and German): icon, title, the "open in HACS" button
  and badges (HACS default, release, Home Assistant version, active installs
  from the Home Assistant analytics, licence, tests, HACS / hassfest).
- Tests: the simulator logs every internal HACS command, and the version and
  statistics suites fail if the panel sends one (red against 2.17.0, green
  now).

## [2.17.0] - 2026-10-19

### Security

- **Quotes are now escaped in HTML attributes.** The panel's text escaping
  covered `&`, `<` and `>` but not `"` and `'`, yet values end up inside
  double-quoted attributes (`data-copy` of the copy buttons, `data-name` of
  the table rows, the `title` of the linked-device button, among others).
  Client names, hostnames, SSIDs and access point names come from the
  network (DHCP, guest Wi-Fi included), so a hostname containing `"` could
  close the attribute and add event handlers, running in the panel's
  administrator session. `"` and `'` are now escaped in the one shared
  function, which covers every use at once.
- Also hardened: the selector that finds the open row menu escapes its key,
  device ids in navigation paths are URL-encoded, and the release-notes link
  is only shown for `https:` addresses (the address comes from GitHub and
  from HACS's `release_url` attribute).
- New test suite with hostile values (quotes, tags, event handlers in
  names, hostnames, IPs, MACs, SSIDs, access points, hub titles, Home
  Assistant device names, areas and notification targets) walked through the
  table, row menu, device view, device picker and settings on desktop and
  mobile. It fails against the old escaping and passes now.

### Changed

- The Python tests no longer depend on a random value: the first daily
  update check (random delay of 5 to 65 minutes in operation) could fire
  during tests that advance time and fail on the unmocked GitHub request.

### Removed

- **"Enable in HACS" button.** The panel no longer enables, switches on or
  switches off HACS's "Pre-release" entity, and no longer changes HACS's
  entity registry entries. An integration should not touch another
  integration's entities. The note now only links to the HACS device, where
  you enable and switch on "Pre-release" yourself. The setting
  `prerelease_hacs` in the panel settings is gone; an old stored value is
  ignored. The panel still only reads whether the switch is on, and keeps
  asking HACS to refresh and to install the update via its update entity.

## [2.16.1] - 2026-10-05

### Fixed

- **Back arrow on Home Assistant pages opened from the panel.** After
  opening a Home Assistant page from the panel (for example the device page
  via "Open device page"), the arrow at the top left led to the device list
  (`/config/devices/dashboard`) instead of back to the panel, in the browser
  and in the Companion app. Cause: since frontend 20260930, Home Assistant
  stores where a navigation came from in `history.state.from`, and the
  device page's arrow only goes back in history when that value is set;
  otherwise it opens its fixed back path. The panel navigated with an empty
  history state. It now creates history entries exactly like Home
  Assistant's own navigation (`from` = path of the panel; replacing an entry
  keeps `root` and `from`). Verified in a real Home Assistant with frontend
  20260930.0 and 20260128.6 (desktop and mobile, arrow and browser back),
  plus new checks in the panel test suites.

## [2.16.0] - 2026-10-01

### Added

- **Site selection.** If the controller manages several sites, setup asks
  which site the hub monitors; add the integration once per site. "Reconfigure"
  can switch the site. Existing hubs keep using "default". The panel's
  connection section shows the site.
- **Tests in the repository** under `tests/`, run on every push by a new
  GitHub Action: Python tests against a real Home Assistant
  (`pytest-homeassistant-custom-component`) for setup, site selection,
  reconfigure, coordinator and translations, plus the panel's Playwright
  suites in a Home Assistant replica with made-up data.

### Changed

- **"Last seen" in 5-minute steps.** While a client is online, the "Last
  seen" sensor and the `last_seen` and `rssi` attributes of the online
  sensor only advance every 5 minutes; when it goes offline they show the
  exact last contact immediately. Before, every poll wrote two database
  entries per online client (about 290,000 per day for 50 clients at
  30 seconds). Automations that treat "Last seen" as a heartbeat need a
  threshold above 5 minutes; the online sensor still switches immediately.
- **Offline threshold follows the polling interval.** A client is offline
  after three polling intervals without a sighting, at least 60 seconds
  (before: always 60 seconds). At 30 seconds nothing changes (90 seconds);
  with longer intervals a single missed poll no longer marks clients offline.
- The client cache is written at most once a minute instead of after every
  poll, which halves the writes at a 30-second interval.
- The panel code is split into `unifi-dynamic-panel.js`, `strings.js` (texts)
  and `styles.js` (styles). No visible change.

### Fixed

- **Ping and WiFi history were only saved on shutdown.** Home Assistant
  postpones a delayed save on every new change; with a poll every 30 seconds
  and a 5-minute delay the history was never written while running, and a
  crash or power cut lost everything since the last start. The same could
  happen to the availability log. Saving now happens at the latest 5 minutes
  (ping, WiFi), 2 minutes (availability) or 1 minute (cache) after a change.
- **Outdated WiFi and ping values.** A client that had left the WiFi kept
  showing its last block as the current 24-hour value in the tile and the
  statistics, even days later. The 7- and 30-day views could include an hour
  from outside the range.
- **Buttons in the settings' version area could miss clicks.** The area was
  rebuilt on every state change in Home Assistant, often several times per
  second. The same pattern re-rendered the hub selection (closing an open
  dropdown every 10 seconds) and the filter chips. Content is now only
  replaced when it actually changed.
- The panel no longer runs overlapping refreshes (an older answer could
  overwrite a newer one) and pauses refreshing while it is in the background.
- The "Remove client" action had no translation and showed German in an
  English UI; `services.yaml` still named an outdated purge time. Labels in
  the options dialog ("No push notification", "not found", "no longer known")
  were always German and now follow the instance language.
- The panel commands for the exclusion list now check that the entry belongs
  to this integration.
- Removed unused panel texts.

## [2.15.8] - 2026-09-30

### Added

- Tabs in the statistics window (availability, WiFi, response time): a tile
  opens the window on its tab, and the tabs switch between the statistics
  without closing it. Title, icon and content follow the tab; the time range
  stays. On phones the labels are shortened ("Uptime", "WiFi", "Ping").
  Tabs only appear when a device has more than one statistic.
- The Connection column can now be sorted by signal: ascending shows
  wireless clients with the best signal first, then wireless clients
  without a value, then wired clients; descending is the reverse.

### Changed

- The loader choice now takes effect with "Save" like every other setting
  (still stored per user). "Cancel" discards it.
- "Show pre-releases" now applies to the whole Home Assistant instance
  instead of per user, since the installed version is the same for
  everyone. It is stored by the integration and takes effect with "Save".
  The previous per-user choice is not carried over; switch it on again if
  needed.

## [2.15.7] - 2026-09-29

### Fixed

- Runner bird loader: the bird now really runs into the tunnel instead of
  passing behind a rock that was narrower than the bird. The rock is a cliff
  face with a tunnel portal as tall as the bird; the bird runs in, shrinks
  and disappears into the dark, and "Mip mip!" echoes from the tunnel while
  the coyote smashes into the painted-on portal. The progress bar no longer
  runs past the end of the track.

## [2.15.6] - 2026-09-29

### Changed

- Statistics sub-windows (availability, WiFi, response time, controller)
  now have a header like the other dialogs: the tile's icon, the title and
  their own X on the right, which closes only the sub-window. The "‹" back
  button is gone. The dialog behind is dimmed and blurred more strongly and
  its X is hidden while the sub-window is open, so it no longer looks as if
  it belonged to the sub-window.

## [2.15.5] - 2026-09-29

### Fixed

- Pre-releases whose version number has no suffix (for example a tag
  `v2.15.4` marked "Set as a pre-release" on GitHub) were shown as a normal
  update: no violet "Beta" row and no hint or button to switch on
  "Pre-release" in HACS. The panel now also treats a version as a
  pre-release when GitHub lists it as one, not only by `b`/`rc` in the
  number. With "Show pre-releases" off, such a version reported by HACS is
  no longer offered as a stable update either.

## [2.15.4] - 2026-09-29

### Changed

- The device table on phones bounces at its edges again as before 2.15.3.
  The hard stop introduced in 2.15.3 felt unnatural when scrolling.

## [2.15.3] - 2026-09-29

### Fixed

- When GitHub already knows a newer version but HACS does not yet, the
  update row briefly asked to press "Check for updates" although the panel
  was already reloading HACS in the background. During this automatic sync
  the row now shows "Syncing with HACS …" with a spinner and a disabled
  button; the hint only appears if HACS still doesn't know the version
  afterwards.
- The WiFi signal icon no longer looks cut off: the outer arc and the dot
  now fit completely inside the icon.
- On phones the device table can no longer be dragged past its edges
  (iOS rubber-band effect), which pulled the whole table sideways or down.

### Changed

- The "Connection" section in the settings is now collapsible like the
  other sections, collapsed by default (host and status as summary) and
  moved to the bottom, since it is rarely needed. If the API key is
  rejected, the banner at the top still leads straight to the dialog.

## [2.15.2] - 2026-09-29

### Changed

- The "Ping" and "Packet loss" sensors now show the last completed 5-minute
  block (median, jitter, loss) and change at most every 5 minutes instead of
  every round. This cuts recorder entries by about a factor of 5 at the
  default 60-second interval; the panel still shows every round.
- The sensor attributes (jitter, median_24h, jitter_24h, packet_loss_24h,
  ip) are no longer stored in the recorder. They stay visible live; their
  history is in the panel as before.

### Added

- Recorder history of the ping sensors is limited to 30 days: daily at the
  purge time and shortly after startup, older entries are removed via
  `recorder.purge_entities`, even if the recorder keeps data longer.
  Long-term statistics are not affected.

## [2.15.1] - 2026-09-29

### Changed

- While ping is switched on, every client now gets the "Ping" and "Packet
  loss" sensors automatically, like any other measurement in Home
  Assistant. The "Create entities" switch in the device view is gone.
  Switching ping off removes the sensors again. The per-client selection
  from 2.14.0–2.15.0 is no longer needed and is removed from the options.
  With many clients this adds noticeably to the recorder; the README shows
  how to exclude the sensors if needed.

## [2.15.0] - 2026-09-29

### Added

- **Statistics tiles in the device view.** Availability, WiFi and response
  time now appear as compact tiles with the value of the last 24 hours
  (the WiFi tile only for wireless clients, response time only while ping
  is active). Tapping a tile opens a sub-window with the 24 h / 7 days /
  30 days switch and the chart. The chosen range is shared by all
  sub-windows and saved per user. Charts only load when a sub-window
  opens, so the device view opens faster.
- **WiFi signal history.** The integration now records the signal strength
  of wireless clients on every poll, in a separate file and not in the
  recorder: 24 hours in 5-minute blocks, 31 days in hourly blocks. The
  "WiFi signal" sub-window shows median, best and worst value, a chart,
  the access points used with their share, and how long the client had no
  WiFi data (wired or away). The history starts with this update.
- **Pre-releases.** A "Show pre-releases" switch below the version row
  (saved per user) also offers beta versions. The row turns violet with a
  "Beta" label. HACS only installs pre-releases when its "Pre-release"
  entity for this integration is switched on. HACS creates that entity
  disabled; an "Enable in HACS" button in the note enables it, waits for
  HACS to reload (about 30 seconds) and switches it on. Switching "Show
  pre-releases" off again switches it off, but only if the panel switched
  it on. Without the entity "Update" stays disabled and the note links to
  the HACS device. The daily check under "Repairs" never reports
  pre-releases.

### Changed

- The WiFi signal is shown as a WiFi fan (dot and three arcs) instead of
  bars, in the table and in the device view, so it is easy to tell apart
  from the ping bars. Colors: green, orange, violet, red; same limits as
  before (-60 / -67 / -75 dBm).
- Settings: the controller availability is now a tile next to the
  connection status; the timeline opens in a sub-window, as in the device
  view.

### Fixed

- Version comparison treated a beta such as 2.16.0b1 as newer than the
  final 2.16.0. Pre-release stages (alpha, beta, rc) now rank below the
  final version.

## [2.14.2] - 2026-09-29

### Changed

- The 24 h / 7 days / 30 days switch in the device view now also applies to
  the response time: median, jitter, packet loss and chart follow the
  selected range. The last 24 hours stay in 5-minute blocks; for 7 and 30
  days the integration now keeps hourly blocks for 31 days (a 5-minute
  resolution over 30 days would make the file too large with many
  clients). Measurements recorded with 2.14.0/2.14.1 are converted on the
  first start, so the longer views don't start empty.
- While the response time loads, the selected loader animation is shown,
  as for the availability. With "Random", both can run side by side
  without swapping animals.
- The table column and the entity attributes keep showing the last 24
  hours.

## [2.14.1] - 2026-09-29

### Changed

- Ping values are easier to read at a glance: five bars in five colors,
  like the WiFi signal strength. Under 5 ms green (5 bars), 5–15 ms light
  green (4), 15–40 ms orange (3), 40–100 ms violet (2), from 100 ms red
  (1). The same colors are used for the columns of the 24-hour chart in
  the device view, which now has a legend; blocks with packet loss get a
  red cap. Packet loss is shown in red instead of orange so it no longer
  looks like the "fair" level.

## [2.14.0] - 2026-09-29

### Added

- Optional response time measurement via ping (off by default, Settings →
  Ping). Every online client is pinged at its current IP from UniFi, so it
  works with DHCP without any upkeep. Three pings per round, interval
  adjustable (default 60 s).
- The panel shows median, jitter and packet loss of the last 24 hours in
  the device view, with a chart in 5-minute blocks, plus an optional
  "Ping" column in the table (only while a hub is measuring).
- Entities per client on request: "Create entities" in the device view
  adds `sensor.<client>_ping` (ms) and `sensor.<client>_packet_loss` (%)
  with the 24-hour values as attributes; switching it off removes them.
  Deliberately opt-in so the recorder doesn't grow for every client.
- Devices that never answer ping (Windows firewall, sleeping phones and IoT
  devices, firewalls between VLANs) are shown neutrally as "does not
  answer ping", not as an error.
- If Home Assistant may not send ICMP packets (some Docker or Core
  installations), measuring stays off and the settings explain why.

### Fixed

- Reordering columns no longer mixes up the order while a column is hidden
  because no hub is measuring (the new "Ping" column).

## [2.13.1] - 2026-09-29

### Changed

- Settings in the panel: it is now clear that "Save" only applies to the
  hub options (polling, automatic removal, notifications, updates). The
  loader section is marked "applies instantly", its description says no
  "Save" is needed, and picking a loader confirms it with a short
  message. Previously the greyed-out "Save" button after picking a loader
  looked like the change had not been registered.

### Fixed

- The loading animation sometimes jumped back to the start in the middle
  of a scene. The device view is rebuilt whenever something in it changes
  (relative times such as "2 min ago", new poll data, entity states), and
  the rebuilt loader restarted its animations from zero; the seconds
  counter briefly showed 0 as well. The loader now remembers when loading
  started and continues seamlessly after every rebuild, also in the
  controller availability and the previews in the settings.

## [2.13.0] - 2026-09-29

### Added

- Choose the loading animation shown while the availability history loads,
  under Settings → Loader in the panel. Each option has a small live
  preview:
  - **Elephant**: balancing on a ball (as before, still the default).
  - **Cat**: sneaks up, wiggles and pounces at a ball of yarn; the track
    grows in bursts.
  - **Hamster**: runs in its wheel, which rolls across the bar.
  - **Penguin**: waddles along until a polar bear comes running, slides
    away on its belly and dives into an ice hole; the bear stops, looks
    around puzzled, and the penguin surfaces further ahead and waves.
  - **Runner bird**: dashes along with a coyote in pursuit and runs
    straight through a tunnel painted on a rock wall; the coyote tries the
    same, smacks into the wall, flips over and sees stars. "Mip mip!"
  - **Random**: a different one on each load.
- The choice is stored per user, like the column selection, applies right
  away without "Save" and follows you to all your devices.

## [2.12.1] - 2026-09-28

### Fixed

- After reopening the Home Assistant app, the panel could show "Failed to
  load the client list: [object Object]". The 2.12.0 fix only recognised
  the lost connection when it arrived as a bare number; depending on the
  Home Assistant version and timing it arrives as an object that wraps the
  code (`{error: {code: 3, message: "Connection lost"}}`). All forms are
  now recognised and bridged quietly with automatic retries. Other errors
  without a readable message now show their error code instead of
  "[object Object]".

## [2.12.0] - 2026-09-28

### Added

- Change host, API key and SSL verification without deleting the hub.
  The hub keeps its ID, so devices, entities, links, protection list,
  history and settings are kept. Useful after issuing a new API key or
  when a controller is replaced under the same or a new IP.
  - **Reconfigure** on the integration (⋮ menu): host, new API key (leave
    empty to keep the stored one) and SSL verification.
  - **Re-authenticate**: if the controller rejects the key (HTTP 401/403),
    Home Assistant starts a re-authentication once, asking only for the new
    key.
  - **Panel**: the settings show a "Connection" section with host/IP, SSL
    verification, whether an API key is stored and the status. "Change
    connection…" opens a small dialog. The key is never shown in the
    panel, not even partially.
  - If the key is rejected, the panel settings show a notice at the top
    with a "Renew API key" button.
- The connection is always tested before saving. On failure nothing is
  changed and a clear reason is shown ("API key invalid", "Host not
  reachable"). A host already used by another hub is refused.

### Fixed

- Opening the Home Assistant app after it was in the background no longer
  shows "Failed to load the client list: 3". The mobile OS drops the
  WebSocket connection while the app is suspended, and the panel's refresh
  ran before Home Assistant had reconnected (code 3 is "connection lost").
  The panel now keeps the current list, retries quietly and refreshes as
  soon as the app is visible again or the connection is back. Only if the
  connection stays down for 30 seconds does a plain-language message
  appear; it disappears by itself once the connection returns.

## [2.11.4] - 2026-09-28

### Changed

- Availability timelines with little data no longer look almost empty: if
  the recording covers less than 10 % of the selected range (for example
  the controller log, which started with 2.9.0, in the 30-day view), the
  bar starts at the first data point instead of the left edge. Its time is
  shown on the left, the hour or day marks adapt to the shorter span, and
  the "data only since …" note stays.

## [2.11.3] - 2026-09-28

### Fixed

- Restarting Home Assistant no longer records a short outage for every
  client on the availability timeline. The first poll after a start read
  the online state from data that was still empty at that point, so every
  client was logged as offline for one update interval. The log now uses
  the freshly updated client cache.
- These phantom outages already recorded since 2.7.0 are removed
  automatically on the next start. Real outages are never that short (a
  client only counts as offline once its last contact is more than a
  minute old), so they stay untouched.

## [2.11.2] - 2026-09-28

### Fixed

- The version row in the panel settings no longer gets stuck when an
  update is shown: "Check for updates" is now available in every state
  (next to "Update" as a compact round button). A new check clears an
  earlier error message and shows the newest version.

## [2.11.1] - 2026-09-28

### Fixed

- "Update" no longer fails with "The version … can not be used with HACS"
  when GitHub already has a release that HACS hasn't loaded yet. The panel
  now has HACS reload the repository's versions (also on "Check for
  updates") and only offers "Update" once HACS knows the version; until
  then the row shows a note. Errors from the update appear only in the
  row, no longer as additional pop-up messages.

## [2.11.0] - 2026-09-28

### Added

- Daily update check: once a day the integration queries the published
  GitHub releases itself (the first check at a random time 5–65 minutes
  after startup) and reports a new version under Settings → Repairs, with
  a link to the release notes. The notice disappears after updating or
  when the check is turned off. This complements HACS, which only checks
  every few days.
- New option "Check for updates daily" (on by default) in a new "Updates"
  section, both in Home Assistant's options dialog and in the panel
  settings. It applies to the whole integration as long as it is on for at
  least one hub.

### Fixed

- On phones, the settings sheet no longer shrinks and grows again while
  checking for updates, which briefly revealed the filters behind it. The
  "Check for updates" button keeps its label (only the icon turns into a
  spinner), and the settings sheet now has a fixed height.

## [2.10.0] - 2026-09-28

### Added

- Version and updates in the panel settings: the top row shows the
  installed version with a "Check for updates" button. The integration
  queries the published GitHub releases itself (also without HACS, at most
  every 6 hours unless asked) and has HACS re-check its update entity too.
  If a newer version exists, the row shows it with a link to the release
  notes and, when installed via HACS, an "Update" button that installs
  through HACS with a progress bar. Afterwards it asks for a Home Assistant
  restart ("Restart now", with confirmation). Without HACS only the note
  and the link are shown.

## [2.9.1] - 2026-09-28

### Fixed

- Home Assistant restarts no longer look like outages on the availability
  timelines. Gaps without data of up to 5 minutes between two identical
  states (typically a restart, in the integration's own log as well as in
  the recorder history) now count as continuous; longer Home Assistant
  downtimes stay hatched as "no data". Real outages are never bridged, so
  short outages remain visible.
- If the controller is only detected as unreachable after a restart, its
  outage now starts when Home Assistant started instead of at the last
  successful poll before the restart, so the restart time isn't counted as
  a controller outage.

## [2.9.0] - 2026-09-28

### Added

- Controller availability: the settings in the panel now start with the
  availability timeline of the hub's UniFi controller — the same bar,
  percentage, outage list and tooltips as in the device view, with the
  time range shared between both. An outage counts from the last
  successful poll until the controller answers again, once the "Offline
  after" threshold was reached. The data comes from the integration's own
  availability log, starting with this update.
- New binary sensor per hub, `binary_sensor.unifi_dynamic_controller_<host>`
  (connectivity), on a service device "<hub> Controller": on while the
  controller responds. Useful for automations and recorded by the
  recorder. The device is not a client, so it doesn't appear in the panel
  or in the device picker.

## [2.8.0] - 2026-09-28

### Added

- Settings in the panel: a gear button next to "Columns" opens the
  settings of a hub — the same options as Home Assistant's options dialog
  (polling, automatic removal, push notification, persistent
  notification), in collapsible sections with a summary each. Every field
  has a short explanation, the ⓘ symbol expands the detailed text, and the
  resulting reaction time is shown for "Offline after". Protected clients
  are listed and can be removed. Changed fields are marked, nothing is
  saved until "Save", and a note warns when saving will briefly reload the
  integration. Both places write the same options, with the same limits.
- Hub switch: with several hubs a selector next to "Columns" shows all
  hubs together or a single one, with matching counts; the choice is saved
  per user. Settings apply per hub, so the gear is disabled for "All hubs".

## [2.7.1] - 2026-09-28

### Changed

- New loading animation: instead of the cartoon elephant, a plain
  silhouette balances on a ball across the timeline, treading with all
  four legs, ears flapping and trunk balancing, while the bar fills in
  behind it. Drier status words, still with a seconds counter; it stands
  still with "reduce motion".

### Fixed

- On narrow screens an hour label close to "now" could overlap it on the
  timeline axis.

## [2.7.0] - 2026-09-28

### Added

- Own availability log: the integration now records when each client goes
  online or offline (only the changes, kept for 31 days, in its own storage
  file). The timeline reads this log first, so even the 30-day view loads
  instantly instead of querying the recorder, and it reaches back 30 days
  regardless of the recorder's retention. For the time before the log
  existed, the recorder history is added once and cached.
- Periods while Home Assistant wasn't running or the UniFi controller was
  unreachable now show as "no data" instead of repeating the last state.
- An outage now starts at the client's last contact rather than when it was
  detected as offline.
- A friendly elephant swinging its trunk while the history loads, with
  changing status words and a seconds counter; it stands still with "reduce motion".

### Changed

- Softer timeline colours, tinted like the "Online" pill; outages keep a
  thin orange edge so short ones stay visible.

## [2.6.0] - 2026-09-28

### Added

- Availability timeline in the device view: a bar above "Network" shows
  when the client was reachable (green) and when it was offline (orange)
  over the last 24 hours, 7 days or 30 days, with the availability in
  percent, the number of outages, their total and the longest one. Hover
  or tap an outage for its start, end and duration; all outages are listed
  below the bar, newest first. Periods without data (before the client was
  known, or older than the recorder keeps) are hatched and don't count.
  The chosen time range is saved per Home Assistant user.
- The data comes from the recorder history of the client's "Online"
  entity; nothing extra is stored. Outages shorter than the update
  interval plus the offline threshold aren't visible, and while the UniFi
  controller itself is unreachable the client keeps its last state.

## [2.5.1] - 2026-09-25

### Added

- Column order: in the "Columns" list (and in the phone's filter sheet)
  each column has a ≡ handle to drag it to a new position — with the mouse
  or a finger — or to move it with the arrow keys. The alias stays first
  and the ⋮ menu last. "Default" restores visibility and order. The order
  is saved per Home Assistant user like the visible columns, separately for
  phone-width and wider screens.

## [2.5.0] - 2026-09-25

### Changed

- Panel settings are now saved per Home Assistant user instead of per
  browser, in Home Assistant's own storage for frontend settings: the
  online/offline choice, the connection filter, the sort column and
  direction, the hidden columns and the "Hide already linked" switch. They
  apply on every device and browser, including the companion app. Hidden
  columns are kept separately for phone-width and wider screens.
- The search text, the text filters per column and "last seen" are no
  longer saved; they only apply while the panel is open.
- Existing settings from the browser are taken over once. Each browser
  keeps a local copy for an instant start; the newer state wins, so a
  change right before a reload isn't lost, and if Home Assistant doesn't
  offer the storage, the local copy is used.

## [2.4.0] - 2026-09-25

### Added

- Hide columns: "Columns" in the toolbar opens a list with a switch per
  column (HA device, IP, MAC, SSID, access point, connection, last seen,
  status); the alias always stays. "Show all" brings everything back, and a
  badge counts the hidden columns. On a phone the same switches sit in the
  filter sheet. The choice is remembered per browser like the filters;
  "Reset filters" leaves it alone. A hidden column's filter keeps applying
  and stays visible as a chip.

### Fixed

- The time choices in the phone's filter sheet ("< 1 h", "> 7 days") no
  longer wrap onto two lines.

## [2.3.1] - 2026-09-25

### Changed

- Device view in the new design: a header with a connection icon, the name,
  status and protection as pills and the hostname; quick actions "Open HA
  device page" and "Protect" / "Stop protecting" right below; network data
  as tiles with copy buttons and signal bars; the linked device as a card;
  entities with icons and a count; "Close" and "Remove" in the bottom bar.
- Device list for linking in the new design: search field with icon,
  "Hide already linked" as a switch (still a real checkbox for keyboard and
  screen readers), devices with icons.
- README screenshots re-rendered, again with entirely made-up data.

### Fixed

- On a phone, the other columns were visible in a narrow strip left of the
  pinned alias column while scrolling sideways. The column now sticks to
  the very edge of the screen.

## [2.3.0] - 2026-09-25

### Added

- Column filters: below each column header sits its own filter — a text
  field for alias, HA device, IP, MAC, SSID and access point (case doesn't
  matter; MAC also without separators) and a choice for connection
  (all/wireless/wired), last seen (all/< 1 h/< 24 h/> 7 days) and status.
  All filters combine, are remembered per browser like before, and header
  and filter row stay in place while scrolling.
- Active filters appear as chips above the table, each removable on its
  own or all at once. "Reset filters" shows how many filters are active.
- On a phone a filter button (with the number of active filters) opens a
  sheet with the same fields and a "Show N of M clients" button; the alias
  column stays put when scrolling sideways and shows the status dot and
  connection/access point below the name.
- Signal bars for wireless clients (from the controller's dBm value),
  relative "last seen" times with the exact time below, a shield for
  protected clients, and a footer with the number of listed clients and the
  time of the last refresh.
- Placeholder rows while the list is loading for the first time.

### Changed

- Modernized table design in line with Home Assistant's current look:
  rounded table card, status bar as a segmented control, status pills,
  connection icons, a menu with icons. Colors still come entirely from the
  active Home Assistant theme, light and dark.
- The status bar's numbers now follow all column filters (before: only the
  wired/wireless filter). Search and the online/offline choice still don't
  affect them.
- The wired/wireless dropdown moved from the toolbar into the connection
  column's filter.
- README screenshots re-rendered, again with entirely made-up data.

## [2.2.3] - 2026-09-24

### Added

- The device list for linking marks devices that are already linked to
  another client with "Already linked to: …" and that client's name, and
  lists them after the free ones. Suggestions by MAC address stay at the
  top, with the same note. They remain selectable, because one Home
  Assistant device can belong to several clients (for example the wired and
  the wireless interface of the same device). The search also finds a
  device by the name of the client it is linked to.
- A "Hide already linked" switch in the list hides those devices instead
  and shows how many were hidden. The setting is remembered per browser;
  the device linked to the client being edited always stays visible.

### Fixed

- Closing the device view with Esc and immediately opening another client
  could leave the new view without its client, because the browser reports
  the close with a delay. The late close is now ignored when a view is
  already open again.

## [2.2.2] - 2026-09-24

### Fixed

- Links to devices of the official UniFi Network integration that were set
  in 2.2.0 are now removed automatically, the same way as links to deleted
  devices. 2.2.1 only hid these devices from the list and kept existing
  links, so they still showed in the table and the device view.

## [2.2.1] - 2026-09-24

### Changed

- Devices of the official UniFi Network integration no longer appear in the
  device list for linking and can't be linked. UniFi Network creates its own
  devices for the same clients (plus access points and switches), so they
  were only duplicates of the client and, reporting the same MAC address,
  even showed up at the top as suggestions. A device that UniFi Network
  shares with another integration (for example a Shelly) stays selectable.
  Links set before this version are kept; change or remove them in the
  device view if needed.

## [2.2.0] - 2026-09-24

### Added

- Link a client to any Home Assistant device. The device view has a new
  "Linked device" section: "Link a device…" opens a searchable list of all
  Home Assistant devices (name, area, manufacturer, model), with devices
  that report the client's MAC address suggested at the top. A linked
  device shows with its area and model, can be changed or unlinked, and a
  click on it opens its device page.
- New "HA device" table column with the linked device's name; one click
  opens its device page. The column is sortable, and the search also finds
  clients by the linked device's name and area.
- The link is stored by this integration only and never changes the linked
  device; devices of this integration can't be linked. Removing a client —
  by hand or by the purge — also removes its link, and a link to a device
  that was deleted in Home Assistant is dropped automatically. There is
  deliberately no automatic merging by MAC address, so removing a client can
  never affect the other integration's device.
- WebSocket commands `unifi_dynamic/list_devices` and
  `unifi_dynamic/link_device` (admin only, like the others).

### Changed

- README screenshots re-rendered with the new column and section, again
  with entirely made-up data.

## [2.1.1] - 2026-09-23

### Added

- Copy buttons in the device view: IP, MAC, hostname, SSID and access point
  each get a small button that copies just that value, and every entity gets
  one next to its entity ID that copies only the ID. The icon briefly turns
  into a check mark and Home Assistant shows a short "Copied: …" toast.
  Works on plain `http://` too, where browsers don't provide the clipboard
  API, by falling back to the browser's legacy copy command.

### Changed

- An entity row in the device view still opens Home Assistant's entity
  dialog on click, and now also with Enter or Space when focused via
  keyboard.
- README device-view screenshots re-rendered with the copy buttons.

## [2.1.0] - 2026-09-23

### Added

- Device view in the panel: tapping a row (or "Details" in its ⋮ menu)
  opens a dialog with everything known about the client — status,
  protection, connection type, IP, MAC, hostname, SSID, access point,
  signal (dBm and RSSI), first seen and last seen with relative times — plus
  its Home Assistant entities with their current state (tapping one opens
  Home Assistant's entity dialog) and the actions "Open HA device page",
  protect / stop protecting and "Remove". It closes by itself after a
  successful removal; a failed action shows its error inside the dialog. On
  a phone it slides up from the bottom as a sheet.
- Row taps are guarded against accidental opening: swipes never count, and
  neither does a tap within 300 ms of scrolling, a tap while a row menu is
  open, or selecting text.
- New option "Tapping a device notification opens" in the push section:
  "Device view in the panel" (default) or "Home Assistant device page" for
  anyone who doesn't use the panel. The panel link
  (`/unifi-dynamic?entry=…&mac=…`) opens the client's device view, also when
  the panel is already open, and then clears itself from the address; a
  client that no longer exists shows a notice.
- The integration now also stores the controller's `first_seen` and
  `signal` per client. If the controller doesn't provide `first_seen`, the
  integration records when it first saw the client itself; clients known
  before this version show "unknown" rather than a made-up date.

### Changed

- The ⋮ menu's "Open device page" is now labeled "Open HA device page", to
  tell it apart from the panel's own device view.

## [2.0.14] - 2026-09-22

### Changed

- The status bar's counts now follow the wired/wireless filter: with
  "Wired" selected it shows how many wired devices there are and how many
  of them are online and offline, likewise for "Wireless". The search and
  the online/offline choice still don't affect the numbers — otherwise
  "online" would read 0 while showing only offline devices. Table and
  counter share the same filter rule, so they can't drift apart.

## [2.0.13] - 2026-09-22

### Added

- The panel's toolbar shows a status bar counting all devices and how many
  of them are online and offline ("40 devices · ● 34 online · ○ 6
  offline"), across all hosts and regardless of the search or the other
  filter. It doubles as the online/offline filter: tapping "online" or
  "offline" shows only those devices, tapping the active part again goes
  back to all, and the active part is highlighted in the theme's accent
  color. The choice is remembered like the other filters.

### Changed

- The status bar replaces the former "All/Online/Offline" dropdown, so the
  counter takes no extra room. On a phone it gets its own full-width row,
  the connection filter and the reset button share the next one, and the
  toolbar's spacing is a little tighter — 12px less height than before
  despite the counter, leaving that much more room for the table.
- README screenshots re-rendered with the status bar, again with entirely
  made-up data.

## [2.0.12] - 2026-09-22

### Fixed

- The panel's own menu (☰) button, added in 2.0.9, never opened the
  sidebar: it fired Home Assistant's `hass-toggle-menu` event on `window`,
  but Home Assistant listens for it on its `home-assistant-main` element,
  and an event fired on `window` never reaches any element. The panel is
  now registered as one of Home Assistant's built-in iframe panels (the
  same approach Orphan Cleaner uses), so the header bar with the title and
  the menu button — including its dot for pending notifications — is Home
  Assistant's own, exactly as on its built-in panels. The panel's own
  button and title are gone.
- The toolbar still slid away sideways and the header ended up under the
  iPhone's status bar in 2.0.11 while scrolling on a phone. As an iframe
  panel, the page gets a fixed height from Home Assistant, which is what
  the earlier attempts (2.0.7–2.0.11) never reliably had: search and
  filters now stay put, and only the table scrolls — up/down, and sideways
  where not all columns fit. Column headers stay at the top when scrolling
  down and move with their columns when scrolling sideways. Verified with
  real touch-drag gestures in a mobile browser emulation, checking that the
  table actually scrolled — the tests behind 2.0.9 through 2.0.11 did not
  check that, which is how both problems slipped through.
- The README screenshots showed real MAC and IP addresses from a real
  network, only with the device names changed, despite being described as
  fabricated. Both screenshots are re-rendered with entirely made-up data
  (locally administered MAC addresses, which are never assigned to any
  manufacturer) and the current menu labels.

### Changed

- The page inside the panel uses Home Assistant's existing, already
  signed-in connection from the surrounding window (no separate login or
  token) and takes over the active theme's colors, so it follows light and
  dark mode like before. The WebSocket commands are unchanged.
- On a phone, the integration's icon now sits in the same row as the
  search box instead of taking up a row of its own, leaving more room for
  the table.
- Dependency `panel_custom` replaced by `frontend` in `manifest.json`.

## [2.0.11] - 2026-09-22

### Fixed

- 2.0.10 replaced the sticky toolbar/header with a single scroll container
  (`.content`, sized from JavaScript) to fix the column headers ending up
  mid-list instead of at the top. On a real phone this traded one bug for
  another: without a `<meta name="viewport">` tag of its own — which this
  panel never had and doesn't need, since the surrounding Home Assistant
  document already provides one — a page with any element wider than the
  screen falls back to a browser's default 980px layout viewport and
  render everything zoomed out to fit, which is what made the whole panel
  render tiny. Reproducing that behavior needs actual mobile emulation
  (a touch-enabled, non-desktop browser context); the desktop-sized
  headless window used for testing 2.0.7 through 2.0.10 never exercised
  this path, which is how it went unnoticed until now.
  2.0.11 goes back to the 2.0.9 approach (`position: sticky` on the
  toolbar, error banner and column headers, the whole page scrolling
  underneath) — this renders at the expected size, and the underlying
  table still scrolls sideways on a phone exactly as before, which is
  expected given how many columns it has. The one real defect in that
  approach is fixed directly instead: `position: sticky` only pins the
  axis it's given a value for, and without `left`/`right` the toolbar and
  error banner had no horizontal anchor, so they slid off screen along
  with the page during horizontal scrolling instead of spanning the full
  width. They now pin `left: 0; right: 0` too. The column headers are left
  exactly as they were — they're meant to move sideways with their column,
  just not vertically.

## [2.0.10] - 2026-09-22

### Fixed

- The 2.0.8/2.0.9 approach (`position: sticky` on the toolbar, error banner
  and column headers, with the whole page scrolling underneath) held up
  fine for pure vertical scrolling, but the table has more columns than
  fit on a phone screen, and nothing constrained that horizontal overflow
  either — so the whole page became scrollable sideways too. `position:
  sticky` only pins the axis it's given a value for; with no `left`, the
  toolbar and column headers slid off screen horizontally along with
  everything else once the page scrolled sideways, which is what showed as
  the toolbar not spanning the full width and the column headers ending up
  in the middle of the row list instead of staying at the top.
  `.content` (the table's wrapper) is now the sole scroll container again,
  in both directions at once, with its height set from JavaScript
  (`window.innerHeight` minus the toolbar's and error banner's real
  rendered height) rather than relying on a CSS percentage-height chain
  through Home Assistant's panel host, which is what made the original
  2.0.6-and-earlier version of this same approach unreliable in the first
  place. The toolbar and error banner are back in normal document flow,
  outside that scroll container, so they can no longer be affected by the
  table's horizontal scrolling — one self-contained scroll area for the
  table, nothing scrolls outside it.

## [2.0.9] - 2026-09-22

### Fixed

- On a narrow screen — the iOS/Android companion apps, or a phone browser —
  there was no way back from the panel to Home Assistant's sidebar: a
  custom panel receives no menu button from Home Assistant itself, and
  swiping only scrolled the table horizontally instead of navigating away.
  The toolbar now shows a menu (☰) button on the left, dispatching the
  same `hass-toggle-menu` event the built-in panels use to open the
  sidebar. It stays hidden on wider screens where the sidebar is already
  visible, tracking the `narrow` property Home Assistant already passes to
  the panel, live, so it reacts to rotating the device or resizing the
  window without a reload.

## [2.0.8] - 2026-09-22

### Fixed

- The 2.0.7 fix for the scrolling toolbar didn't hold up in the real
  frontend: it relied on an unbroken chain of definite heights from
  `ha-panel-custom` down to the panel's own host element so that the table
  area alone could scroll internally, but `ha-panel-custom` doesn't set a
  definite height on itself, so that chain never resolves and the whole
  panel — including the column headers, which the 2.0.7 notes didn't call
  out — kept scrolling away with the page. Replaced with `position: sticky`
  directly on the toolbar, the error banner and the column headers instead,
  which doesn't depend on any ancestor's height being definite — it simply
  sticks to whichever ancestor actually ends up scrolling. The offset the
  column headers and error banner stick below is measured from the
  toolbar's real rendered height via `ResizeObserver`, so it stays correct
  when the toolbar wraps onto two lines on narrow windows or its text
  changes with the interface language.

### Added

- The panel's row menu has a new "Stop protecting" action, shown instead of
  "Protect from automatic removal" once a client is already on the
  exclusion list, to take it back off — until now that list could only be
  edited from the integration's options dialog. New WebSocket command
  `unifi_dynamic/unexclude_client` backing it.

### Changed

- Renamed two of the panel's row-menu actions for clarity: "Never remove"
  is now "Protect from automatic removal" (matching the "protected" badge
  already used for excluded clients elsewhere in the table), and
  "Remove now" is now just "Remove". Push/persistent notification button
  text is unchanged.

## [2.0.7] - 2026-09-21

### Fixed

- The panel's toolbar (title, search box, filters, reset button) used to
  scroll away with the page instead of staying in view, because the panel's
  host element only had a fixed height without an actual layout to enforce
  it — its content area had no bounded height to scroll within, so the
  whole panel grew past the viewport and the outer page scrolled instead.
  The toolbar (and the error banner) now stay fixed at the top; only the
  client table underneath scrolls.

### Changed

- README.md and README.de.md no longer show the caption paragraph under
  the panel screenshot explaining that the data is fabricated — the
  screenshots already read as clearly illustrative without it.

## [2.0.6] - 2026-09-21

### Changed

- README.md and README.de.md now show a screenshot of the panel, one per
  language. Both are genuine renders of the current panel code with
  fabricated data (device names, IPs and MAC addresses — not a real
  network), produced with a headless browser rather than edited image text
  — so the interface language shown is real behavior, not a mockup. Since
  none of the data is real, no redaction was needed on either image.

## [2.0.5] - 2026-09-21

### Fixed

- The search box's fixed width from 2.0.4 turned out too narrow once seen
  live. Widened it roughly threefold; it still cannot grow past that width
  and crowd out the filters and reset button the way it did in 2.0.3.

## [2.0.4] - 2026-09-21

### Fixed

- The row menu (⋮) in the panel table could be cut off by the table's own
  scroll area when opened from one of the last visible rows, because it was
  positioned relative to the scrolling table itself. It now uses the
  button's actual on-screen position and opens upward automatically when
  there is not enough room below — a fixed "always upward" would have
  caused the identical problem for the topmost rows instead. The menu also
  closes on scroll so it cannot drift away from its row.
- The search box became too wide in 2.0.3 — it grew to dominate the
  toolbar and crowd out the filters and the reset button. Width is back to
  a fixed, reasonable size; the box is taller and its text larger instead,
  which was the actual request.

### Added

- The integration's icon now appears in the panel's toolbar next to the
  title, reusing the same image already served for push notifications. If
  it fails to load for any reason, it is hidden rather than showing a
  broken-image icon.

## [2.0.3] - 2026-09-21

### Changed

- The search box in the panel is noticeably larger: it now takes up more of
  the toolbar's width, and both the padding and font size are bigger.

### Added

- A "×" button appears inside the search box, right-aligned, once there is
  text in it. Clicking it clears the search and refocuses the box. This is
  a custom button rather than the native clear icon `type="search"` inputs
  sometimes show, because that native icon's appearance is inconsistent
  across browsers (Chrome shows one, Firefox and Safari do not reliably).

## [2.0.2] - 2026-09-21

### Added

- The panel's search text, both filter dropdowns, and the sort column and
  direction are now remembered across reloads — including a full Home
  Assistant restart, since this is stored in the browser's `localStorage`,
  which has nothing to do with the HA process and survives regardless. It
  is per browser/device, not synced across them.
- A "Reset filters" button in the toolbar clears the search box, resets
  both dropdowns to "All", and turns off sorting, in one click — the
  counterpart to state that now persists silently and might otherwise be
  hard to notice or undo.

### Notes

- Malformed or unrecognized stored values (an old format, a value that no
  longer matches a real column) are rejected individually and fall back to
  their default rather than discarding the whole saved state or breaking
  the panel.

## [2.0.1] - 2026-09-21

### Added

- Column headers in the panel table are now sortable: click once to sort
  ascending, click the same header again to reverse to descending, click a
  different header to sort by that column instead (starting ascending). A
  small arrow next to the header name shows the active column and
  direction. Missing values (no IP, never seen) always sort to the end,
  regardless of direction.

### Changed

- Clicking a table row no longer opens that client's device page. It was
  too easy to trigger by accident while scanning or scrolling the table.
  The device page is now reachable only through the row's ⋮ menu ("Open
  device page").

### Fixed

- The panel's remove and exclude actions called the backend without error
  handling. A failure (for example, a permission error) vanished as an
  unhandled promise rejection in the browser console with nothing shown in
  the table. Both actions now surface a failure through the same error
  banner already used for a failed client-list load.

## [2.0.0] - 2026-09-21

### Added

- A new panel, pinned in the sidebar ("UniFi Dynamic Clients"), shows a
  searchable, filterable table of every client across all configured UniFi
  hosts: alias, IP, MAC, SSID, access point, connection type, last seen and
  online status. The search box matches across all of those fields at once;
  two dropdowns additionally filter by online/offline and wired/wireless.
- Each row has a ⋮ menu with "Never remove" (adds to the exclusion list,
  disabled if already on it) and "Remove now" (asks for confirmation first).
  Both call the same coordinator logic as the notification actions and the
  `unifi_dynamic.remove_client` service — no new removal or exclusion logic,
  just a third way to trigger it. Clicking a row (outside the menu) opens
  that client's device page, the same one linked from notifications.
- Three new WebSocket commands back the panel: `unifi_dynamic/list_clients`,
  `unifi_dynamic/remove_client`, `unifi_dynamic/exclude_client`. All three
  require administrator rights, consistent with the panel itself
  (`require_admin=True`) — viewing the table is gated the same as the
  destructive actions in it, so a non-admin user never sees a menu item they
  cannot actually use.
- With more than one UniFi host configured, the table shows all of them at
  once (one shared panel, not one per host) with a host column, since a
  device page and the exclusion list are per-entry but the overview is
  naturally a single list.

### Notes

- The panel is a hand-written vanilla Web Component with no external
  library and no build step: HACS installs this integration as a plain file
  copy, so there is no bundler to produce a dist file from, and Lit is not
  available to a registered panel as a global import the way some Lovelace
  card tricks can reach it. A CDN import was ruled out too — it would make
  the panel depend on the browser having internet access, on top of the
  local Home Assistant connection it already needs.
- The table refreshes by polling every 10 seconds while the panel is open,
  not by push. A WebSocket subscription that pushes changes immediately was
  considered and deliberately deferred: more server and client code, more
  failure modes, for a table a person is actively looking at rather than a
  notification that has to arrive unprompted.
- Panel UI text is bilingual too, chosen from `hass.language` — the signed-in
  user's own frontend language, not `hass.config.language` like the
  notifications. This is deliberate: a panel renders per browser session for
  whoever is looking at it, unlike a push notification the integration sends
  without knowing who reads it.
- This has been verified with a simulated WebSocket payload and the table's
  own filter/search/date-formatting logic run directly in Node — not against
  a live Home Assistant instance or a real browser. Sidebar registration,
  actual rendering, and the row menu have not been visually confirmed.

## [1.21.0] - 2026-09-20

### Added

- Push notifications and persistent notifications are now bilingual (German
  and English), chosen at send time from `hass.config.language` (the
  instance's configured language) — German for `de`/`de-*`, English as the
  fallback for everything else, including a language Home Assistant is not
  configured for at all. This covers every title and body text: the purge
  report, the new-device notification, the action-button labels ("Nie
  entfernen"/"Jetzt entfernen" become "Never remove"/"Remove now" and vice
  versa), the exclusion and removal confirmations, and the controller
  offline/recovered notifications.

### Changed

- All message text moved out of `notification.py` and `const.py` into a new
  module, `msg.py`, that holds both language versions side by side per
  message. Message text is no longer a Python string constant or an inline
  f-string; every future change to wording needs both languages updated in
  the same place, the same way `strings.json`/`translations/en.json` already
  had to stay in sync for the options dialog.

### Notes

- `hass.config.language` is the Home Assistant instance's configured
  language, not necessarily the language of the phone or app the
  notification arrives on. For most single-household setups these match; a
  setup where they do not will see notifications in the instance's language,
  not the viewer's.
- Untranslated: log messages (`_LOGGER.*` calls, meant for the add-on's own
  maintainer, not the end user) and the options dialog, which already has
  its own translation mechanism through `strings.json`/`translations/*.json`
  and was unaffected by this change.

## [1.20.6] - 2026-09-20

### Changed

- The confirmation after a notification action ("Nie entfernen" / "Jetzt
  entfernen") now gets its own notification tag instead of reusing the tag
  of the original new-device notification. iOS removes a notification from
  Notification Center as soon as an action on it is tapped; a confirmation
  arriving right after with the same tag was, depending on timing,
  effectively replacing one that had already been dismissed by the system,
  and would then sometimes not show as a new banner at all. The confirmation
  no longer replaces the original notification (both can briefly coexist,
  though the original is usually gone already from the tap that triggered
  the confirmation) — reliability of the confirmation was judged more
  important than that visual tidiness.
- The action buttons now set `"behavior": "background"` explicitly instead
  of relying on it being the default with no `uri` set on the button. This
  targets a case that could not be fully explained from the integration's
  own code: a report of the app navigating to the (by then already deleted)
  device page after tapping "Jetzt entfernen", although the documented
  default for a button without its own `uri` is to not navigate at all.

### Fixed

- `device_registry.async_get_device(identifiers=...)` is deprecated as of
  Home Assistant's move to per-config-entry-unique device identifiers and
  logs a warning on every call; it will stop working in Home Assistant
  2027.8.0. All six call sites now go through a single helper,
  `get_client_device()`, that uses the replacement
  `async_get_device_by_identifier()` when it is available.

### Notes

- `async_get_device_by_identifier()` only exists from Home Assistant
  2026.8.0 onward, while `hacs.json` declares 2024.1.0 as the minimum
  supported version. Switching outright would have traded one deprecation
  warning for a hard `AttributeError` on every older, still-supported core.
  `get_client_device()` checks `hasattr(...)` once at import time and falls
  back to the old, still-working `async_get_device()` on cores that lack the
  new method — no support for pre-2026.8.0 was given up for this fix.

## [1.20.4] - 2026-09-20

### Fixed

- A failure while handling the "Jetzt entfernen" (or "Nie entfernen") action
  from a push notification occurred outside the handler's error handling. The
  removal itself, the exclusion-list update and the confirmation push all sat
  in a single unprotected block; the actual `try`/`except` only wrapped the
  confirmation call. An exception during removal propagated out of the event
  handler uncaught, so the tap produced no confirmation and no clearly
  attributable log entry — indistinguishable from the tap never reaching Home
  Assistant at all. The whole action is now inside the `try` block, and a
  failure is always logged with the action kind, MAC and entry ID.

### Notes

- A new debug log line ("Meldungsaktion ... empfangen") fires as soon as a
  matching action reaches the handler, before anything else runs. With debug
  logging enabled for `custom_components.unifi_dynamic`, its absence after a
  button tap now points at the phone/companion-app side (the event never
  reaching Home Assistant) rather than at this integration; its presence
  followed by an error traceback points at a real failure in the removal or
  exclusion-list logic.
- This closes a genuine gap in the error handling, found by static review.
  It has **not** been confirmed against a live report of "Jetzt entfernen"
  doing nothing — no Home Assistant log from the failing run was available.
  If the button still produces no reaction after this update, the debug log
  line above is the next diagnostic step.

## [1.20.3] - 2026-09-20

### Removed

- The 15-minute hold on new-device notifications after a manual removal is
  gone. It was meant to prevent a loop between removing a client and being told
  about it again, but it silently swallowed the notification for a client that
  was still active: the device came back on the next poll with no word about
  it, which looks like a defect rather than a feature. Removing a client that
  is still on the network now reports it as new again, which is what it is as
  far as the cache is concerned.

### Changed

- The confirmation after a manual removal says so: "Ist der Client noch aktiv,
  legt ihn der nächste Abgleich wieder an und meldet ihn erneut."

### Fixed

- The description of the outage notification option still described the
  behavior of 1.20.0: an hour of silence, checked every 15 minutes, purge
  suspended. Since 1.20.1 the threshold is the configured number of failed
  polls, the check is event-driven, and the purge keeps its own separate
  threshold — so the text promised something the integration no longer did.

## [1.20.2] - 2026-09-20

### Added

- New action `unifi_dynamic.remove_client` removes individual clients on
  demand, without waiting for the threshold and without regard for the
  exclusion list. Until now that was only possible from a notification, which
  is no help for a client whose notification is long gone or that was never
  reported in the first place.
- Targets can be picked as devices, so the UI offers the integration's devices
  directly, or given as MAC addresses for clients that no longer exist in Home
  Assistant. Both accept multiple values and can be combined in one call.
- MAC addresses are accepted with colons, hyphens, dots or as a bare hex
  string, so a value copied from a log or from the UniFi interface works as-is.
- The action returns what it did per client: entry, MAC, name, number of
  removed entities and devices, and whether the client was online at the time
  — in which case the next poll will recreate it. Unknown addresses come back
  with `removed: false` instead of failing the call.
- With several UniFi hosts configured, a MAC without an explicit config entry
  is looked up on all of them; the same address can legitimately exist in
  separate networks.

### Notes

- Removal by action is subject to the same 15-minute hold on new-device
  notifications as the notification button, so a returning client does not
  immediately produce a fresh report.
- Unlike the notification button, the action sends no confirmation push. The
  caller sees the response, and an automation that removes clients in bulk
  should not produce a notification per client.

## [1.20.1] - 2026-09-20

### Changed

- Controller outages are now detected by counting consecutive failed polls
  instead of waiting for an hour of silence. The fixed hour ignored the polling
  interval: at 15 seconds it meant 240 wasted attempts before anyone was told.
  The new option "Als ausgefallen nach (Abfragen)" sits in the polling section,
  right below the interval it depends on, and defaults to 30 — 7.5 minutes at a
  15-second interval, half an hour at 60 seconds.
- Detection is now event-driven rather than scheduled. The 15-minute check is
  gone: the outage is reported the moment the configured number of attempts has
  failed, and the all-clear goes out with the first poll that succeeds, so both
  arrive within one polling interval instead of up to 15 minutes late.
- The outage message names the number of failed polls alongside the elapsed
  time, and durations are now given in whatever unit fits — seconds, minutes,
  hours or days — instead of always in hours.

### Notes

- The counter resets on every successful poll, so isolated hiccups never add
  up to an outage.
- Low values report faster but also react to single failures. At 1 the very
  first timeout is an outage; the practical floor depends on how reliably the
  controller answers.
- The purge protection is deliberately left on its own one-hour threshold. It
  guards against deleting an inventory the integration cannot see, which a
  short outage does not endanger, and a sensitive reporting threshold should
  not start suspending the daily run.
- Both switches from 1.20.0 still decide whether anything is sent at all; the
  new option only decides when an outage is considered one.

## [1.20.0] - 2026-09-20

### Fixed

- The purge no longer deletes the inventory while the controller is
  unreachable. Ages were measured against the wall clock, so a controller that
  stayed away — replaced hardware, changed address, rotated API key — let every
  timestamp age on although not a single client had actually disappeared. After
  `purge_days` the daily run removed all of them, devices and entities
  included. Both the staleness check and the reported age are now measured
  against the last successful poll, the same reference `is_client_online()`
  already used.
- If that poll is more than an hour old, or if there has not been one at all,
  the run is skipped entirely instead of working from timestamps it cannot
  trust.

### Added

- A skipped run of that kind is reported rather than passing unnoticed. The
  message states how long the controller has been silent and how many clients
  stay untouched, and it carries the title suffix "(ausgesetzt)". It is sent
  even when "Also report when nothing was removed" is off, because a skipped
  run is a fault, not an empty result. A run skipped because `purge_days` is 0
  stays silent as before, and so does a skipped run with an empty cache.
- New-device notifications now offer two buttons. "Nie entfernen" adds the
  client to the exclusion list; it writes to the same `purge_exclude` option
  the dialog edits, so the entry shows up there as selected and can be removed
  again. "Jetzt entfernen" deletes the client immediately, regardless of the
  threshold and of the exclusion list — a direct instruction outweighs an
  earlier setting. A confirmation replaces the original notification in both
  cases, since the tap happens outside Home Assistant and would otherwise have
  no visible effect.
- "Nie entfernen" is left out where it would be pointless: on the summary
  message for more than five new clients, and for clients already on the list.
- A client removed by hand is not reported as new again for 15 minutes. If it
  is still active, the next poll recreates it within seconds, and without that
  hold the pair of removal and new-device notification would loop. The
  confirmation says so, so the return does not look like a fault.
- The integration now watches whether the controller still answers, on its own
  15-minute schedule. A poll failure deliberately does not count as a
  coordinator error — the cache is passed on so short outages do not turn every
  entity unavailable — which used to mean a real outage surfaced only at the
  next purge run, up to a day later. It is now reported once per outage, with
  an all-clear including the duration once the controller answers again.
- Two new options, both on by default: "Melden, wenn der Controller ausfällt"
  in the push section and "Auch erstellen, wenn der Controller ausfällt" in the
  persistent section. The persistent notification stays in the sidebar for as
  long as the outage lasts and is dismissed automatically on recovery.

### Changed

- An options change only reloads the integration when the polling interval or
  the daily purge time changed. Those two are the only values frozen at setup
  time; the threshold, the exclusion list, the notification target and the
  message contents are read fresh on every use. Without this, every tap on the
  new button would have rebuilt every entity.

### Notes

- Entry id and MAC travel inside the action key, not in `action_data`: iOS
  reads that field from the payload key `homeassistant` and Android from
  `action_data`, so the key is the only platform-independent carrier.
- While the controller stays unreachable, the skipped-run message arrives once
  a day until it answers again. Each one replaces the previous, since they
  share a tag.
- Action buttons only work with companion app targets. Telegram, email and
  notify entities discard the data block anyway.
- If the options dialog is open while someone taps "Nie entfernen", saving the
  dialog overwrites that addition. The dialog always writes the list it loaded
  when it was opened.
- "Jetzt entfernen" is not permanent for an active client: it deletes the
  device and its entities, and the next poll creates them again with fresh
  entity ids. For a client that should stay away, the exclusion list is the
  wrong tool as well — it only prevents removal. The button is meant for
  clients that have already left the network.
- The outage watchdog checks every 15 minutes, so the first notification
  arrives at most 15 minutes after the hour-long threshold is crossed, and the
  all-clear at most 15 minutes after recovery.

## [1.19.1] - 2026-09-19

### Fixed

- Notifications now carry the tap target twice: as `url` for iOS and as
  `clickAction` for Android. Only `url` was sent before, which Android does not
  read at all — the app evaluates `clickAction` exclusively, and the push
  bridge does not even forward `url` to Android. Tapping a notification on
  Android therefore opened the default page instead of the device page.
- The extra data block no longer depends on the notification image. Whenever
  the image was unavailable, the whole block was dropped and the tap target and
  the tag went with it, which silently disabled both the device link and the
  replace-by-tag behavior. Only `icon_url` is omitted now.

### Notes

- On iOS the companion app asks "Open URL?" the first time a notification with
  a URL is tapped. That prompt belongs to the app, not to this integration: it
  is governed by "Confirm before opening URL" in the app's general settings and
  can be turned off permanently with "Always Open" in the prompt itself. No
  payload option influences it.
- If a notify target rejects the data block, the message is still sent again
  without it. That fallback now costs the tap target and the tag as well, not
  just the image.

## [1.19.0] - 2026-09-16

### Added

- Tapping a new-device notification now opens that client's device page in
  Home Assistant instead of the integration overview.

### Changed

- The notification additionally waits until the device exists in the device
  registry, so the deep link always has a target. In the rare case where
  everything else is already available this can delay the message by up to
  five seconds.
- If the device still does not exist when the wait limit is reached, the
  notification falls back to the integration page. Purge reports and the
  summary for more than five new clients keep pointing there as well.

## [1.18.0] - 2026-09-15

### Changed

- The new-device notification now waits for **every** detail selected under
  "Content", not just for the display name. If the display name, IP, SSID or
  access point name is still missing, the message is held back and sent as
  soon as everything is there.
- SSID and access point are only waited for on wireless clients. The MAC is
  always available and never delays anything. Unselected details never delay
  anything either.
- The wait limit went from 60 to 120 seconds, and completeness is now checked
  every 5 seconds instead of waiting the full period. In practice the message
  therefore arrives earlier than before.
- Clients that appear together wait as a group, which keeps the summary
  message for more than five new clients intact.
- When a newly seen client is connected to an unknown access point MAC, the
  UniFi device list is fetched immediately instead of waiting for the rate
  limit, so the access point name is available within the wait window.

### Notes

- The message never fails to arrive: once the limit is reached it is sent with
  whatever is available.

## [1.17.0] - 2026-09-14

### Changed

- Different defaults for new installations. Existing installations keep their
  stored settings and are not touched.

  | Setting | Old | New |
  | --- | --- | --- |
  | Polling interval | 60 s | 30 s |
  | Time of the daily run | 03:30 | 19:00 |
  | Also report when nothing was removed (push) | on | off |
  | Remove after days without a sighting | 30 | 30 (unchanged) |

- The image in push notifications is now shipped with the integration. The
  `brand/` folder is registered as a static path at `/unifi_dynamic/`, so the
  companion app can load `icon.png` without any setup.
- The **Image URL** option has been removed. There is nothing left to
  configure; the image is always included. Any previously stored value is
  discarded the next time the options are saved.
- If a notify target rejects the extra data, for example Telegram or email
  with "extra keys not allowed", the same message is sent again without the
  data block. The notification always arrives, just without the image.
- Notify calls are now blocking, which is what makes the fallback above
  possible.

### Fixed

- `strings.json` was out of sync with `translations/en.json` and missed the
  two `purge_exclude` entries added in 1.16.0.

### Notes

- `http` was added to the manifest dependencies because the integration now
  registers a static path.
- The push section of the options dialog is down from ten fields to nine.

## [1.16.1] - 2026-09-14

### Fixed

- `manifest.json`: added the required `issue_tracker` key, which made the HACS
  validation workflow fail.
- `manifest.json`: replaced the placeholder `documentation` URL with the
  actual repository URL.
- `manifest.json`: sorted the keys as hassfest requires (`domain`, `name`,
  then alphabetical).
- `manifest.json`: corrected `codeowners` to the actual GitHub handle.

No functional changes; this release only fixes repository metadata.

## [1.16.0] - 2026-09-11

### Added

- New option **"Exclude devices from removal"** in the *Automatic removal*
  section. Multi-select across every client the integration knows, shown as
  `Name (MAC)`. Selected clients are never removed automatically, regardless
  of the configured threshold.
- The purge report states the number of excluded clients, both in the
  persistent notification and in the log.
- The response of the `unifi_dynamic.purge_now` action contains an additional
  `protected` field.

### Changed

- Devices of excluded clients are no longer removed as empty devices, even if
  their entities were deleted outside the integration.
- MACs that are on the exclusion list but no longer present in the client
  cache stay visible in the selection and are not lost on save.

## [1.15.0] - 2026-09-10

First version published on GitHub.

### Included

- One device per UniFi client with sensors for IP, MAC, SSID, access point,
  connection type and "Last seen", plus an "Online" binary sensor.
- Persistent client cache in `.storage`, using an own `_seen_at` timestamp
  instead of the UniFi field `last_seen`. Survives restarts and reloads.
- Downtime crediting: if Home Assistant went more than an hour without a
  successful poll, the gap is credited to every timestamp so that a restart
  after a longer standstill does not delete all clients at once.
- Automatic removal after X days without a sighting, daily at a configurable
  time plus once 60 seconds after each start.
- Action `unifi_dynamic.purge_now`, optionally as a dry run without deleting,
  with a structured response.
- Push notification about newly detected clients with individually selectable
  content. Clients without a name are held back for up to 60 seconds so the
  DHCP hostname appears instead of the MAC.
- Persistent notification with the purge report, toggled separately from the
  push notification.
- Options dialog in four sections, collapsed by default.
- SSID and access point sensors only for clients ever seen on wireless.
  Existing entities of wired-only clients are cleaned up at startup.

[2.25.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.25.0
[2.24.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.24.0
[2.23.2]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.23.2
[2.23.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.23.1
[2.23.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.23.0
[2.22.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.22.0
[2.21.3]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.21.3
[2.21.2]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.21.2
[2.21.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.21.1
[2.21.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.21.0
[2.20.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.20.1
[2.20.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.20.0
[2.19.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.19.1
[2.19.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.19.0
[2.18.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.18.0
[2.17.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.17.1
[2.17.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.17.0
[2.16.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.16.1
[2.16.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.16.0
[2.15.8]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.15.8
[2.15.7]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.15.7
[2.15.6]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.15.6
[2.15.5]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.15.5
[2.15.4]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.15.4
[2.15.3]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.15.3
[2.15.2]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.15.2
[2.15.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.15.1
[2.15.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.15.0
[2.14.2]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.14.2
[2.14.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.14.1
[2.14.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.14.0
[2.13.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.13.1
[2.13.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.13.0
[2.12.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.12.1
[2.12.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.12.0
[2.11.4]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.11.4
[2.11.3]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.11.3
[2.11.2]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.11.2
[2.11.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.11.1
[2.11.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.11.0
[2.10.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.10.0
[2.9.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.9.1
[2.9.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.9.0
[2.8.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.8.0
[2.7.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.7.1
[2.7.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.7.0
[2.6.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.6.0
[2.5.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.5.1
[2.5.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.5.0
[2.4.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.4.0
[2.3.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.3.1
[2.3.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.3.0
[2.2.3]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.2.3
[2.2.2]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.2.2
[2.2.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.2.1
[2.2.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.2.0
[2.1.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.1.1
[2.1.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.1.0
[2.0.14]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.14
[2.0.13]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.13
[2.0.12]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.12
[2.0.11]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.11
[2.0.10]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.10
[2.0.9]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.9
[2.0.8]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.8
[2.0.7]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.7
[2.0.6]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.6
[2.0.5]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.5
[2.0.4]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.4
[2.0.3]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.3
[2.0.2]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.2
[2.0.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.1
[2.0.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v2.0.0
[1.21.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.21.0
[1.20.6]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.20.6
[1.20.5]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.20.5
[1.20.4]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.20.4
[1.20.3]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.20.3
[1.20.2]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.20.2
[1.20.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.20.1
[1.20.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.20.0
[1.19.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.19.1
[1.19.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.19.0
[1.18.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.18.0
[1.17.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.17.0
[1.16.1]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.16.1
[1.16.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.16.0
[1.15.0]: https://github.com/Diegofuego871/unifi_dynamic/releases/tag/v1.15.0

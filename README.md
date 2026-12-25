**English** · [Deutsch](README.de.md)

<div align="center">

<img src="https://raw.githubusercontent.com/Diegofuego871/unifi_dynamic/main/custom_components/unifi_dynamic/brand/icon@2x.png" alt="UniFi Dynamic Clients" width="112" height="112">

<h1>UniFi Dynamic Clients</h1>

<p>Home Assistant integration that automatically creates a device with matching entities for every UniFi client, wired or wireless, and removes it again once the client has not been reported by the UniFi controller for a while.</p>

<p><a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=Diegofuego871&repository=unifi_dynamic&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open your Home Assistant instance and open a repository inside the Home Assistant Community Store."></a></p>

<p>
<a href="https://hacs.xyz/"><img src="https://img.shields.io/badge/Marketplace-Default-41BDF5.svg" alt="Marketplace Default"></a>
<a href="https://github.com/Diegofuego871/unifi_dynamic/releases"><img src="https://img.shields.io/github/v/release/Diegofuego871/unifi_dynamic?label=release" alt="Latest release"></a>
<img src="https://img.shields.io/badge/Home%20Assistant-2024.12%2B-41BDF5.svg" alt="Home Assistant 2024.12+">
<a href="https://analytics.home-assistant.io/custom_integrations.json"><img src="https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2FDiegofuego871%2Funifi_dynamic%2Fmain%2Fbadges%2Finstalls.json" alt="Active installs (Home Assistant analytics)"></a>
<a href="https://github.com/Diegofuego871/unifi_dynamic/blob/main/LICENSE"><img src="https://img.shields.io/github/license/Diegofuego871/unifi_dynamic?label=licence" alt="Licence: MIT"></a>
<a href="https://github.com/Diegofuego871/unifi_dynamic/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/Diegofuego871/unifi_dynamic/tests.yml?branch=main&label=tests" alt="Tests"></a>
<a href="https://github.com/Diegofuego871/unifi_dynamic/actions/workflows/validate.yml"><img src="https://img.shields.io/github/actions/workflow/status/Diegofuego871/unifi_dynamic/validate.yml?branch=main&label=HACS%20%2F%20hassfest" alt="HACS / hassfest"></a>
</p>

</div>

![Panel showing the client table, with search, filters and the row menu open](docs/panel-screenshot-en.png)

![Device view of a client with details, copy buttons, entities and actions](docs/panel-device-view-en.png)

## Features

- Creates one device per client with sensors for IP, MAC, SSID, access point,
  connection type and "Last seen", plus an "Online" binary sensor.
- One service device "<hub> Controller" per hub with the binary sensor
  `binary_sensor.unifi_dynamic_controller_<host>` (connectivity): on while
  the UniFi controller responds. For automations and history; it doesn't
  show up in the panel since it isn't a client.
- Persistent client cache: values of clients that went offline survive
  restarts, reloads and option changes.
- Configurable automatic removal ("purge") after X days without a sighting,
  including a daily run at a configurable time.
- Individual devices can be excluded from automatic removal.
- Action `unifi_dynamic.remove_client` to remove individual clients on demand,
  by device or by MAC address.
- Action `unifi_dynamic.purge_now` to trigger the run manually, optionally as
  a dry run without deleting anything.
- Push notification for newly detected clients, with individually selectable
  content (display name, connection type, SSID, access point, IP, MAC).
- All push and persistent notifications are bilingual: German or English,
  chosen automatically from the Home Assistant instance's configured
  language (English as the fallback for any other language).
- The notification image ships with the integration, nothing to configure.
- The new-device notification waits until every selected detail is actually
  available, then sends immediately. Tapping it opens that client's device
  view in the panel, or optionally its Home Assistant device page. Two buttons act right from the notification: "Never remove" adds the
  client to the exclusion list, "Remove now" deletes it immediately.
- The purge is skipped while the controller is unreachable, so an outage can
  never delete the inventory. A skipped run is reported.
- The controller's reachability is judged by consecutive failed polls, with
  the threshold configurable, and reported once per outage. The all-clear goes
  out with the first successful poll. Push and persistent notification can be
  switched off separately.
- Persistent notification in the sidebar with the report of the last purge
  run, toggled separately from the push notification.
- SSID and access point sensors only for clients that have been seen on
  wireless. Wired-only clients do not get them.
- Optional: response time via ping. Online clients are pinged at their
  current IP from UniFi (works with DHCP, nothing to maintain). Median,
  jitter and packet loss of the last 24 hours in the panel; "Ping" and
  "Packet loss" sensors for every client.
- A panel pinned in the sidebar shows a searchable, filterable table of every
  client across all configured UniFi hosts (alias, linked HA device, IP, MAC, SSID, access
  point, connection type, last seen, online status), with a per-row menu to
  remove a client or add it to the exclusion list. Tapping a row opens a
  device view with every detail, its entities and the same actions.

## Installation

Requires Home Assistant 2024.12 or newer.

### Via the Marketplace (recommended)

The integration is in the default catalog of the **Marketplace** (Settings ›
Marketplace in Home Assistant). Up to Home Assistant 2026.10 the same catalog
is called **HACS**; everything below works the same there.

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Diegofuego871&repository=unifi_dynamic&category=integration)

1. Tap the button above (it opens the integration in your Marketplace), or
   open the Marketplace yourself and search for "UniFi Dynamic Clients".
2. Click **Download**.
3. Restart Home Assistant.

If it does not show up yet (new entries can take up to 8 hours, or the
search does not find it), add it by link: Marketplace → "Add from link" →
`https://github.com/Diegofuego871/unifi_dynamic`, type **Integration**. In
HACS this is the three-dot menu (top right) → **Custom repositories**.

### Manually

1. Copy the folder `custom_components/unifi_dynamic` from this repository into
   the `custom_components` directory of your Home Assistant configuration.
2. Restart Home Assistant.

## Setup

**Settings → Devices & services → Add integration → "UniFi Dynamic Clients"**.

| Field | Description |
| --- | --- |
| Host or IP | Address of the UniFi controller, without `https://` |
| API key | API key of the UniFi controller (entered masked) |
| Verify SSL certificate | On for new setups since 2.24.0. Most UniFi consoles use a self-signed certificate; turn it off then. If the certificate cannot be verified, the form says so. Hubs set up earlier keep their setting. |
| Polling interval | How often the client list is fetched (seconds) |
| Remove after days without a sighting | 0 disables automatic removal |

If the controller manages several sites, a **Choose site** step follows. A
hub monitors exactly one site; add the integration once more for each
further site. With a single site the step is skipped. Hubs from before
2.16.0 use the site "default".

### Changing the connection

Host, API key and SSL verification can be changed without deleting the
hub, for example after issuing a new API key or when a controller is
replaced under the same or a new IP:

- **⋮ → Reconfigure** on the integration: host, new API key (leave empty to
  keep the stored one; a new host needs the key again) and SSL
  verification; with several sites, the site afterwards.
- **Re-authenticate**: if the controller rejects the key (HTTP 401/403),
  Home Assistant reports it under Settings, where only the new key is
  entered.
- In the **panel** under Settings → Connection (see [Panel](#panel)). The
  site stays unchanged there; if it does not exist on a new host, nothing is
  saved.

All three test the connection before saving and keep the hub: devices,
entities, links, protection list, history and settings are kept.

## Options

Available afterwards via **Configure** on the integration. The dialog is
grouped into six sections, collapsed when opened. The same settings can
also be edited right in the panel with the gear button (see
[Panel](#panel)); both write to the same options.

### Polling

| Option | Meaning | Default |
| --- | --- | --- |
| Polling interval | How often the client list is fetched from the controller | 30 s |
| Considered down after (polls) | Consecutive failed polls before the controller counts as down | 30 |

### Automatic removal

| Option | Meaning | Default |
| --- | --- | --- |
| Remove after days without a sighting | Threshold in days, 0 disables removal | 30 |
| Time of the daily run | Local time of the cleanup run | 19:00 |
| Exclude devices from removal | Multi-select; the chosen clients are never removed automatically | empty |

### Push notification

| Option | Meaning | Default |
| --- | --- | --- |
| Push notification target | notify service or notify entity, for example a notify group | none |
| Tapping a device notification opens | "Device view in the panel" or "Home Assistant device page" (for anyone not using the panel) | device view in the panel |
| Also report when nothing was removed | Push after every daily run, even with no hits | off |
| Report new devices | Push as soon as a client appears for the first time | on |
| Report when the controller goes down | Push once the set number of polls in a row has failed (see Polling), plus an all-clear. A rejected API key (HTTP 401/403) is not an outage: Home Assistant asks to re-authenticate instead. | on |
| Content: … | Six switches for display name, connection type, SSID, access point, IP and MAC | all on except MAC |

### Persistent notification

| Option | Meaning | Default |
| --- | --- | --- |
| Create persistent notification | Report of the cleanup run in the sidebar | on |
| Also create when nothing was removed | Otherwise it only appears on actual hits | on |
| Also create when the controller goes down | Stays in the sidebar until the controller answers again | on |

### Updates

| Option | Meaning | Default |
| --- | --- | --- |
| Check for updates daily | Queries the published releases on GitHub once a day (first check at a random time 5–65 minutes after startup) and reports a new version under **Settings → Repairs**, with a link to the release notes. The notice disappears after updating or when turned off. Complements the Marketplace (HACS before Home Assistant 2026.11), which only checks every few hours; turn it off if you don't want the duplicate notice. Applies to the whole integration as long as it is on for at least one hub. | on |

### Ping (response time)

| Option | Meaning | Default |
| --- | --- | --- |
| Measure response time | Sends three pings per round to every client that UniFi reports online and that has an IP. Median, jitter and packet loss are kept in a separate file, not in the recorder: 24 hours in 5-minute blocks plus 31 days in hourly blocks. In the device view the 24 h / 7 days / 30 days switch also applies to the response time; the table column and the attributes of the entities show the last 24 hours, the state of the entities the last completed 5-minute block. Switching it on or off briefly reloads the integration. | off |
| Interval (seconds) | Time between two rounds, 30–3600. | 60 |

Notes:

- **Display:** five bars in five colors, like the signal strength: under
  5 ms green (5 bars), 5–15 ms light green (4), 15–40 ms orange (3),
  40–100 ms violet (2), from 100 ms red (1). The same colors in the device
  view chart; blocks with packet loss get a red cap.
- **Median instead of mean:** a single outlier, such as a phone waking up,
  does not distort the value.
- **No reply is not an error:** Windows PCs block ping in their firewall,
  phones in standby and battery-powered IoT devices often don't answer, and a
  firewall between VLANs may block ICMP. Such clients show up as "does not
  answer ping".
- **Permission:** Home Assistant must be allowed to send ICMP packets. This
  works on Home Assistant OS; on Docker or Core installations unprivileged
  ping must be allowed (`net.ipv4.ping_group_range`) or Home Assistant must
  run as root. Without permission measuring stays off and the panel shows a
  notice.
- **Entities:** while measuring is on, every client gets
  `sensor.unifi_dynamic_<client>_ping` (median in ms) and
  `sensor.unifi_dynamic_<client>_packet_loss` (%), with the 24-hour values
  as attributes – for automations, dashboards and history like any other
  measurement in Home Assistant. The value is that of the last completed
  5-minute block; state and attributes are written at most every 5 minutes,
  regardless of the interval and of the controller polls. Switching it off removes the entities.
- **Recorder:** the attributes (jitter, 24-hour values, IP) are not stored
  in the recorder; they stay visible live and their history is in the
  panel. Each client and sensor produces at most 288 entries per day (about
  70 clients: roughly 20,000). In addition, the integration deletes
  recorder entries of the ping entities older than 30 days, daily at the
  purge time (and shortly after startup) – even if the recorder's
  `purge_keep_days` is longer. Long-term statistics of existing sensors are
  kept; when a client or hub is removed, its long-term statistics are
  deleted with it (no "orphaned statistics" left behind). If you don't
  want the sensors in the recorder at all, exclude them, e.g.
  `recorder: exclude: entity_globs: - sensor.unifi_dynamic_*_ping`.

## Action `unifi_dynamic.purge_now`

Triggers the cleanup run immediately instead of waiting for the configured
time.

| Field | Required | Description |
| --- | --- | --- |
| `dry_run` | No | Only determine what would be removed. Nothing is deleted. |
| `entry_id` | No | Without it, all configured UniFi hosts run. |

The action returns a structured response with the number of removed clients,
entities and devices, plus the number of excluded clients.

Since 2.24.0 only administrators may call it (like the panel); automations
and scripts without a user keep working.

## Action `unifi_dynamic.remove_client`

Removes individual clients immediately, regardless of the threshold and of the
exclusion list.

| Field | Required | Description |
| --- | --- | --- |
| `device_id` | One of the two | Devices to remove, multiple allowed. |
| `mac` | One of the two | MAC addresses, multiple allowed. Colons, hyphens, dots or a bare hex string. |
| `entry_id` | No | Only relevant for MAC addresses. Without it, all configured UniFi hosts are searched. |

The response lists per client the entry, MAC, name, the number of removed
entities and devices, and whether it was online at the time — in which case the
next poll recreates it with fresh entity ids. Unknown addresses come back with
`removed: false` rather than failing the call. A client that is still active
reappears on the next poll and is reported as new again, because from the
cache's point of view it is. No confirmation push is sent; the response is the
feedback.

Since 2.24.0 only administrators may call it, like `purge_now`; the buttons
"Never remove" and "Remove now" in a push likewise only work for
administrators. Automations and scripts without a user keep working.

## Panel

A panel named "UniFi Dynamic Clients" is pinned in the sidebar (visible to
administrators only). It shows one table with every client across all
configured UniFi hosts — alias, linked HA device, IP, MAC, SSID, access
point, connection type, last seen and status — refreshed by polling every
10 seconds while the panel is open. Wireless clients show their signal as
a WiFi fan next to the connection type (from the controller's dBm value:
full and green from -60 dBm, two arcs orange from -67, one arc violet from
-75, only the dot red below that; grey while offline),
"last seen" reads relative ("5 min. ago") with the exact time below, and
protected clients carry a small shield next to their name.

The search box at the top matches across all columns at once. Next to it,
a status bar counts the devices and how many of them are online and
offline — "40 devices · ● 34 online · ○ 6 offline" — across all hosts. It
doubles as the online/offline filter: tapping "online" or "offline" shows
only those devices, tapping the active part again goes back to all.
The parts carry an icon (above the text on a phone, before it on wider
screens). Like every tab bar in the panel (filter sheet, statistics window),
the selected part is a capsule that slides to the new part with a slight
bounce; on a touch screen it can also be grabbed with the finger, dragged
across and released over the part to choose.

Below each column header sits its own filter: a text field for alias, HA
device, IP, MAC, SSID and access point (case doesn't matter; MAC also works
without separators, "a1d0" finds "…:a1:d0"), and a choice for connection
(all/wireless/wired), last seen (all/< 1 h/< 24 h/> 7 days) and status (the
same state as the status bar). All filters combine. Active ones are
highlighted and listed as chips above the table ("Access point: Office ✕"),
each removable on its own or all at once with "Clear all". The status bar's
numbers follow the column filters, so they always describe the group you
are looking at — but not the search or the online/offline choice itself
(otherwise "online" would read 0 while showing offline devices). Header and
filter row stay in place while scrolling. The footer shows how many clients
are listed and when the data was last refreshed. On a phone the filter row
gives way to a filter button (with the number of active filters) that opens
a sheet with the same fields and a "Show 12 of 40 clients" button (drag the
sheet down by its handle or title to close it); the alias
column stays put when scrolling sideways and shows the status dot and
connection/access point below the name.

"Columns" in the toolbar opens a small list with a switch per column to
hide the ones you don't need — HA device, IP, MAC, SSID, access point,
connection, last seen and status; the alias always stays, since it is the
way into the device view. The ≡ handle in front of each column changes the
order: drag it (mouse or finger) or use the arrow keys on it; the alias
stays first and the ⋮ menu last. "Show all" brings every column back,
"Default" restores visibility and order, and a badge on the button counts
the hidden columns. On a phone the same switches sit in
the filter sheet. A hidden column's filter keeps applying and stays visible
as a chip.

Clicking a column header sorts the table by that column, ascending;
clicking it again reverses to descending. A small arrow marks the active
column and direction. Rows with a missing value for the sorted column (no
IP, never seen) always sort to the end, regardless of direction. The
**Connection** column sorts wireless clients by signal ascending (best
first), then wireless without a value and finally wired; descending is the
exact reverse.

The online/offline choice, the connection filter, the sort column and
direction, the hidden columns and their order, the "Hide already linked" switch and
the time range of the availability timeline are
saved per Home Assistant user, in Home Assistant's own storage for frontend
settings — the same place Home Assistant keeps its own table settings. They
therefore apply on every device and browser you sign in with, including the
companion app, and survive reloads and restarts. Hidden columns and
their order are kept separately for phone-width screens (up to 600px) and
wider ones, so changing them on the phone doesn't affect the desktop. The search text, the
text filters per column and "last seen" are deliberately not saved: they
only apply while the panel is open. Each browser also keeps a local copy
for an instant start; whichever state is newer wins, and if Home Assistant
doesn't offer the storage, the local copy is used. Settings from 2.4.0 and
earlier are taken over once. "Reset filters" in the toolbar (with the number
of active filters) clears filters, search and sorting in one click; hidden
columns stay hidden, as they are part of the layout rather than a filter.

With several hubs (UniFi controllers) set up, a hub switch appears next to
"Columns": "All hubs" shows the clients of every controller together, a
single hub only its own clients with matching counts. The choice is saved
per user. Right next to it the gear opens the **settings** of the selected
hub — the same six sections as Home Assistant's options dialog (Polling,
Automatic removal, Push notification, Persistent notification, Updates, Ping), with a
summary per section. Each field has a short explanation, and the ⓘ symbol
expands the detailed text; below "Offline after" the resulting reaction
time is shown, for example "At a 30 s interval: after 15 min". Protected
clients are listed and can be removed there (adding works with "Protect" in
the table). Changed fields are marked, and nothing is saved until "Save".
If the update interval or the time of the daily run changes, the
integration briefly reloads, which the dialog points out beforehand. With
"All hubs" the gear is disabled, since settings apply per hub; with only
one hub there is no switch, just the gear.

At the very bottom, the collapsible **Connection** section (collapsed with
host and status as summary) shows host/IP, site, SSL verification, whether
an API key is stored, and the status ("Connected", "API key invalid", "Not
reachable"). The key itself is never shown, not even partially. "Change
connection…" opens a small dialog for host, new API key (leave empty to keep
the stored one; a new host needs the key again) and SSL verification. The
connection is tested before saving; if the test fails, nothing changes and
the dialog names the reason ("API key invalid", "Host not reachable",
"Certificate could not be verified"). A host already used by another
hub is refused. After saving, the integration reloads; the hub stays the
same, and devices, entities, links, protection list, history and settings
are kept. If the controller rejects the key, a notice with a "Renew API key"
button appears at the top of the settings.

![Settings in the panel: controller availability over 7 days, "Polling" expanded with a changed interval, reaction time and expanded ⓘ text](docs/panel-settings-en.png)

At the very top of the settings is the integration's **version** with a
"Check for updates" button. The integration queries the published releases
on GitHub itself (also without the Marketplace; when opening at most every 6
hours, plus the daily check from the "Updates" section) and, if present, has
the Marketplace re-check its update entity as well. If a
newer version exists, "Version x available", a link to the release notes
and — if the integration was installed via the Marketplace — an "Update"
button appear. It installs through the Marketplace (the same way as Settings
→ Updates), and a bar shows the running installation. If the Marketplace
doesn't know a new version yet (GitHub is faster), the panel reloads its
update entity (public service `homeassistant.update_entity`; the internal
commands of the Marketplace are not used) and only offers the button once the
Marketplace knows the version — until then the row shows a note. The
Marketplace itself only checks every few hours, so a release that has just
been published can show up there later. Afterwards the row reports "restart
required" with a "Restart now" button that asks first; the new version
only becomes active after Home Assistant restarts. Without the Marketplace
there is just the note with the link, and you update manually. The update
entity is recognised under the platform `marketplace` (Home Assistant 2026.11
and later) as well as `hacs` (before). The texts in the panel, in the options
and in the repair name whichever one you have: the platform of the update
entity decides, without one the version of Home Assistant.

With the **"Show pre-releases"** switch below the version row (applies to
the whole Home Assistant instance after "Save", since the installed version
is the same for everyone) the panel also offers beta versions if they are newer than the latest
stable release. A version counts as a pre-release if it is marked as a
pre-release on GitHub or carries a suffix such as `b1` or `rc1`. The row then turns violet with a "Beta" label. The
Marketplace only installs pre-releases if the "Pre-release" entity on this
integration's Marketplace device is enabled and switched on. It is created
disabled. The panel does not change anything in the Marketplace: you enable
and switch on the entity yourself in the Marketplace device. Until then
"Update" stays disabled; the note links directly to the Marketplace device. The daily check under "Repairs" never reports
pre-releases.

Below it is the **controller availability** as a tile with the value of
the last 24 hours, next to the connection status. Tapping the tile opens a
sub-window with the timeline: the same
timeline as in the device view, but for the hub's UniFi controller — when it
was reachable and when not, with percentage, outages and list. The time
range (24 h / 7 days / 30 days) is shared with the device view. An outage
counts from the last successful to the first successful poll again, once
the "Offline after" threshold was reached; shorter hiccups don't show. The
data comes from the integration's own availability log and starts with the
update to 2.9.0; periods while Home Assistant wasn't running are hatched
(a normal restart of up to 5 minutes isn't). If the controller only fails
after a restart, the outage starts when Home Assistant started, not before
the restart.

The sections in detail:

| Section | Settings |
|---|---|
| Polling | Update interval (10–3600 s) and "Offline after" (number of failed polls, with the resulting reaction time below) |
| Automatic removal | Days unseen before removal (0 = off), time of the daily run and the protected clients, each with a button to stop protecting it |
| Push notification | Target (notify service or entity), where tapping a device notification leads, triggers (new devices, controller outage, also without hits) and the content of the new-device notification in two columns |
| Persistent notification | Cleanup report, also without hits, and notification on controller outage |
| Updates | Daily check for a new version with a notice under "Repairs" |

![Settings in the panel: "Automatic removal" with protected clients and "Push notification" expanded](docs/panel-settings-details-en.png)

Without changes "Save" stays greyed out. Invalid values, such as an
interval below 10 seconds, mark the field red with the allowed range, and
nothing is saved until everything is valid. Home Assistant checks the same
limits again when saving. "Cancel", Esc or a click next to the dialog
discard the draft.

Each row has a ⋮ menu with "Details", "Protect from automatic removal" (adds the
client to the exclusion list), "Remove" (asks for confirmation, then
removes immediately — the same behavior as the notification button and the
`remove_client` action: an active client is recreated on the next poll and
reported as new again), and "Open HA device page". A client already on the
exclusion list shows "Stop protecting" instead of "Protect from automatic
removal", to take it back off the list. The menu's first item, "Details",
opens the device view — as does tapping the row itself.

![Device view of a client with its details, entities and actions](docs/panel-device-view-en.png)

The device view is a dialog over the table (on a phone a sheet sliding up
from the bottom). Its header shows the name, status and protection as pills
and the hostname; right below sit the quick actions "Open HA device page"
and "Protect" / "Stop protecting".

Below that are the **statistics tiles** with the value of the last 24
hours: availability (percentage and outages), WiFi (median signal strength
with the WiFi fan, wireless clients only) and response time (only while
ping is active). The values come with the client list; tapping a tile opens
a sub-window with a range switch (24 h / 7 days / 30 days, shared by all
sub-windows and saved per user) and a chart. Tabs at the top (Availability
/ WiFi / Response time, on phones shortened to "Uptime / WiFi / Ping")
switch between the device's statistics without closing the window; they
only appear when there is more than one. Loading only happens there;
the X closes only the sub-window, the device view behind it stays open.

The **"WiFi signal"** sub-window shows median, best and worst signal
strength, a chart in the WiFi fan colors, the access points used with their
share, and how long the client had no WiFi data (wired or away). The
integration records the signal strength on every poll since 2.15.0, in a
separate file and not in the recorder: 24 hours in 5-minute blocks, 31 days
in hourly blocks.

The "Availability" sub-window shows as a timeline when the client was
reachable (green) and when it wasn't (orange) — for the last 24 hours,
7 days or 30 days (the choice is saved per user). Above it are the
availability in percent, the number of outages, their total and the
longest one; hovering or tapping an outage shows its start, end and
duration, and all outages are listed below (newest first). The data comes
from the integration's own lean availability log: for each client it only
keeps the changes between online and offline, for 31 days and independent
of how long the recorder keeps its data. That's why even the 30-day view
loads instantly. For the time before the log was running (the first days
after updating to 2.7.0), the panel adds the recorder history of the online
entity; for long ranges that can take a few seconds — meanwhile an
loading animation runs (selectable under Settings → Loader: elephant on a ball, cat, hamster in its wheel, penguin with polar bear, runner bird with coyote, or random; stored per user, applied like all settings after "Save"). Periods without data (before the client
was known, while Home Assistant wasn't running or the UniFi controller was
unreachable) are hatched and don't count. If the recording covers less than
10 % of the selected range (for example shortly after installing), the bar
starts at the first data point instead; its time is shown on the left and
the "data only since …" note stays. A Home Assistant restart doesn't
show up as an outage: gaps of up to 5 minutes between two identical states
count as continuous; only longer Home Assistant downtimes are hatched. Real
outages are never affected, only periods without data.
Limitation: outages shorter than
the update interval plus the offline threshold aren't visible.

The "Network" section shows everything
the integration knows about the client as tiles: IP, MAC, hostname, SSID,
access point, signal (dBm, the controller's RSSI value and bars, marked
"last measured" while the client is offline), first seen and last seen with
a relative time, and the connection type. Below follow the linked device
and the client's Home Assistant entities with their current state —
tapping one opens Home Assistant's own entity dialog with history. The
bottom bar holds "Close" and "Remove". After a successful removal the dialog closes by
itself; if an action fails, the error shows inside the dialog. Esc, the ×
button or a click next to the dialog close it. Wired clients don't show the
wireless fields.

Each client can be linked to any Home Assistant device — for example the
Shelly or Sonos device that sits behind this network client. In the device
view, "Link a device…" opens a searchable list of all Home Assistant devices
(name, area, manufacturer); devices that report the same MAC address as the
client are suggested at the top under "Matches the MAC address". Devices
already linked to another client are marked "Already linked to: …" with that
client's name and listed after the free ones; they stay selectable, since one
Home Assistant device can belong to several clients (for example the wired
and the wireless interface of the same device). The "Hide already linked"
switch in the list hides them instead; the setting is saved per Home
Assistant user, and the device linked to the client you are editing always stays
visible. The linked
device then shows with its area and model, "Change" and "Remove link", and a
click on its name opens its device page. The table has an "HA device" column
with the linked device's name, one click away from its device page; the
column can be sorted and the search box finds clients by the linked device's
name and area too.

The link is stored by this integration only; the linked device itself is
never changed. Devices of this integration and of the official UniFi
Network integration can't be linked and don't appear in the list: UniFi
Network creates its own devices for the same clients (and for access points
and switches), so as a link target they would only duplicate the client. A
device that UniFi Network shares with another integration, such as a Shelly,
stays selectable. A link that points to such a device anyway (set before
version 2.2.1) is removed automatically. The link survives
restarts and updates. When the client is removed — by hand or by the purge —
the link goes with it, and a client created again later has to be linked
again; protecting a client keeps it (and its link) from being purged. If the
linked device is deleted in Home Assistant, the link is dropped
automatically. Deliberately no merging via MAC address: that would tie this
integration's devices to other integrations' devices, and removing a client
could then take the other device with it.

IP, MAC, hostname, SSID, access point and each entity ID have a small copy
button next to them that puts exactly that value on the clipboard — for an
entity only its ID, for example `sensor.unifi_dynamic_…_connection`. The
icon turns into a check mark for a moment and Home Assistant shows a short
"Copied: …" message at the bottom. Copying also works when Home Assistant is
reached over plain `http://`, where browsers don't offer the clipboard API:
the panel then falls back to the browser's older copy command.

"First seen" comes from the controller's own `first_seen` field, so it also
covers clients from before the installation. If the controller doesn't
supply it, the integration uses the time it first saw the client itself —
except for clients already known when the integration was set up or updated,
which show "unknown" instead of a made-up date.

A tap on a row used to lead straight to the device page and away from the
panel, which happened too easily while scrolling. The dialog is guarded
against that: a swipe never counts as a tap anyway, and a tap within 300 ms
of scrolling (the one that stops a flick on a phone), a tap while a row menu
is open (it only closes the menu) and selecting text (for example to copy a
MAC) don't open it either.

Push notifications about a single client link to
`/unifi-dynamic?entry=<entry id>&mac=<mac>`; the panel opens that client's
device view and then removes the parameters from the address, so reloading
doesn't reopen it. This also works when the panel is already open. A client
that no longer exists shows a notice instead. Whoever doesn't use the panel
can switch the target back to the Home Assistant device page in the options
("Tapping a device notification opens", push section).

With more than one UniFi host configured, the table
shows a host column and lists clients from all of them together rather than
splitting into one panel per host.

The menu positions itself against the button's actual on-screen location
and opens upward automatically when there is not enough room below —
needed because the table itself scrolls, which would otherwise clip the
menu for rows near the bottom of the visible area. The integration's icon
appears at the start of the toolbar, next to the search box, reusing the
image already served for push notifications; it hides itself rather than
showing a broken-image icon if that fails to load.

On Home Assistant 2026.9 and later the panel reaches from the top to the
bottom edge of the screen, like Home Assistant's own pages: on the iPhone it
keeps the status bar at the top free itself, the table scrolls down to the
bottom edge and its last row as well as the button bars of the dialogs stay
above the home indicator; in landscape it keeps the side edges free. On a
narrow screen such as the iOS/Android companion apps (or with the sidebar
hidden) a menu button sits in a bar of its own above the toolbar, as in the
Device Panel; it opens Home Assistant's sidebar and shows a dot for pending
notifications, like Home Assistant's own. There is no separate header bar
with the title any more. On older versions (before 2026.9) the header bar
above the panel — title and, on a narrow screen, the menu button with its
dot — is Home Assistant's own, the same one its built-in panels use. In
both cases the search box and filters stay in place; only the table scrolls, up/down and, on a phone where not all
columns fit, sideways. The column headers stay at the top while scrolling
down and move along with their columns when scrolling sideways.

Technically the panel is registered on Home Assistant 2026.9 and later as a
custom panel (`panel_custom`) with `embed_iframe` and `handle_safe_area`:
Home Assistant loads `panel/entry.js` into an iframe of its own, creates the
panel element there and passes the safe-area insets into it; the panel keeps
them free itself. Older versions don't know `handle_safe_area`; there it is
registered as one of Home Assistant's built-in iframe panels, pointing at
`panel/panel.html` inside this integration — the same approach as e.g.
Orphan Cleaner. Home Assistant then draws the header bar around the iframe.
In both cases the panel runs in a document of its own with a fixed height,
which is what lets the table area scroll on its own. The page inside uses Home Assistant's existing,
already signed-in connection from the surrounding window (no separate login
or token), and takes over the active theme's colors so it matches light and
dark mode. The table itself is a self-contained Web Component with no
external library and no build step — the Marketplace (HACS before Home
Assistant 2026.11) installs this integration as a plain file copy, so there is nothing to bundle. It talks to the backend
through 15 WebSocket commands under `unifi_dynamic/`: the table
(`list_clients`, `list_hubs`), removing and protecting (`remove_client`,
`exclude_client`, `unexclude_client`), device links (`list_devices`,
`link_device`), history (`availability`, `ping_history`,
`signal_history`), settings (`get_options`, `set_options`, `set_panel`,
`version`) and the connection (`set_connection`). Removing and protecting
are thin wrappers around the same coordinator logic the notification
actions and the `remove_client` action already use — no separate removal or
exclusion logic exists for the panel. All commands require administrator
rights, matching the panel's own `require_admin` setting.

Panel text is bilingual like the notifications, but the language source
differs on purpose: the panel reads `hass.language`, the signed-in user's
own frontend language, because a panel renders per browser session for
whoever is looking at it — unlike a notification the integration sends out
without knowing who will read it, which uses the instance's configured
`hass.config.language` instead.

## How it works

The integration queries `/stat/sta`, the list of active clients. A client that
no longer appears does not vanish immediately: its last state stays in the
cache and ages. The basis for this is an own timestamp written on every
sighting, not the UniFi field `last_seen`. That removes any issue with
millisecond variants, missing values and a deviating controller clock.

A client counts as **offline** once it has not been seen for more than three
polling intervals, and at least 60 seconds. At a 30-second interval that is
90 seconds, at 2 minutes it is 6 minutes: a single missed poll is never
enough.

**"Last seen" and the recorder:** while a client is online, the "Last seen"
sensor and the `last_seen` and `rssi` attributes of the online sensor only
advance in 5-minute steps. Every change is an entry in Home Assistant's
database; without this, every poll would add two per online client (about
290,000 per day for 50 clients at 30 seconds). When a client goes offline,
"Last seen" immediately shows the exact last contact. For "is the device
there?" use the online sensor, which switches immediately; an automation on
"Last seen older than X" works for X above 5 minutes.

**Own files:** cache, availability log, WiFi and ping history live under
`.storage/`. They are written at the latest 1 minute (cache), 2 minutes
(availability) or 5 minutes (WiFi, ping) after a change, and when Home
Assistant shuts down. A crash or power cut therefore costs at most that
span.

If Home Assistant went more than an hour without a successful poll, the
downtime is credited to every timestamp. Otherwise a restart after a longer
standstill would classify all clients as overdue at once. Since 2.24.0 the
same applies when the controller was unreachable (or rejected the API key)
for more than an hour while Home Assistant kept running: the first
successful poll credits the gap.

The purge measures ages against the last successful poll, not against the wall
clock, and is skipped entirely when that poll is more than an hour old. A
controller that is unreachable would otherwise let every timestamp age on
while no client had actually disappeared, and the run would delete a still
existing inventory. A skipped run is reported and states how long the
controller has been silent.

The "Never remove" button ("Nie entfernen" in German) in the new-device
notification writes to the same `purge_exclude` option the dialog edits, so
both ways stay in sync. Entry id and MAC travel inside the action key; the
integration listens for `mobile_app_notification_action` and ignores
everything that is not its own. Note that saving the options dialog
overwrites an addition made while the dialog was open, because it always
writes the list it loaded on opening.

"Remove now" ("Jetzt entfernen") deletes the client on the spot, ignoring
both the threshold and the exclusion list. It is meant for clients that have
already left the network: an active one is recreated by the next poll, with
fresh entity ids, and reported as a new device again.

A failure while handling either action is now always logged with the action
kind, MAC and entry id, instead of only the confirmation step being covered.
With debug logging enabled for `custom_components.unifi_dynamic`, a tap that
reaches Home Assistant logs "Meldungsaktion ... empfangen" immediately; if
that line never appears after a tap, the event is not reaching Home Assistant
at all, which points at the phone or companion app rather than at the
integration.

Both action buttons set `"behavior": "background"` explicitly, so tapping
one only fires the event and does not navigate the app anywhere. The
confirmation push uses its own notification tag rather than the tag of the
original new-device notification: iOS removes a notification from
Notification Center as soon as an action on it is tapped, and a confirmation
arriving right after with the same tag would, depending on timing, sometimes
not show as a new banner at all.

Every notification and persistent-notification text, including these two
button labels, is bilingual. The language is picked per message from
`hass.config.language`, the instance's configured language: German for
`de`/`de-*`, English as the fallback for anything else. This is the
instance's language, not necessarily the language of the phone the
notification is read on — for most single-household setups the two match.
All message text lives in `msg.py`, both languages side by side per message,
separate from `strings.json`/`translations/*.json`, which only cover the
options dialog and are rendered client-side by the Home Assistant frontend.

Because a failed poll is not treated as a coordinator error — the cache is
passed on so short outages do not turn every entity unavailable — an outage
would otherwise go unnoticed until the next purge run. Consecutive failures are
therefore counted, and reaching the configured number reports the outage right
away; the counter resets on every success, so isolated hiccups never add up.
The all-clear, including the duration, goes out with the first poll that
succeeds.

That threshold governs reporting only. The purge keeps its own one-hour
threshold, because a short outage does not endanger the inventory and a
sensitive reporting setting should not start suspending the daily run.

The image shown in push notifications is served by the integration itself:
the `brand/` folder is registered as a static path under `/unifi_dynamic/`,
the same mechanism behind `/local/`. The image is optional: if it is missing,
only the image is left out, the tap target and the tag stay. If a notify
target rejects the extra data as a whole, the message is sent again without
it — then without image, tap target and tag.

The tap target is sent as `url` and as `clickAction`, because iOS reads the
first key and Android only the second. On iOS the companion app asks "Open
URL?" the first time a notification with a URL is tapped. That prompt belongs
to the app, not to this integration: it is governed by "Confirm before opening
URL" in the app's general settings and can be turned off permanently with
"Always Open" in the prompt itself.

Access point names come from `/stat/device`. That list is fetched far less
often than the client list and kept in the cache. If the request fails, the
sensors show the access point's MAC instead.

### Failed polls and the error log

If a poll of the controller fails, the integration keeps the last known
values (no entity turns unavailable). Since 2.25.0:

- **One retry for short server errors:** after HTTP 500, 502, 503 or 504
  the request is repeated once after 2 seconds (a `Retry-After` of up to
  10 seconds is respected; a longer one means no retry). Both attempts
  together count as one failed poll for "Considered down after (polls)".
  No retry after a timeout, 401, 403 or 429. The retry only bridges such
  errors; their cause lies in the controller.
- **Log:** a single failure that recovers at once only appears in the
  debug log. From the third failed poll in a row there is one warning
  with endpoint, status, response time and the cleaned error text, and
  after the recovery one info line with duration and number of failed
  polls. A rejected API key (401/403) is still reported at once.
- **Error log:** every failed request to `stat/sta` (client list) and
  `stat/device` (access point names) is kept per hub in a file of its own:
  time, endpoint (path only), attempt, kind (`http`, `timeout`,
  `network`, `invalid_json`), status or exception, response time,
  `Content-Type`, `Retry-After` and `Server` headers, the error text
  (HTML error pages without CSS and scripts, 500 characters), the number
  of the failed poll in a row and the seconds since the last success.
  In addition hourly counters per endpoint: requests, errors by kind,
  mean and maximum response time. At most 500 entries and 14 days of
  counters. Never stored: API key, host, request headers, cookies, the
  content of successful responses.
- **Download:** Settings → Devices & services → UniFi Dynamic Clients →
  ⋮ → *Download diagnostics* contains version, polling interval, the error
  log and the counters. API key, host, MAC and IP addresses and client
  names are replaced, in free texts too.

## Development and tests

The tests live under `tests/` and run on every push as a GitHub Action
(`.github/workflows/tests.yml`):

- **Python with a real Home Assistant** (`pytest-homeassistant-custom-component`):
  setup with site selection, reconfigure, coordinator (site path, offline
  threshold, "Last seen", saving while running) and translations, plus
  older tests with stubs (`tests/legacy/`). Run with Python 3.13:
  `pip install pytest-homeassistant-custom-component` and `python -m pytest`.
- **Panel** (`tests/panel/`): a replica of the Home Assistant UI with made-up
  data and more than 20 Playwright suites for desktop and phone. Run with
  `npm ci`, `npx playwright-core install chromium` and `node run.mjs`
  (single suites: `node run.mjs settings version`). Screenshots go to
  `tests/panel/output/`.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## License

See [LICENSE](LICENSE).

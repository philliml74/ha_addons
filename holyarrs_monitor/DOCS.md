# HolyArrs Monitor for Home Assistant

HolyArrs Monitor is a Home Assistant OS add-on (called an app in current Home Assistant versions). It polls an existing HolyArrs server and publishes these sensors.

| Entity ID | What it measures |
| --- | --- |
| `sensor.holyarrs_library_titles` | Titles visible to the API key |
| `sensor.holyarrs_movies` | Visible movies in the library |
| `sensor.holyarrs_shows` | Visible TV shows in the library, one per show |
| `sensor.holyarrs_recent_downloads` | Rows in the 100 most recent download entries, including finished entries |
| `sensor.holyarrs_downloading` | Entries with phase `downloading` among the 100 most recent download rows |
| `sensor.holyarrs_health_issues` | Health checks with a confirmed warning or error |
| `sensor.holyarrs_needs_decision` | Entries on HolyArrs’ Needs a decision screen |
| `sensor.holyarrs_library_on_disk` | Movies, episodes, and tracks with their main copy on disk |
| `sensor.holyarrs_library_missing` | Released movies, episodes, and tracks missing their main copy with nothing on the way |
| `sensor.holyarrs_missing_movies` | Missing released movies with nothing on the way |
| `sensor.holyarrs_missing_episodes` | Missing aired TV episodes with nothing on the way |
| `sensor.holyarrs_albums` | Included albums for artists in the library |
| `sensor.holyarrs_missing_albums` | Included albums with at least one missing track |
| `sensor.holyarrs_library_downloading` | Movies, episodes, and tracks whose main copy is on the way |

## Install locally

1. Copy the whole `holyarrs_monitor` directory into the Home Assistant OS `/local_apps` directory (`/addons` on older installations).
2. Open **Settings → Apps → Install app → ⋮ → Check for updates** and install **HolyArrs Monitor** from the local apps section.
3. [Create a HolyArrs API key](#create-a-holyarrs-api-key).
4. Open the add-on’s **Configuration** tab, fill in the options below, save, and start the add-on.
5. Find the sensors under **Developer Tools → States** after the first poll.

## Create a HolyArrs API key

1. Sign in to HolyArrs.
2. Open **Settings → People → Sign-in and security**.
3. Enter your HolyArrs password if prompted.
4. Scroll to the bottom of the page and find **API keys**.
5. Enter a name for the key, such as **HolyArrs Monitor**, and click **Make Key**.
6. Copy the full key when it appears. HolyArrs displays it only once.
7. In Home Assistant, open **Settings → Apps → HolyArrs Monitor → Configuration**, paste the key into `api_key`, and save. Restart the add-on if it is already running.

For health and decision counts, the HolyArrs account that creates the key also needs the `manage_library` permission.

| Option | Value |
| --- | --- |
| `holyarrs_url` | The HolyArrs base URL reachable from Home Assistant, such as `http://holyarrs.local:6262`. Include the port if your server uses a non-default port and any reverse-proxy prefix. Leave off `/api/v1` because the add-on appends it automatically. |
| `api_key` | The HolyArrs API key with read access. |
| `poll_interval` | Seconds between polls. Defaults to 60. Accepts 15–3600. |

The add-on polls `/api/v1/titles`, `/api/v1/downloads/view?limit=100`, `/api/v1/health/checks`, `/api/v1/needs-decision`, `/api/v1/calendar`, and `/api/v1/home` using the `X-Api-Key` header. It also reads `/api/v1/titles/{id}/albums` for each current artist. These requests use the `read` scope. Singles are excluded from both album counts. Both report zero when there are no artists and unavailable when an album request fails. Health checks and decision counts also require the HolyArrs account to have `manage_library` permission. Home library totals sum the enabled media kinds visible to that account. A missing-item sensor is unavailable when its media kind is absent from the Home summary.

The add-on publishes through the [Supervisor Core API proxy](https://contributors.home-assistant.io/apps/guides/communication/). Sensors are runtime states and reappear on the next successful publish after a Home Assistant restart. If a HolyArrs request fails, its sensor becomes unavailable and the add-on retries on the next poll. Check the add-on log for any HTTP errors. If the container exits abruptly, its last published states can remain visible until the next update or Core restart.

## Show HolyArrs events on the Home Assistant calendar

1. Set `calendar_password` to a separate password of at least 16 characters in the add-on configuration. Restart HolyArrs Monitor and copy the **Calendar feed** URL from the add-on log.
2. In **Settings → Devices & services → Add integration**, select **Remote Calendar**.
3. Name it **HolyArrs**, paste the feed URL, then enter username `holyarrs` and your calendar password when prompted. Open **Calendar** to see the events.

The password enables a feed on Home Assistant's internal app network and uses HolyArrs' next 30 days. Timed episodes use their actual air time and their runtime, or 30 minutes if the runtime is missing. Date-only releases are all-day events. Unknown release types are logged and skipped. The add-on refreshes the feed on each poll and serves the last successful feed if HolyArrs is temporarily unreachable. Remote Calendar fetches it every 24 hours by default. For more frequent refreshes, use an automation that calls `homeassistant.update_entity` on the HolyArrs calendar. [Remote Calendar documentation](https://www.home-assistant.io/integrations/remote_calendar/)

The new feed replaces `sensor.holyarrs_calendar_entries`. A Core restart clears any leftover count state.

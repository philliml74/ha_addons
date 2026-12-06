# Home Assistant Event Relay

This prototype is preserved for review. The current source and setup instructions are under [Home Assistant Sync (`ha-sync`)](../ha-sync/).

A HolyArrs developer plugin that sends library imports, download failures, and health changes to the Home Assistant event bus as `holyarrs_event`. This is developer-mode source for public review. Before building, replace the example hostname `ha.example.com` in both `main.go` and `holyarrs-plugin.json` with the hostname of your Home Assistant HTTPS endpoint. HolyArrs grants outbound access to the host declared in the manifest.

1. Extract the archive for your Linux architecture into HolyArrs' `/config/plugins/_dev/`.
2. Open **Plugins** in HolyArrs, install **Home Assistant Event Relay** from the developer folder, and approve the requested website and event access.
3. In plugin settings, enter your Home Assistant access token in the secret field. Keep **Forward live events** off for the first test.
4. In Home Assistant, open **Developer Tools → Events**. Enter `holyarrs_event` under **Listen to events** and start listening.
5. In HolyArrs, click **Send a test event**. Verify Home Assistant shows event data with `event: library.import` and `test: true`. HolyArrs logs show whether Home Assistant accepted the request.
6. Enable **Forward live events** when ready. In automations, filter for the event type you want and use `test: false` to exclude test deliveries.

The relay sends the event type, event ID, delivery ID, timestamp, test flag, and a limited payload containing the moment, event kind, and subject. Delivery is best effort. Failed posts are logged and skipped. No Home Assistant add-on is required.

## Publish sensor snapshots

In version 0.2.0, reload the plugin and approve the additional HolyArrs read permissions. Turn on **Publish sensor snapshots** in the plugin settings. The first snapshot runs when the plugin starts, then waits for the configured sensor interval before polling again. In **Home Assistant → Developer Tools → States**, filter for `sensor.holyarrs_push_`.

The plugin publishes 12 counts covering library totals, movies, shows, recent and active downloads, health issues, decisions, on-disk items, missing items, items on the way, missing movies, and missing TV episodes. If a source endpoint fails, the sensors for that group report unavailable. The prefix allows the push sensors to run alongside the existing Monitor add-on during comparison.

## Sync upcoming releases to a Local Calendar

Version 0.3.0 adds an optional calendar sync. Create a dedicated **Local Calendar** in Home Assistant under **Settings → Devices & services → Add integration**. Copy the calendar entity ID from **Developer Tools → States**.

Reload the relay and approve **Calendar read**. In the relay's settings, enter the entity ID in **Home Assistant Local Calendar entity ID**. The relay runs a sync at startup and again after the configured calendar interval. It reads a 30-day window from HolyArrs and sends individual events to Home Assistant. It updates matching events and removes future events that it previously created when they disappear from that window. Events without the relay's marker are ignored. An empty calendar entity setting disables sync.

The Home Assistant HTTPS endpoint must allow WebSocket connections at `/api/websocket`. Check HolyArrs logs for **Home Assistant calendar synced** or **Home Assistant calendar is current**. The second sync should report that the calendar is current when the source schedule hasn't changed.

Build from the relay directory using `GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -o plugin .`. Use `GOARCH=arm64` for ARM64.


## Sync intervals

Set **Sensor sync interval (seconds)** to 15–86400 seconds (default 60) and **Calendar sync interval (seconds)** to 60–86400 seconds (default 300). Both syncs run at startup when enabled. Each interval starts after the previous pass completes. Blank or out-of-range values use the default. Live events are forwarded as they occur.


## Download counts and plugin permissions

The relay calls `GET /api/v1/downloads/view?limit=100` with HolyArrs' built-in plugin token and the approved `downloads.read` scope. In a reproduced comparison on HolyArrs 1.3.6 and 1.3.10, an account API key used by the Home Assistant add-on saw 32 recent downloads and the relay reported 0. The two sensors reported within two seconds of one another, and the plugin showed no refused calls.

The upstream [scope map](https://github.com/HolyArrs/HolyArrs/blob/main/app/backend/internal/accounts/plugin_scopes.json) allows the endpoint under `downloads.read`. The [download handler](https://github.com/HolyArrs/HolyArrs/blob/main/app/backend/internal/downloads/routes_downloads.go#L332) also checks the caller's `manage_library` account permission before choosing which rows to show. Until the maintainers confirm a supported way for a plugin to access server-wide counts, treat the relay's recent and active download sensors as counts of the rows visible to its token.

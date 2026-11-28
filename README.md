# Home Assistant Add-ons

## HolyArrs Monitor

HolyArrs Monitor is a Home Assistant OS add-on (called an app in current Home Assistant versions). It polls an existing HolyArrs server and publishes these sensors.

| Entity ID | What it measures |
| --- | --- |
| `sensor.holyarrs_library_titles` | Titles visible to the API key |
| `sensor.holyarrs_movies` | Visible movies in the library |
| `sensor.holyarrs_shows` | Visible TV shows in the library, one per show |
| `sensor.holyarrs_recent_downloads` | Rows in the 100 most recent download entries, including finished entries |
| `sensor.holyarrs_downloading` | Entries with phase `downloading` among the 100 most recent download rows |
| `sensor.holyarrs_requests` | Total requests visible to the API key |
| `sensor.holyarrs_pending_requests` | Visible requests awaiting approval |

## Install from GitHub

1. Open **Settings → Apps → Install app → ⋮ → Repositories**.
2. Add `https://github.com/philliml74/ha_addons`.
3. Install **HolyArrs Monitor**, then follow the configuration and start steps below.

## Install locally

1. Copy the whole `holyarrs_monitor` directory into the Home Assistant OS `/local_apps` directory (`/addons` on older installations).
2. Open **Settings → Apps → Install app → ⋮ → Check for updates** and install **HolyArrs Monitor** from the local apps section.
3. In HolyArrs, create an API key under **My account** with the `read` scope.
4. Open the add-on’s **Configuration** tab, fill in the options below, save, and start the add-on.
5. Find the sensors under **Developer Tools → States** after the first poll.

| Option | Value |
| --- | --- |
| `holyarrs_url` | The address reachable from Home Assistant, such as `https://holyarrs.example.com`. Include any configured URL prefix. |
| `api_key` | The HolyArrs API key with the `read` scope. |
| `poll_interval` | Seconds between polls. Defaults to 60. Accepts 15–3600. |

The add-on reads `GET /api/v1/titles`, `GET /api/v1/downloads/view?limit=100`, and `GET /api/v1/asks?limit=1` using the `X-Api-Key` header. The request sensors use `total` and `counts.pending`, which cover all visible requests even though the response includes only one request row. Library and request counts reflect the account’s permissions and enabled HolyArrs features.

The add-on publishes through the [Supervisor Core API proxy](https://contributors.home-assistant.io/apps/guides/communication/). Sensors are runtime states and reappear on the next successful publish after a Home Assistant restart. If a HolyArrs request fails, its sensor becomes unavailable and the add-on retries on the next poll. Check the add-on log for any HTTP errors. If the container exits abruptly, its last published states can remain visible until the next update or Core restart.

## Add another add-on

Create a new top-level directory with its own `config.yaml`, unique slug, and container build files. Home Assistant discovers add-ons under the shared root `repository.yaml`.

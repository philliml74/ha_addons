# HolyArrs Monitor

HolyArrs Monitor connects Home Assistant to an existing HolyArrs server. It polls every 60 seconds by default and provides sensors for dashboards and automations.

## What it monitors

- **Library** — total titles, separate movie, TV show, and album counts, and counts of items on disk, missing, or on the way. Missing movies, missing TV episodes, and missing albums also have their own sensors.
- **Downloads** — recent download entries and items actively downloading.
- **Health and decisions** — health checks with warnings or errors and items awaiting a manual decision. These require the HolyArrs account behind the API key to have `manage_library` permission.
- **Upcoming releases** — an optional, password-protected calendar feed of movie releases, TV air dates, and album releases for the next 30 days. Subscribe using Home Assistant’s **Remote Calendar** integration.

## Getting started

[![Add repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fphilliml74%2Fha_addons)

If you’re viewing this on GitHub, use the badge to add the repository to Home Assistant.

1. Install **HolyArrs Monitor**.
2. In HolyArrs, [create an API key](https://github.com/philliml74/ha_addons/blob/main/holyarrs_monitor/DOCS.md#create-a-holyarrs-api-key).
3. Open the add-on’s **Configuration** tab. Enter the HolyArrs base URL and API key. Include any reverse-proxy prefix and leave off `/api/v1`.
4. Save and start the add-on. After the first poll, open **Developer Tools → States** and filter for `sensor.holyarrs_`.

For the full sensor list, calendar setup, and polling options, open the add-on’s **Documentation** tab or read the [HolyArrs Monitor setup guide](https://github.com/philliml74/ha_addons/blob/main/holyarrs_monitor/DOCS.md).

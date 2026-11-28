"""Poll HolyArrs and publish aggregate counts through the Supervisor Core proxy."""

import json
import logging
import os
from pathlib import Path
import signal
from threading import Event
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

LOGGER = logging.getLogger(__name__)
CORE_URL = "http://supervisor/core/api/states/sensor.holyarrs_"
TIMEOUT = 10

SENSOR_GROUPS = {
    "titles": (
        ("library_titles", "Library titles"),
        ("movies", "Movies"),
        ("shows", "TV shows"),
    ),
    "downloads/view?limit=100": (
        ("recent_downloads", "Recent downloads"),
        ("downloading", "Downloading"),
    ),
    "health/checks": (
        ("health_issues", "Health issues"),
    ),
    "needs-decision": (
        ("needs_decision", "Needs a decision"),
    ),
    "calendar": (
        ("calendar_entries", "Upcoming calendar entries"),
    ),
    "home": (
        ("library_on_disk", "Library items on disk"),
        ("library_missing", "Missing library items"),
        ("library_downloading", "Library items on the way"),
        ("missing_movies", "Missing movies"),
        ("missing_episodes", "Missing TV episodes"),
    ),
}


class NoRedirects(HTTPRedirectHandler):
    """Keep credentials scoped to the configured destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(NoRedirects())


def load_settings():
    options = json.loads(Path("/data/options.json").read_text(encoding="utf-8"))
    url = options["holyarrs_url"].strip().rstrip("/")
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"https", "http"} or not parsed.hostname
        or parsed.username is not None or parsed.password is not None
        or "?" in url or "#" in url
    ):
        raise ValueError("Set holyarrs_url to an HTTP(S) base URL.")
    parsed.port  # Validate an explicitly supplied port.
    key = options["api_key"].strip()
    if not key or not key.isascii() or any(ord(char) < 33 or ord(char) == 127 for char in key):
        raise ValueError("Set api_key to a HolyArrs API key.")
    interval = options["poll_interval"]
    if type(interval) is not int or not 15 <= interval <= 3600:
        raise ValueError("Set poll_interval to an integer from 15 to 3600.")
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise ValueError("Supervisor token is missing.")
    return url, key, interval, token


def fetch_payload(base_url, key, endpoint):
    request = Request(
        f"{base_url}/api/v1/{endpoint}",
        headers={"X-Api-Key": key, "Accept": "application/json"},
    )
    with OPENER.open(request, timeout=TIMEOUT) as response:
        payload = json.load(response)
    if not isinstance(payload, dict):
        raise ValueError("Unexpected HolyArrs response shape")
    return payload


def rows(payload, field):
    value = payload[field]
    # Go APIs can serialize an empty slice as JSON null.
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError("Unexpected HolyArrs list")
    return value


def sensor_counts(endpoint, payload):
    if endpoint == "titles":
        titles = rows(payload, "titles")
        return (
            len(titles),
            sum(title.get("kind") == "movie" for title in titles),
            sum(title.get("kind") == "show" for title in titles),
        )
    if endpoint == "downloads/view?limit=100":
        downloads = rows(payload, "downloads")
        return len(downloads), sum(row.get("phase") == "downloading" for row in downloads)
    if endpoint == "health/checks":
        states = [check.get("confirmed") or check.get("state") for check in rows(payload, "checks")]
        if any(state not in ("ok", "warning", "error") for state in states):
            raise ValueError("Unexpected HolyArrs health check state")
        return (sum(state != "ok" for state in states),)
    if endpoint == "needs-decision":
        return (nonnegative_count(payload["count"]),)
    if endpoint == "calendar":
        return (len(rows(payload, "dates")),)

    library = payload["library"]
    if not isinstance(library, dict) or not all(
        kind in ("movie", "show", "artist") and isinstance(counts, dict)
        for kind, counts in library.items()
    ):
        raise ValueError("Unexpected HolyArrs Home library summary")
    totals = tuple(
        sum(nonnegative_count(counts[field]) for counts in library.values())
        for field in ("on_disk", "missing", "downloading")
    )
    return (
        *totals,
        library.get("movie", {}).get("missing", "unavailable"),
        library.get("show", {}).get("missing", "unavailable"),
    )


def nonnegative_count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Unexpected HolyArrs count")
    return value


def publish_count(token, sensor_id, name, count):
    request = Request(
        CORE_URL + sensor_id,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        data=json.dumps({
            "state": str(count),
            "attributes": {"friendly_name": f"HolyArrs {name}", "state_class": "measurement"},
        }).encode("utf-8"),
        method="POST",
    )
    try:
        with OPENER.open(request, timeout=TIMEOUT):
            pass
    except HTTPError as error:
        LOGGER.warning("Home Assistant rejected %s (HTTP %s)", sensor_id, error.code)
        error.close()
    except (OSError, ValueError):
        LOGGER.warning("Could not publish %s to Home Assistant", sensor_id)


def poll(base_url, key, token, stopping):
    for endpoint, sensors in SENSOR_GROUPS.items():
        if stopping.is_set():
            break
        counts = ("unavailable",) * len(sensors)
        try:
            counts = sensor_counts(endpoint, fetch_payload(base_url, key, endpoint))
        except HTTPError as error:
            LOGGER.warning("HolyArrs rejected %s (HTTP %s)", endpoint, error.code)
            error.close()
        except (KeyError, OSError, ValueError):
            LOGGER.warning("Could not read %s from HolyArrs", endpoint)
        for (sensor_id, name), count in zip(sensors, counts):
            if stopping.is_set():
                return
            publish_count(token, sensor_id, name, count)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        base_url, key, interval, token = load_settings()
    except (KeyError, OSError, TypeError, ValueError, AttributeError):
        LOGGER.error("Check holyarrs_url, api_key, poll_interval, and Supervisor access.")
        return 1

    stopping = Event()

    def stop(signum, frame):
        stopping.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    LOGGER.info("Polling HolyArrs every %s seconds", interval)
    while not stopping.is_set():
        poll(base_url, key, token, stopping)
        stopping.wait(interval)

    for sensors in SENSOR_GROUPS.values():
        for sensor_id, name in sensors:
            publish_count(token, sensor_id, name, "unavailable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

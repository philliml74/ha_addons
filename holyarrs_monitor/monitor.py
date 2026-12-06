"""Poll HolyArrs and publish aggregate counts through the Supervisor Core proxy."""

from base64 import b64encode
from hmac import compare_digest
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import signal
import socket
from threading import Event, Thread
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

LOGGER = logging.getLogger(__name__)
CORE_URL = "http://supervisor/core/api/states/sensor.holyarrs_"
TIMEOUT = 10

ALBUM_SENSORS = (
    ("albums", "Albums", "mdi:album"),
    ("missing_albums", "Missing albums", "mdi:album"),
)
CALENDAR_LABELS = {
    "cinema": "Cinema release",
    "digital": "Digital release",
    "physical": "Disc release",
    "episode": "TV episode",
    "album": "Album release",
}

SENSOR_GROUPS = {
    "titles": (
        ("library_titles", "Library titles", "mdi:bookshelf"),
        ("movies", "Movies", "mdi:movie"),
        ("shows", "TV shows", "mdi:television"),
    ),
    "downloads/view?limit=100": (
        ("recent_downloads", "Recent downloads", "mdi:history"),
        ("downloading", "Downloading", "mdi:download"),
    ),
    "health/checks": (
        ("health_issues", "Health issues", "mdi:heart-pulse"),
    ),
    "needs-decision": (
        ("needs_decision", "Needs a decision", "mdi:help-circle-outline"),
    ),
    "calendar": (),
    "home": (
        ("library_on_disk", "Library items on disk", "mdi:harddisk"),
        ("library_missing", "Missing library items", "mdi:file-alert-outline"),
        ("library_downloading", "Library items on the way", "mdi:tray-arrow-down"),
        ("missing_movies", "Missing movies", "mdi:movie-off-outline"),
        ("missing_episodes", "Missing TV episodes", "mdi:television-off"),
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
    password = options.get("calendar_password") or ""
    return url, key, interval, token, password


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


def calendar_text(value):
    return (value.replace("\\", "\\\\").replace("\r\n", "\n").replace("\r", "\n")
            .replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;"))


def calendar_line(line):
    # iCalendar folds long lines at 75 octets, without splitting UTF-8 characters.
    parts = []
    current = bytearray()
    for char in line:
        encoded = char.encode("utf-8")
        if len(current) + len(encoded) > 75:
            parts.append(bytes(current))
            current = bytearray(b" ")
        current.extend(encoded)
    parts.append(bytes(current))
    return b"\r\n".join(parts)


def calendar_event(entry):
    kind = entry["kind"]
    name = entry["name"]
    label = CALENDAR_LABELS[kind]
    if kind == "episode":
        season, episode = entry.get("season"), entry.get("episode")
        if type(season) is int and type(episode) is int:
            name += f" S{season:02d}E{episode:02d}"
        if entry.get("episode_name"):
            name += f" · {entry['episode_name']}"
    elif kind == "album" and entry.get("album"):
        name += f" · {entry['album']}"

    if kind == "episode" and entry.get("timed"):
        start = datetime.fromisoformat(entry["date"].replace("Z", "+00:00"))
        if start.tzinfo is None:
            raise ValueError("Timed episode has no time zone")
        start = start.astimezone(timezone.utc)
        runtime = entry.get("runtime")
        end = start + timedelta(minutes=runtime if type(runtime) is int and runtime > 0 else 30)
        dates = (f"DTSTART:{start:%Y%m%dT%H%M%SZ}", f"DTEND:{end:%Y%m%dT%H%M%SZ}")
    else:
        day = date.fromisoformat(entry.get("air_day") or entry["date"][:10])
        end = day + timedelta(days=1)
        dates = (f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{end:%Y%m%d}")

    identity = (
        kind, entry.get("title_id"), entry.get("item_id"),
        entry.get("part_id"), entry.get("season"), entry.get("episode"),
    )
    if not any(identity[1:4]):
        identity += (name, entry["date"])
    uid = sha256(json.dumps(identity).encode()).hexdigest() + "@holyarrs-monitor"
    return uid, (*dates, f"SUMMARY:{calendar_text(name)}", f"DESCRIPTION:{label}")


def render_calendar(entries):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//HolyArrs Monitor//Calendar//EN"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    seen = set()
    for entry in entries:
        kind = entry.get("kind")
        if isinstance(kind, str) and kind not in CALENDAR_LABELS:
            LOGGER.warning("Skipping unknown HolyArrs calendar kind %r", kind)
            continue
        try:
            uid, event_lines = calendar_event(entry)
        except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
            LOGGER.warning("Skipping a HolyArrs calendar entry with invalid event data")
            continue
        if uid in seen:
            continue
        seen.add(uid)
        lines.extend(("BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}", *event_lines, "END:VEVENT"))
    lines.append("END:VCALENDAR")
    return b"\r\n".join(map(calendar_line, lines)) + b"\r\n"


class CalendarServer(ThreadingHTTPServer):
    feed = None


class CalendarHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(TIMEOUT)
        super().setup()

    def do_GET(self):
        if self.path != "/calendar.ics":
            self.send_error(404)
            return
        supplied = self.headers.get("Authorization", "")
        if not compare_digest(supplied.encode(), self.server.authorization):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="HolyArrs Calendar"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        feed = self.server.feed
        if feed is None:
            self.send_error(503)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/calendar; charset=utf-8")
        self.send_header("Content-Length", str(len(feed)))
        self.end_headers()
        self.wfile.write(feed)

    def log_message(self, format, *args):
        pass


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


def album_counts(base_url, key, titles, stopping):
    total = missing = 0
    for title in titles:
        if stopping.is_set():
            return "unavailable", "unavailable"
        if title.get("kind") != "artist":
            continue
        artist_id = nonnegative_count(title["id"])
        if not artist_id:
            raise ValueError("Invalid HolyArrs artist ID")
        payload = fetch_payload(base_url, key, f"titles/{artist_id}/albums")
        for album in rows(payload, "albums"):
            if album.get("type") == "album" and album.get("included") is True:
                total += 1
                missing += nonnegative_count(album["missing"]) > 0
    return total, missing


def nonnegative_count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Unexpected HolyArrs count")
    return value


def publish_count(token, sensor_id, name, icon, count):
    request = Request(
        CORE_URL + sensor_id,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        data=json.dumps({
            "state": str(count),
            "attributes": {
                "friendly_name": f"HolyArrs {name}",
                "state_class": "measurement",
                "icon": icon,
            },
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


def poll(base_url, key, token, stopping, calendar_server):
    for endpoint, sensors in SENSOR_GROUPS.items():
        if stopping.is_set():
            break
        if endpoint == "calendar" and calendar_server is None:
            continue
        counts = ("unavailable",) * len(sensors)
        try:
            payload = fetch_payload(base_url, key, endpoint)
            if endpoint == "calendar":
                calendar_server.feed = render_calendar(rows(payload, "dates"))
            else:
                counts = sensor_counts(endpoint, payload)
        except HTTPError as error:
            LOGGER.warning("HolyArrs rejected %s (HTTP %s)", endpoint, error.code)
            error.close()
        except (KeyError, OSError, ValueError):
            LOGGER.warning("Could not read %s from HolyArrs", endpoint)
        if endpoint == "titles":
            album_totals = ("unavailable", "unavailable")
            if counts[0] != "unavailable":
                try:
                    album_totals = album_counts(base_url, key, rows(payload, "titles"), stopping)
                except HTTPError as error:
                    LOGGER.warning("HolyArrs rejected an artist album request (HTTP %s)", error.code)
                    error.close()
                except (KeyError, OSError, ValueError):
                    LOGGER.warning("Could not read album counts from HolyArrs")
            sensors += ALBUM_SENSORS
            counts += album_totals
        for (sensor_id, name, icon), count in zip(sensors, counts):
            if stopping.is_set():
                return
            publish_count(token, sensor_id, name, icon, count)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        base_url, key, interval, token, password = load_settings()
    except (KeyError, OSError, TypeError, ValueError, AttributeError):
        LOGGER.error("Check holyarrs_url, api_key, poll_interval, and Supervisor access.")
        return 1

    stopping = Event()

    def stop(signum, frame):
        stopping.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    LOGGER.info("Polling HolyArrs every %s seconds", interval)
    calendar_server = None
    if password:
        calendar_server = CalendarServer(("0.0.0.0", 8099), CalendarHandler)
        calendar_server.authorization = b"Basic " + b64encode(f"holyarrs:{password}".encode())
        worker = Thread(target=calendar_server.serve_forever, daemon=True)
        worker.start()
        LOGGER.info("Calendar feed: http://%s:8099/calendar.ics", socket.gethostname())
    try:
        while not stopping.is_set():
            poll(base_url, key, token, stopping, calendar_server)
            stopping.wait(interval)
    finally:
        if calendar_server is not None:
            calendar_server.shutdown()
            worker.join()
            calendar_server.server_close()

    for sensors in SENSOR_GROUPS.values():
        for sensor_id, name, icon in sensors:
            publish_count(token, sensor_id, name, icon, "unavailable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

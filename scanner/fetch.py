"""Polite HTTP: robots.txt, one request per URL per hour, spacing, no bypassing."""
import gzip
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

AGENT = "ClaimWatchBot"
USER_AGENT = f"{AGENT}/1.0 (+https://github.com/benmoroney/claim-watch)"
HOUR = 3600
MIN_DELAY = 5
MAX_BYTES = 12_000_000


class FetchError(Exception):
    pass


class Blocked(FetchError):
    """The site said no. Do not retry another way."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Fetcher:
    def __init__(self, state, save_pages=None, clock=time.time, sleep=time.sleep, opener=None):
        self.state = state  # url -> {at, etag, modified}
        self.clock, self.sleep = clock, sleep
        self.save_pages = Path(save_pages) if save_pages else None
        self.robots, self.last_hit = {}, {}
        self.opener = opener or urllib.request.build_opener(_NoRedirect).open

    def due(self, url, every=HOUR):
        return self.clock() - self.state.get(url, {}).get("at", 0) >= max(every, HOUR)

    def get(self, url):
        """Body text, or None when unchanged or already fetched this hour."""
        if not self.due(url):
            return None
        for _ in range(4):  # follow redirects by hand so robots applies to each hop
            self._check_robots(url)
            old = self.state.get(url, {})
            headers = {}
            if old.get("etag"):
                headers["If-None-Match"] = old["etag"]
            if old.get("modified"):
                headers["If-Modified-Since"] = old["modified"]
            status, info, body = self._request(url, headers)
            entry = {"at": self.clock()}
            if status in (301, 302, 303, 307, 308) and info.get("Location"):
                self.state[url] = entry
                url = urljoin(url, info["Location"])
                if not self.due(url):
                    return None
                continue
            if status == 304:
                self.state[url] = {**old, **entry}
                return None
            if status in (401, 403, 429) or info.get("cf-mitigated"):
                self.state[url] = entry
                raise Blocked(f"HTTP {status} from {urlsplit(url).hostname}")
            if status != 200:
                raise FetchError(f"HTTP {status} for {url}")
            self.state[url] = {**entry, "etag": info.get("ETag"), "modified": info.get("Last-Modified")}
            text = body.decode(info.get_content_charset() or "utf-8", "replace")
            if self.save_pages:
                self._save(url, text)
            return text
        raise FetchError(f"Too many redirects for {url}")

    def forget(self, url):
        """Drop validators so a page that failed to parse is read in full next time."""
        if url in self.state:
            self.state[url] = {"at": self.state[url]["at"]}

    def _check_robots(self, url):
        parts = urlsplit(url)
        root = f"{parts.scheme}://{parts.netloc}"
        if root not in self.robots:
            saved = self.state.get(root + "/robots.txt", {})
            if self.due(root + "/robots.txt"):
                status, _, body = self._request(root + "/robots.txt", {})
                saved = {"at": self.clock(), "status": status, "text": body.decode("utf-8", "replace") if status == 200 else ""}
                self.state[root + "/robots.txt"] = saved
            status = saved["status"]
            rules = RobotFileParser()
            if status == 200:
                rules.parse(saved["text"].splitlines())
            elif status in (401, 403, 429):
                raise Blocked(f"{parts.netloc} refused robots.txt with HTTP {status}, so nothing else was requested")
            elif status in (404, 410):
                rules.allow_all = True
            else:
                raise FetchError(f"robots.txt gave HTTP {status} on {parts.netloc}")
            rules.modified()
            self.robots[root] = rules
        if not self.robots[root].can_fetch(AGENT, url):
            raise Blocked(f"robots.txt rules disallow {url}")

    def _request(self, url, headers):
        name = urlsplit(url).netloc
        rules = self.robots.get(f"{urlsplit(url).scheme}://{name}")
        delay = max(MIN_DELAY, float((rules and rules.crawl_delay(AGENT)) or 0))
        wait = self.last_hit.get(name, -delay) + delay - self.clock()
        if wait > 0:
            self.sleep(wait)
        self.last_hit[name] = self.clock()
        request = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT, "Accept": "text/html,application/rss+xml,application/xml;q=0.9,*/*;q=0.5",
            "Accept-Encoding": "gzip", **headers})
        try:
            response = self.opener(request, timeout=60)
        except urllib.error.HTTPError as error:
            response = error
        except (urllib.error.URLError, OSError) as error:
            raise FetchError(f"{name}: {error}") from error
        with response:
            body = response.read(MAX_BYTES + 1)
            info, status = response.headers, response.status
        if len(body) > MAX_BYTES:
            raise FetchError(f"{url} is larger than {MAX_BYTES} bytes")
        if info.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        return status, info, body

    def _save(self, url, text):
        self.save_pages.mkdir(parents=True, exist_ok=True)
        name = "".join(c if c.isalnum() else "_" for c in url.split("://")[1])[:150]
        (self.save_pages / f"{name}.html").write_text(text, encoding="utf-8")


def load(path, default):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)

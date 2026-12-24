"""Opt-in search-result observation. Never fetch result pages or retain evidence."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import http.client
import json
import re
import time
import threading
from typing import Callable
from urllib.parse import urlencode, urlsplit

from holosim.bounded_http_observer import _DeadlineSocket, BoundedHTTPObserverError

MAX_QUERY = 240
MAX_RESULTS = 5
MAX_BODY = 256 * 1024
TIMEOUT = 8.0
BRAVE_HOST = "api.search.brave.com"
AUTHORITY = {"accepted": False, "truth_claimed": False,
             "write_authority": "NONE", "execution_authority": "NONE"}


class InternetSearchError(ValueError):
    """Invalid request, missing configuration or unavailable provider."""


def strict_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InternetSearchError("Duplicate provider field.")
        result[key] = value
    return result


def _constant(value):
    raise InternetSearchError("Non-finite provider value.")


def _query(value):
    if (type(value) is not str or not value.strip() or len(value) > MAX_QUERY
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise InternetSearchError("Use a nonempty query of at most 240 characters.")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise InternetSearchError("Invalid query text.") from None
    return value.strip()


def _source_url(value):
    if (type(value) is not str or len(value) > 2048 or not value
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value)
            or "\\" in value):
        return None
    try:
        parsed = urlsplit(value)
        parsed.port
        value.encode("utf-8")
    except (ValueError, UnicodeError):
        return None
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username is not None or parsed.password is not None):
        return None
    return value


def _get_json(host, port, secure, target, headers):
    """Direct GET only; TLS verification stays enabled, no proxy or redirects."""
    deadline = time.monotonic() + TIMEOUT
    connection = (http.client.HTTPSConnection if secure else http.client.HTTPConnection)(
        host, port, timeout=TIMEOUT)
    response = None

    def check_time():
        if time.monotonic() >= deadline:
            raise InternetSearchError("Search provider deadline exceeded.")

    try:
        # System DNS and connect/TLS setup use the platform's timeout behavior.
        connection.connect()
        check_time()
        connection.sock = _DeadlineSocket(connection.sock, deadline)
        connection.request("GET", target, headers={
            "Accept": "application/json", "Accept-Encoding": "identity",
            "Connection": "close", **headers})
        response = connection.getresponse()
        if response.status != 200:
            raise InternetSearchError("Search provider returned an unsuccessful HTTP response.")
        if response.getheader("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise InternetSearchError("Search provider did not return JSON.")
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise InternetSearchError("Compressed provider responses are not supported.")
        lengths = response.headers.get_all("Content-Length", [])
        encodings = response.headers.get_all("Transfer-Encoding", [])
        if (len(lengths) > 1 or len(encodings) > 1 or (lengths and encodings)
                or (encodings and encodings[0].lower() != "chunked")):
            raise InternetSearchError("Ambiguous provider response framing.")
        declared = None
        if lengths:
            if not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
                raise InternetSearchError("Invalid provider response size.")
            declared = int(lengths[0])
            if declared > MAX_BODY:
                raise InternetSearchError("Search provider response exceeded its limit.")
        raw = bytearray()
        while len(raw) <= MAX_BODY:
            check_time()
            chunk = response.read1(min(4096, MAX_BODY + 1 - len(raw)))
            check_time()
            if not chunk:
                break
            raw.extend(chunk)
        if len(raw) > MAX_BODY or (declared is not None and len(raw) != declared):
            raise InternetSearchError("Search provider response exceeded its limit or was incomplete.")
        return bytes(raw)
    except (OSError, http.client.HTTPException, BoundedHTTPObserverError):
        # Never echo provider error bodies, URL parameters, credentials or exception details.
        raise InternetSearchError("Search provider unavailable or timed out.") from None
    finally:
        if response is not None:
            response.close()
        connection.close()


class InternetSearch:
    """Bounded search receipt from a configured adapter, not page evidence."""

    def __init__(self, provider: str, fetch: Callable[[str], bytes], *, secret: str = ""):
        if provider not in ("brave", "searxng"):
            raise InternetSearchError("Unsupported search provider.")
        self.provider = provider
        self._fetch = fetch
        self._secret = secret
        self._busy = threading.Lock()

    def search(self, query):
        query = _query(query)
        if self._secret and self._secret in query:
            raise InternetSearchError("Search query contains the configured credential.")
        if not self._busy.acquire(blocking=False):
            raise InternetSearchError("A search provider request is already in progress.")
        try:
            raw = self._fetch(query)
            retrieved_at = datetime.now(timezone.utc).isoformat()
            if type(raw) is not bytes or not 0 < len(raw) <= MAX_BODY:
                raise InternetSearchError("Invalid provider response size.")
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=strict_json_object, parse_constant=_constant)
            if type(data) is not dict:
                raise InternetSearchError("Invalid provider response.")
            # Reject direct and JSON-escaped occurrences before projection.
            if self._secret:
                encoded = json.dumps(self._secret, ensure_ascii=False)[1:-1]
                if (self._secret in raw.decode("utf-8")
                        or encoded in json.dumps(data, ensure_ascii=False)):
                    raise InternetSearchError("Provider response contained a credential.")
            rows = (data.get("web", {}).get("results") if self.provider == "brave"
                    else data.get("results"))
            if type(rows) is not list:
                raise InternetSearchError("Provider did not return a web result list.")
            results = []
            invalid = 0
            clipped = 0
            for rank, row in enumerate(rows, 1):
                if type(row) is not dict:
                    invalid += 1
                    continue
                url = _source_url(row.get("url"))
                title = row.get("title")
                snippet = row.get("description" if self.provider == "brave" else "content", "")
                if not url or type(title) is not str or not title.strip() or type(snippet) is not str:
                    invalid += 1
                    continue
                title.encode("utf-8")
                snippet.encode("utf-8")
                if len(results) < MAX_RESULTS:
                    truncated = len(title) > 200 or len(snippet) > 500
                    clipped += int(truncated)
                    results.append({"rank": rank, "url": url, "title": title[:200],
                                    "snippet": snippet[:500], "text_truncated": truncated})
            # Provider metadata is reported, not independently validated.
            more = data.get("query", {}).get("more_results_available") if type(data.get("query")) is dict else None
            if self.provider != "brave" or type(more) is not bool:
                more = None
            unavailable = data.get("unresponsive_engines")
            unavailable = len(unavailable) if self.provider == "searxng" and type(unavailable) is list else None
            # A malformed or empty projection is not proof that no relevant pages exist.
            return {"type": "internet_search_observation", "provider": self.provider,
                    "query": query, "retrieved_at": retrieved_at,
                    "response_sha256": hashlib.sha256(raw).hexdigest(),
                    "response_bytes": len(raw), "provider_rows": len(rows),
                    "invalid_rows": invalid, "returned": len(results),
                    "omitted_valid_rows": len(rows) - invalid - len(results),
                    "truncated_text_rows": clipped, "results": results,
                    "provider_reported_more_results": more,
                    "provider_reported_unresponsive_engines": unavailable,
                    "scope": "FIRST_PROVIDER_PAGE_ONLY", "source_pages_read": False,
                    "premise_status": "NOT_VALIDATED", **AUTHORITY}
        except InternetSearchError:
            raise
        except (OSError, ValueError, AttributeError, TypeError, OverflowError, RecursionError):
            raise InternetSearchError("Invalid or unavailable search provider response.") from None
        finally:
            self._busy.release()


def make_brave_search(api_key: str):
    """Configured HTTPS provider; credentials never enter tool arguments."""
    if (type(api_key) is not str or not 1 <= len(api_key) <= 512
            or not api_key.isascii() or any(ord(c) < 33 or ord(c) > 126 for c in api_key)):
        raise InternetSearchError("Set ENVPATH_BRAVE_API_KEY to enable Brave search.")

    def fetch(query):
        params = urlencode({"q": query, "count": MAX_RESULTS, "result_filter": "web",
                            "text_decorations": "false"})
        return _get_json(BRAVE_HOST, 443, True, "/res/v1/web/search?" + params,
                         {"X-Subscription-Token": api_key})

    return InternetSearch("brave", fetch, secret=api_key)


def make_searxng_search(port: int = 8080):
    """Explicit loopback SearXNG instance, never a model-selected remote URL."""
    if type(port) is not int or not 1 <= port <= 65535:
        raise InternetSearchError("SearXNG requires a valid loopback port.")

    def fetch(query):
        params = urlencode({"q": query, "format": "json", "categories": "general"})
        return _get_json("127.0.0.1", port, False, "/search?" + params, {})

    return InternetSearch("searxng", fetch)

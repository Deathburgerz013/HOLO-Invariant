"""Explicit bounded HTTPS text observation; no browsing, retention or authority."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

from holosim.bounded_http_observer import _DeadlineSocket, BoundedHTTPObserverError
from holosim.envpath_internet import AUTHORITY

MAX_BODY = 1024 * 1024
MAX_TEXT = 6000
MAX_URL = 2048
TIMEOUT = 10.0
# Explicit special-use ranges also cover older ipaddress versions.
NONPUBLIC = tuple(ipaddress.IPv4Network(cidr) for cidr in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24",
    "192.88.99.0/24", "192.168.0.0/16", "198.18.0.0/15",
    "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
))


class InternetOpenError(ValueError):
    pass


def source_address(url):
    """Narrow URI subset: ASCII HTTPS DNS hostname, default port, path only."""
    if (type(url) is not str or not 0 < len(url) <= MAX_URL or not url.isascii()
            or any(ord(c) <= 32 or ord(c) >= 127 for c in url)
            or any(c in url for c in '\\?#') or not url.startswith("https://")):
        raise InternetOpenError("Use a public HTTPS URL without a query or fragment.")
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        raise InternetOpenError("Invalid source URL.") from None
    if (not host or parts.netloc.lower() != host or len(host) > 253
            or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}", host)
            or host.endswith((".local", ".localhost", ".internal", ".test", ".invalid",
                              ".onion", ".home.arpa", ".example", ".lan"))):
        raise InternetOpenError("Source must be a public DNS hostname on the default HTTPS port.")
    path = parts.path or "/"
    if not path.startswith("/") or path.startswith("//") or re.search(r"%(?![0-9a-fA-F]{2})", path):
        raise InternetOpenError("Invalid source path.")
    return host, path


def _public_ipv4(host):
    """Resolve once and reject the entire answer if any IPv4 result is nonpublic."""
    rows = socket.getaddrinfo(host + ".", 443, socket.AF_INET, socket.SOCK_STREAM,
                              socket.IPPROTO_TCP)
    if not rows:
        raise InternetOpenError("No IPv4 address available for this source.")
    addresses = []
    for family, socktype, proto, _, sockaddr in rows:
        ip = ipaddress.IPv4Address(sockaddr[0])
        if (family != socket.AF_INET or sockaddr[1] != 443 or not ip.is_global
                or ip.is_multicast or ip.is_reserved or ip.is_loopback
                or ip.is_link_local or ip.is_unspecified
                or any(ip in network for network in NONPUBLIC)):
            raise InternetOpenError("Source resolved to a prohibited address.")
        addresses.append(str(ip))
    return addresses[0]


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise InternetOpenError("Source retrieval deadline exceeded.")
    return remaining


def _fetch(host, path):
    deadline = time.monotonic() + TIMEOUT
    conn = http.client.HTTPConnection(host, 443, timeout=TIMEOUT)
    raw_socket = None
    response = None
    try:
        # DNS may block according to platform policy; no second lookup on connect.
        ip = _public_ipv4(host)
        raw_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
        raw_socket.settimeout(_remaining(deadline))
        raw_socket.connect((ip, 443))
        if raw_socket.getpeername()[0] != ip:
            raise InternetOpenError("Source peer address changed.")
        raw_socket.settimeout(_remaining(deadline))
        tls = ssl.create_default_context().wrap_socket(raw_socket, server_hostname=host)
        raw_socket = tls
        conn.sock = _DeadlineSocket(tls, deadline)
        conn.request("GET", path, headers={
            "Host": host, "Accept": "text/html, text/plain",
            "Accept-Encoding": "identity", "Connection": "close",
            "User-Agent": "EnvPath-source-observer/1"})
        response = conn.getresponse()
        if response.status != 200:
            raise InternetOpenError("Source did not return HTTP 200; redirects are not followed.")
        types = response.headers.get_all("Content-Type", [])
        enc = response.headers.get_all("Content-Encoding", [])
        lengths = response.headers.get_all("Content-Length", [])
        transfers = response.headers.get_all("Transfer-Encoding", [])
        if (response.getheader("Content-Range") is not None
                or len(types) != 1 or len(enc) > 1 or (enc and enc[0].lower() != "identity")
                or len(lengths) > 1 or len(transfers) > 1 or (lengths and transfers)
                or (transfers and transfers[0].lower() != "chunked")):
            raise InternetOpenError("Unsupported or ambiguous source response.")
        media = response.headers.get_content_type()
        charset = response.headers.get_content_charset()
        if media not in ("text/html", "text/plain") or charset not in (None, "utf-8", "us-ascii"):
            raise InternetOpenError("Only UTF-8 or ASCII HTML/plain text is supported.")
        declared = None
        if lengths:
            if not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
                raise InternetOpenError("Invalid source length.")
            declared = int(lengths[0])
            if declared > MAX_BODY:
                raise InternetOpenError("Source response exceeds the byte limit.")
        data = bytearray()
        while len(data) <= MAX_BODY:
            _remaining(deadline)
            chunk = response.read1(min(8192, MAX_BODY + 1 - len(data)))
            _remaining(deadline)
            if not chunk:
                break
            data.extend(chunk)
        if len(data) > MAX_BODY or (declared is not None and len(data) != declared):
            raise InternetOpenError("Source response is incomplete or exceeds the byte limit.")
        return bytes(data), media, charset, ip
    except (OSError, http.client.HTTPException, BoundedHTTPObserverError, ValueError) as exc:
        if isinstance(exc, InternetOpenError):
            raise
        raise InternetOpenError("Source unavailable, invalid or timed out.") from None
    finally:
        if response is not None:
            response.close()
        conn.close()
        if raw_socket is not None:
            raw_socket.close()


class _TextProjection(HTMLParser):
    """Lexical projection only, not visual rendering or an accessibility tree."""
    SKIP = {"head", "script", "style", "template", "noscript", "svg", "iframe",
            "object", "canvas", "select", "textarea"}
    BREAK = {"p", "br", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6",
             "tr", "td", "th", "section", "article", "header", "footer", "pre",
             "blockquote", "main", "ul", "ol", "hr"}
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
            "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.suppressed = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        hidden = any(k == "hidden" or (k == "aria-hidden" and v == "true") for k, v in attrs)
        if self.suppressed or tag in self.SKIP or hidden:
            if tag not in self.VOID:
                self.suppressed.append(tag)
        elif tag in self.BREAK:
            self.parts.append(" ")

    def handle_startendtag(self, tag, attrs):
        # Self-closing syntax for non-void HTML tags is ambiguous; treat as start.
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if self.suppressed:
            if tag == self.suppressed[-1]:
                self.suppressed.pop()
        elif tag in self.BREAK:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.suppressed:
            self.parts.append(data)


def _project(raw, media, charset):
    try:
        s = raw.decode("ascii" if charset == "us-ascii" else "utf-8")
    except UnicodeError:
        raise InternetOpenError("Source is not supported text.") from None
    if media == "text/html":
        parser = _TextProjection()
        parser.feed(s)
        parser.close()
        s = "".join(parser.parts)
    # A deterministic lexical projection; no claim of verbatim body text.
    return " ".join(s.split())


class InternetOpen:
    """One in-progress direct source request; injectable transport for offline tests."""
    def __init__(self, fetch=_fetch):
        self._fetch = fetch
        self._busy = threading.Lock()

    def open(self, url):
        host, path = source_address(url)
        if not self._busy.acquire(blocking=False):
            raise InternetOpenError("A source request is already in progress.")
        try:
            raw, media, charset, ip = self._fetch(host, path)
            retrieved_at = datetime.now(timezone.utc).isoformat()
            if (type(raw) is not bytes or not 0 < len(raw) <= MAX_BODY
                    or media not in ("text/html", "text/plain")
                    or charset not in (None, "utf-8", "us-ascii")):
                raise InternetOpenError("Invalid or unsupported source response.")
            text = _project(raw, media, charset)
            if not text:
                raise InternetOpenError("No text in the supported projection.")
            projected = text[:MAX_TEXT]
            return {"type": "internet_source_observation", "url": url,
                    "retrieved_at": retrieved_at, "peer_ipv4": ip,
                    "response_sha256": hashlib.sha256(raw).hexdigest(),
                    "response_bytes": len(raw), "media_type": media,
                    "projection": "LEXICAL_WHITESPACE_NORMALIZED_V1",
                    "projection_sha256": hashlib.sha256(projected.encode("utf-8")).hexdigest(),
                    "text": projected, "projected_chars": len(text),
                    "text_truncated": len(text) > MAX_TEXT,
                    "source_pages_read": True, "premise_status": "NOT_VALIDATED",
                    **AUTHORITY}
        except InternetOpenError:
            raise
        except (OSError, ValueError, TypeError, RecursionError, OverflowError):
            raise InternetOpenError("Source unavailable or invalid.") from None
        finally:
            self._busy.release()

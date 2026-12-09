"""Fetching a user-supplied URL without letting it reach private networks (SSRF defence).

Rules, applied to the first URL and again to every redirect hop:
- scheme http or https only; no credentials in the URL; port 80 or 443 only;
- the host is resolved here and EVERY returned address must be a public, global
  address (no loopback, private, link-local/cloud-metadata, CGNAT, multicast,
  reserved, or IPv4-mapped variants of those);
- the connection is made to the address that was checked, not re-resolved, so a
  DNS answer cannot change between the check and the connection (DNS rebinding);
- at most 3 redirects, a response size cap, a time limit, and a content-type allow-list;
- robots.txt is consulted first and a disallow is respected.
No cookies, credentials or personal data are sent; the User-Agent is generic.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import urllib.parse
import urllib.robotparser
from dataclasses import dataclass
from typing import Callable

USER_AGENT = "TRIKAL-AI-local-ingest/0.3"
ALLOWED_PORTS = {"http": 80, "https": 443}
ALLOWED_TYPES = {"text/html": ".html", "application/xhtml+xml": ".html", "text/plain": ".txt",
                 "text/markdown": ".md", "application/pdf": ".pdf"}
MAX_REDIRECTS = 3


class FetchError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable


@dataclass(frozen=True)
class Target:
    scheme: str
    host: str
    port: int
    path: str  # path + query, starting with "/"

    @property
    def url(self) -> str:
        return f"{self.scheme}://{self.host}{self.path}"


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]  # lower-case names
    body: bytes
    truncated: bool


@dataclass(frozen=True)
class FetchResult:
    final_url: str
    content_type: str
    suffix: str
    data: bytes
    hops: list[str]


Resolver = Callable[[str, int], list[str]]
Connector = Callable[[Target, str, int, float], Response]


def parse_url(url: str) -> Target:
    try:
        u = urllib.parse.urlsplit(url.strip())
        port = u.port
    except ValueError as exc:
        raise FetchError("invalid_url", "URL could not be parsed") from exc
    scheme = (u.scheme or "").lower()
    if scheme not in ALLOWED_PORTS:
        raise FetchError("scheme_not_allowed", "Only http and https URLs are accepted")
    if u.username or u.password:
        raise FetchError("credentials_in_url", "URLs containing a user name or password are refused")
    if not u.hostname:
        raise FetchError("invalid_url", "URL has no host")
    if port not in (None, ALLOWED_PORTS[scheme]):
        raise FetchError("port_not_allowed", "Only the default ports 80 and 443 are accepted")
    path = (u.path or "/") + ("?" + u.query if u.query else "")
    return Target(scheme, u.hostname.lower().rstrip("."), ALLOWED_PORTS[scheme], path)


def is_public_address(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text.split("%")[0])
    except ValueError:
        return False
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    return bool(ip.is_global and not ip.is_multicast and not ip.is_reserved
                and not ip.is_loopback and not ip.is_link_local and not ip.is_private)


def system_resolver(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError("dns_failure", "Host name could not be resolved", retryable=True) from exc
    return sorted({info[4][0] for info in infos})


def checked_address(target: Target, resolver: Resolver) -> str:
    """Resolve the host and return one address, only if every address is public."""
    addresses = resolver(target.host, target.port)
    if not addresses:
        raise FetchError("dns_failure", "Host name resolved to no addresses", retryable=True)
    if not all(is_public_address(a) for a in addresses):
        raise FetchError("address_not_public",
                         "The host resolves to a private, local or reserved network address")
    return addresses[0]


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connects to a pre-checked IP while verifying the certificate for the real host name."""

    def __init__(self, host: str, ip: str, timeout: float) -> None:
        super().__init__(host, 443, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self) -> None:
        sock = socket.create_connection((self._ip, 443), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, ip: str, timeout: float) -> None:
        super().__init__(host, 80, timeout=timeout)
        self._ip = ip

    def connect(self) -> None:
        self.sock = socket.create_connection((self._ip, 80), self.timeout)


def system_connector(target: Target, ip: str, max_bytes: int, timeout: float) -> Response:
    cls = _PinnedHTTPSConnection if target.scheme == "https" else _PinnedHTTPConnection
    conn = cls(target.host, ip, timeout)
    try:
        conn.request("GET", target.path, headers={"User-Agent": USER_AGENT, "Accept": "*/*",
                                                  "Accept-Encoding": "identity", "Connection": "close"})
        resp = conn.getresponse()
        body = resp.read(max_bytes + 1)
        return Response(resp.status, {k.lower(): v for k, v in resp.getheaders()},
                        body[:max_bytes], len(body) > max_bytes)
    except ssl.SSLError as exc:
        raise FetchError("tls_error", "TLS certificate or handshake failed") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise FetchError("network_error", f"Connection failed ({type(exc).__name__})", retryable=True) from exc
    finally:
        conn.close()


def _get(target: Target, max_bytes: int, timeout: float, resolver: Resolver, connector: Connector,
         hops: list[str]) -> tuple[Target, Response]:
    for _ in range(MAX_REDIRECTS + 1):
        ip = checked_address(target, resolver)
        hops.append(target.url)
        resp = connector(target, ip, max_bytes, timeout)
        if resp.status in (301, 302, 303, 307, 308):
            location = resp.headers.get("location")
            if not location:
                raise FetchError("bad_redirect", "Redirect without a Location header")
            target = parse_url(urllib.parse.urljoin(target.url, location))
            continue
        return target, resp
    raise FetchError("too_many_redirects", f"More than {MAX_REDIRECTS} redirects")


def robots_allows(target: Target, timeout: float, resolver: Resolver, connector: Connector) -> bool:
    robots = Target(target.scheme, target.host, target.port, "/robots.txt")
    try:
        _, resp = _get(robots, 500_000, timeout, resolver, connector, [])
    except FetchError as exc:
        if exc.code == "address_not_public":
            raise
        return True  # unreachable robots.txt: treated as no restriction
    if resp.status != 200:
        return True
    parser = urllib.robotparser.RobotFileParser()
    parser.parse(resp.body.decode("utf-8", "replace").splitlines())
    return parser.can_fetch(USER_AGENT, target.url)


def fetch(url: str, max_bytes: int, timeout: float = 20.0, resolver: Resolver = system_resolver,
          connector: Connector = system_connector) -> FetchResult:
    target = parse_url(url)
    checked_address(target, resolver)  # refuse private targets before anything is sent
    if not robots_allows(target, timeout, resolver, connector):
        raise FetchError("robots_disallowed", "The site's robots.txt does not allow fetching this page")
    hops: list[str] = []
    final, resp = _get(target, max_bytes, timeout, resolver, connector, hops)
    if resp.status in (401, 403):
        raise FetchError("access_denied", "The page requires a login or refuses access; it will not be bypassed")
    if resp.status == 429 or resp.status >= 500:
        raise FetchError("server_error", f"The site answered with status {resp.status}", retryable=True)
    if resp.status != 200:
        raise FetchError("http_error", f"The site answered with status {resp.status}")
    if resp.truncated:
        raise FetchError("too_large", f"The page is larger than {max_bytes} bytes")
    content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_TYPES:
        raise FetchError("unsupported_content_type",
                         f"Content type {content_type or '(none)'} is not supported for URL ingestion")
    if not resp.body:
        raise FetchError("empty", "The page is empty")
    return FetchResult(final.url, content_type, ALLOWED_TYPES[content_type], resp.body, hops)

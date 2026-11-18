"""HTTPS client for configurable outbound URLs with SSRF and response-size controls."""

import ipaddress
import socket
import ssl
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx
from httpcore._backends.sync import SyncStream

MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 3


class UnsafeURLError(ValueError):
    pass


def _public_addresses(host: str, port: int) -> list[tuple[int, tuple]]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeURLError("The destination hostname could not be resolved.") from exc

    addresses = []
    seen = set()
    for family, socktype, proto, _canonname, sockaddr in infos:
        address = sockaddr[0]
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError as exc:
            raise UnsafeURLError("The destination resolved to an invalid IP address.") from exc
        if not parsed.is_global:
            raise UnsafeURLError("Requests to private or reserved IP addresses are not allowed.")
        key = (family, sockaddr)
        if key not in seen:
            seen.add(key)
            addresses.append((family, sockaddr))
    if not addresses:
        raise UnsafeURLError("The destination hostname has no public IP addresses.")
    return addresses


def validate_https_url(url: str) -> httpx.URL:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise UnsafeURLError("Outbound requests require an HTTPS URL without embedded credentials.")
    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise UnsafeURLError("Requests to localhost are not allowed.")
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None
    if literal_ip is not None and not literal_ip.is_global:
        raise UnsafeURLError("Requests to private or reserved IP addresses are not allowed.")
    try:
        port = parsed.port or 443
    except ValueError as exc:
        raise UnsafeURLError("The destination URL has an invalid port.") from exc
    if port != 443:
        raise UnsafeURLError("Outbound requests are restricted to HTTPS port 443.")
    _public_addresses(parsed.hostname, port)
    return httpx.URL(url)


class _PinnedBackend(httpcore.SyncBackend):
    """Resolve and vet the target immediately before connecting to a pinned IP."""

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        addresses = _public_addresses(host, port)
        errors = []
        for family, sockaddr in addresses:
            sock = socket.socket(family, socket.SOCK_STREAM)
            try:
                if timeout is not None:
                    sock.settimeout(timeout)
                if local_address:
                    sock.bind((local_address, 0))
                for option in socket_options or ():
                    sock.setsockopt(*option)
                sock.connect(sockaddr)
                return SyncStream(sock)
            except OSError as exc:
                errors.append(exc)
                sock.close()
        raise httpcore.ConnectError("Could not connect to any validated public address") from errors[-1]


def _client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    if transport is None:
        transport = httpx.HTTPTransport(trust_env=False)
        transport._pool = httpcore.ConnectionPool(
            ssl_context=ssl.create_default_context(),
            network_backend=_PinnedBackend(),
            max_connections=10,
            max_keepalive_connections=5,
            keepalive_expiry=5,
        )
    return httpx.Client(transport=transport, follow_redirects=False, trust_env=False)


def safe_request(
    method: str,
    url: str,
    *,
    params: dict | None = None,
    json: dict | None = None,
    headers: dict | None = None,
    timeout: float = 15,
    max_bytes: int = MAX_RESPONSE_BYTES,
    follow_get_redirects: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> httpx.Response:
    """Make a bounded request; GET redirects are validated before the next connection."""
    method = method.upper()
    current_url = str(validate_https_url(url))
    client = _client(transport)
    try:
        for redirect_count in range(MAX_REDIRECTS + 1):
            with client.stream(
                method,
                current_url,
                params=params if redirect_count == 0 else None,
                json=json if redirect_count == 0 else None,
                headers=headers,
                timeout=httpx.Timeout(timeout),
            ) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not follow_get_redirects or method != "GET" or not location:
                        response.raise_for_status()
                        raise httpx.HTTPStatusError(
                            "Redirects are not allowed for this request.",
                            request=response.request,
                            response=response,
                        )
                    if redirect_count == MAX_REDIRECTS:
                        raise UnsafeURLError("The destination exceeded the redirect limit.")
                    current_url = str(validate_https_url(urljoin(current_url, location)))
                    continue

                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > max_bytes:
                        raise UnsafeURLError("The destination response exceeded the size limit.")
                    body.extend(chunk)
                return httpx.Response(
                    status_code=response.status_code,
                    headers=response.headers,
                    content=bytes(body),
                    request=response.request,
                )
        raise UnsafeURLError("The destination exceeded the redirect limit.")
    finally:
        client.close()

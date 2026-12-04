"""Outbound HTTP(S) client with SSRF, DNS-pinning, redirect, and response-size controls."""

import ipaddress
import socket
import ssl
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx
from httpcore._backends.sync import SyncStream

from app.core.config import settings

MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 3

# Cloud metadata endpoints and link-local ranges are ALWAYS blocked, even with OUTBOUND_ALLOWED_HOSTS.
_ALWAYS_BLOCKED_NETWORKS = (
    ipaddress.ip_network("169.254.0.0/16"),  # IPv4 link-local / AWS, GCP, Azure metadata
    ipaddress.ip_network("fe80::/10"),       # IPv6 link-local
    ipaddress.ip_network("fd00:ec2::254/128"),  # AWS IPv6 metadata
    ipaddress.ip_network("100.100.100.200/32"),  # Alibaba Cloud metadata
)
_ALWAYS_BLOCKED_HOSTS = {
    "metadata.google.internal",
    "metadata.goog",
    "metadata",
    "instance-data",
}


class UnsafeURLError(ValueError):
    pass


@dataclass(frozen=True)
class _AllowRule:
    host: str | None = None
    network: ipaddress.IPv4Network | ipaddress.IPv6Network | None = None
    port: int | None = None


def _parse_allow_rules() -> list[_AllowRule]:
    raw = (settings.outbound_allowed_hosts or "").strip()
    if not raw:
        return []
    rules: list[_AllowRule] = []
    for entry in raw.split(","):
        item = entry.strip().lower()
        if not item:
            continue
        port: int | None = None
        host_part = item
        if item.startswith("["):
            # Bracketed IPv6 e.g. [::1]:5678 or [::1]
            if "]:" in item:
                host_part, port_str = item[1:].rsplit("]:", 1)
                if port_str.isdigit():
                    port = int(port_str)
            elif item.endswith("]"):
                host_part = item[1:-1]
        elif item.count(":") == 1:
            maybe_host, maybe_port = item.rsplit(":", 1)
            if maybe_port.isdigit():
                host_part = maybe_host
                port = int(maybe_port)

        try:
            network = ipaddress.ip_network(host_part, strict=False)
            rules.append(_AllowRule(network=network, port=port))
        except ValueError:
            rules.append(_AllowRule(host=host_part.rstrip("."), port=port))
    return rules


def _is_metadata_ip(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return any(addr in net for net in _ALWAYS_BLOCKED_NETWORKS)


def _host_matches_rules(hostname: str, port: int, rules: list[_AllowRule]) -> bool:
    for rule in rules:
        if rule.port is not None and rule.port != port:
            continue
        if rule.host is not None and hostname == rule.host:
            return True
        if rule.network is not None:
            try:
                ip = ipaddress.ip_address(hostname)
                if ip in rule.network:
                    return True
            except ValueError:
                pass
    return False


def _ip_matches_rules(addr: ipaddress.IPv4Address | ipaddress.IPv6Address, port: int, rules: list[_AllowRule]) -> bool:
    for rule in rules:
        if rule.port is not None and rule.port != port:
            continue
        if rule.network is not None and addr in rule.network:
            return True
    return False


def _resolve_addresses(
    host: str,
    port: int,
    *,
    allow_private: bool = False,
    rules: list[_AllowRule] | None = None,
) -> list[tuple[int, tuple]]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeURLError("The destination hostname could not be resolved.") from exc

    active_rules = rules if rules is not None else _parse_allow_rules()
    addresses = []
    seen = set()
    for family, _socktype, _proto, _canonname, sockaddr in infos:
        address = sockaddr[0]
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError as exc:
            raise UnsafeURLError("The destination resolved to an invalid IP address.") from exc

        if _is_metadata_ip(parsed):
            raise UnsafeURLError("Requests to cloud metadata or link-local IP addresses are not allowed.")

        if not parsed.is_global:
            if not allow_private and not _ip_matches_rules(parsed, port, active_rules):
                raise UnsafeURLError("Requests to private or reserved IP addresses are not allowed.")

        key = (family, sockaddr)
        if key not in seen:
            seen.add(key)
            addresses.append((family, sockaddr))
    if not addresses:
        raise UnsafeURLError("The destination hostname has no valid IP addresses.")
    return addresses


def _public_addresses(host: str, port: int) -> list[tuple[int, tuple]]:
    return _resolve_addresses(host, port, allow_private=False, rules=[])


def validate_outbound_url(url: str) -> httpx.URL:
    """Validate an outbound URL against SSRF rules and OUTBOUND_ALLOWED_HOSTS policy."""
    parsed = urlsplit(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password:
        raise UnsafeURLError("Outbound requests require an HTTP/HTTPS URL without embedded credentials.")

    hostname = parsed.hostname.rstrip(".").lower()
    if hostname in _ALWAYS_BLOCKED_HOSTS:
        raise UnsafeURLError("Requests to cloud metadata hosts are not allowed.")

    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise UnsafeURLError("The destination URL has an invalid port.") from exc
    if not (1 <= port <= 65535):
        raise UnsafeURLError("The destination URL has an invalid port.")

    rules = _parse_allow_rules()
    explicitly_allowed = _host_matches_rules(hostname, port, rules)

    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None and _is_metadata_ip(literal_ip):
        raise UnsafeURLError("Requests to cloud metadata or link-local IP addresses are not allowed.")

    if not explicitly_allowed:
        # Check if literal IP matches a CIDR rule (with matching port)
        if literal_ip is not None and _ip_matches_rules(literal_ip, port, rules):
            explicitly_allowed = True

    has_cidr_rules = any(r.network is not None for r in rules)
    resolved_by_cidr = False
    if not explicitly_allowed and has_cidr_rules:
        addresses = _resolve_addresses(parsed.hostname, port, allow_private=False, rules=rules)
        resolved_by_cidr = all(
            _ip_matches_rules(ipaddress.ip_address(sockaddr[0]), port, rules)
            for _, sockaddr in addresses
        )

    if not explicitly_allowed and not resolved_by_cidr:
        # Check scheme policy
        if parsed.scheme == "http" and not settings.outbound_allow_http:
            raise UnsafeURLError("Outbound requests require an HTTPS URL unless HTTP is explicitly allowed.")

        # Check localhost before DNS resolution
        if hostname == "localhost" or hostname.endswith(".localhost"):
            raise UnsafeURLError("Requests to localhost are not allowed.")

        if literal_ip is not None and not literal_ip.is_global:
            raise UnsafeURLError("Requests to private or reserved IP addresses are not allowed.")

        expected_port = 443 if parsed.scheme == "https" else 80
        if port != expected_port:
            raise UnsafeURLError(
                f"Outbound requests are restricted to standard port {expected_port} unless allow-listed."
            )

        _public_addresses(parsed.hostname, port)
    elif explicitly_allowed:
        _resolve_addresses(parsed.hostname, port, allow_private=True, rules=rules)

    return httpx.URL(url)


# Keep existing function name for backward compatibility
validate_https_url = validate_outbound_url


class _PinnedBackend(httpcore.SyncBackend):
    """Resolve and vet the target immediately before connecting to a pinned IP."""

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        hostname = str(host).rstrip(".").lower()
        rules = _parse_allow_rules()
        allow_private = _host_matches_rules(hostname, port, rules)
        if allow_private or any(r.network is not None for r in rules):
            addresses = _resolve_addresses(host, port, allow_private=allow_private, rules=rules)
        else:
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
        raise httpcore.ConnectError("Could not connect to destination address") from errors[-1]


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
    content: bytes | None = None,
    headers: dict | None = None,
    timeout: float = 15,
    max_bytes: int = MAX_RESPONSE_BYTES,
    follow_get_redirects: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> httpx.Response:
    """Make a bounded request; GET redirects are validated before the next connection."""
    method = method.upper()
    current_url = str(validate_outbound_url(url))
    client = _client(transport)
    try:
        for redirect_count in range(MAX_REDIRECTS + 1):
            with client.stream(
                method,
                current_url,
                params=params if redirect_count == 0 else None,
                json=json if (redirect_count == 0 and content is None) else None,
                content=content if redirect_count == 0 else None,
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
                    current_url = str(validate_outbound_url(urljoin(current_url, location)))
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

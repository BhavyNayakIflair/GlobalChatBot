import httpx
import pytest

from app.core import safe_http


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://user:pass@example.com",
        "https://localhost",
        "https://127.0.0.1",
        "https://[::1]",
        "https://example.com:8443",
    ],
)
def test_validate_https_url_rejects_unsafe_destinations(url, monkeypatch):
    monkeypatch.setattr(safe_http, "_public_addresses", lambda *_args: [(2, ("93.184.216.34", 443))])
    with pytest.raises(safe_http.UnsafeURLError):
        safe_http.validate_https_url(url)


def test_validate_https_url_rejects_private_dns_result(monkeypatch):
    monkeypatch.setattr(safe_http.socket, "getaddrinfo", lambda *_args, **_kwargs: [
        (2, 1, 6, "", ("127.0.0.1", 443))
    ])
    with pytest.raises(safe_http.UnsafeURLError):
        safe_http.validate_https_url("https://public.example")


def test_pinned_backend_connects_to_the_validated_ip(monkeypatch):
    connected = []

    class FakeSocket:
        def settimeout(self, _timeout):
            pass

        def setsockopt(self, *_option):
            pass

        def connect(self, address):
            connected.append(address)

        def close(self):
            pass

    monkeypatch.setattr(
        safe_http.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(2, 1, 6, "", ("93.184.216.34", 443))],
    )
    monkeypatch.setattr(safe_http.socket, "socket", lambda *_args: FakeSocket())

    safe_http._PinnedBackend().connect_tcp("public.example", 443, timeout=1)

    assert connected == [("93.184.216.34", 443)]


def test_redirect_is_validated_before_following_request(monkeypatch):
    monkeypatch.setattr(safe_http, "_public_addresses", lambda *_args: [(2, ("93.184.216.34", 443))])
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/admin"})

    with pytest.raises(safe_http.UnsafeURLError):
        safe_http.safe_request(
            "GET",
            "https://public.example/start",
            follow_get_redirects=True,
            transport=httpx.MockTransport(handler),
        )
    assert len(requests) == 1


def test_response_body_is_size_limited(monkeypatch):
    monkeypatch.setattr(safe_http, "_public_addresses", lambda *_args: [(2, ("93.184.216.34", 443))])

    with pytest.raises(safe_http.UnsafeURLError, match="size limit"):
        safe_http.safe_request(
            "GET",
            "https://public.example/",
            max_bytes=4,
            transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"12345")),
        )


def test_get_redirects_use_resolved_target(monkeypatch):
    calls = []

    def public_addresses(host, _port):
        assert host in {"public.example", "cdn.example"}
        return [(2, ("93.184.216.34", 443))]

    monkeypatch.setattr(safe_http, "_public_addresses", public_addresses)

    def handler(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(302, headers={"Location": "https://cdn.example/page"})
        return httpx.Response(200, headers={"content-type": "text/plain"}, content=b"ok")

    response = safe_http.safe_request(
        "GET",
        "https://public.example/start",
        follow_get_redirects=True,
        transport=httpx.MockTransport(handler),
    )
    assert response.text == "ok"
    assert calls == ["https://public.example/start", "https://cdn.example/page"]

"""Bounded direct TLS address fallback before a single WebSocket handshake.

No global resolver/socket changes, IP pinning, authentication retries or audio replay.
Configured proxies retain websocket-client's original path instead of bypassing them.
"""
import math
import os
import queue
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

ADDRESS_BUDGET_S = 2.0
PROXY_KEYS = ("https_proxy", "http_proxy", "all_proxy", "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY")


def _resolve(host, port, remaining, resolver):
    # getaddrinfo has no portable timeout. Bound this caller, leaving only a
    # daemon DNS lookup (no credentials) if the OS resolver stalls.
    result = queue.Queue(maxsize=1)

    def lookup():
        try:
            result.put((True, resolver(host, port, 0, socket.SOCK_STREAM, socket.IPPROTO_TCP)))
        except Exception as exc:
            result.put((False, exc))

    threading.Thread(target=lookup, daemon=True, name="evibot-dns").start()
    try:
        ok, value = result.get(timeout=remaining())
    except queue.Empty:
        raise TimeoutError("connection_budget_exhausted_during_dns") from None
    if not ok:
        raise value
    return value


def create_connection(url, *, header, timeout, redirect_limit=0, _connector=None,
                      _resolver=socket.getaddrinfo, _socket=socket.socket,
                      _context=ssl.create_default_context, _clock=time.monotonic,
                      _environ=None):
    """Return one WebSocket using a verified TLS socket, never retry handshake.

    websocket-client 1.9.2 does NOT wrap an injected socket in TLS. Therefore
    strict default-context TLS with the original hostname is completed here.
    """
    if not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("connection_timeout_invalid")
    if _connector is None:
        import websocket
        _connector = websocket.create_connection
    env = os.environ if _environ is None else _environ
    if any(env.get(name) for name in PROXY_KEYS):
        return _connector(url, header=header, timeout=timeout, redirect_limit=redirect_limit)
    parsed = urlsplit(url)
    if parsed.scheme != "wss" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("direct_connector_requires_wss_hostname")
    host, port = parsed.hostname, parsed.port or 443
    deadline = _clock() + timeout

    def remaining():
        value = deadline - _clock()
        if value <= 0:
            raise TimeoutError("connection_budget_exhausted")
        return value

    infos = _resolve(host, port, remaining, _resolver)
    seen = set()
    tls_socket = None
    last_error = None
    for family, kind, protocol, _canonical, address in infos:
        if family not in (socket.AF_INET, socket.AF_INET6) or kind != socket.SOCK_STREAM:
            continue
        identity = (family, address)
        if identity in seen:
            continue
        seen.add(identity)
        raw = None
        secured = None
        attempt_deadline = _clock() + min(ADDRESS_BUDGET_S, remaining())

        def attempt_remaining():
            value = min(remaining(), attempt_deadline - _clock())
            if value <= 0:
                raise TimeoutError("address_attempt_exhausted")
            return value

        try:
            raw = _socket(family, kind, protocol)
            raw.settimeout(attempt_remaining())
            raw.connect(address)
            raw.settimeout(attempt_remaining())
            context = _context()
            if context.verify_mode != ssl.CERT_REQUIRED or context.check_hostname is not True:
                raise ValueError("strict_tls_validation_required")
            raw.settimeout(attempt_remaining())
            secured = context.wrap_socket(raw, server_hostname=host)
            raw = None  # SSL socket owns the underlying descriptor now.
            secured.settimeout(remaining())
            tls_socket = secured
            secured = None  # Final handshake scope takes ownership only on success.
            break
        except ssl.SSLCertVerificationError:
            # Do not hide an identity failure behind another endpoint attempt.
            raise
        except (OSError, TimeoutError) as exc:
            last_error = exc
        finally:
            if secured is not None:
                secured.close()
            if raw is not None:
                raw.close()
    if tls_socket is None:
        remaining()
        if last_error is not None:
            raise last_error
        raise OSError("no_usable_connection_address")
    # Any HTTP/WS/authentication error here is terminal: do not try another IP.
    try:
        return _connector(url, header=header, timeout=remaining(),
                          redirect_limit=redirect_limit, socket=tls_socket)
    except BaseException:
        tls_socket.close()
        raise

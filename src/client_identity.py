"""Who is on the other end of the connection, for rate limiting.

Forwarding headers (X-Forwarded-For and friends) are set by whoever sends the request,
so they are trusted only as far as the deployment says:

- TRUSTED_PROXY_HOPS=0 (the default): no proxy. The client is the TCP peer address,
  which Streamlit takes from Tornado's remote_ip with xheaders off, so no header can
  change it.
- TRUSTED_PROXY_HOPS=N: N proxies you control sit in front of the app, each appending
  the address it saw to X-Forwarded-For. The client is the Nth entry from the right:
  the address the outermost trusted proxy saw. Anything left of it was written by the
  client and is ignored. docker-compose.yml runs one proxy (HAProxy), so N=1.
- TRUSTED_PROXY_CIDRS (optional, comma-separated): the proxies' own address ranges.
  When set, X-Forwarded-For is read only if the TCP peer is inside one of them, so a
  client that reaches the app directly, around the proxy, cannot pick its address.

This replaces a header check that trusted the leftmost X-Forwarded-For entry, which
any client could set (docs/KNOWN_ISSUES.md §1).
"""

from __future__ import annotations

import ipaddress
import logging
import os
from typing import Iterable, Optional

_logger = logging.getLogger(__name__)

LOCAL_CLIENT = "local"


def _trusted_hops() -> int:
    raw = (os.environ.get("TRUSTED_PROXY_HOPS") or "0").strip()
    try:
        return max(0, int(raw))
    except ValueError:
        _logger.warning("TRUSTED_PROXY_HOPS=%r is not a number; trusting no proxy.", raw)
        return 0


def _trusted_networks() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    networks = []
    for part in (os.environ.get("TRUSTED_PROXY_CIDRS") or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            networks.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            _logger.warning("Ignoring invalid TRUSTED_PROXY_CIDRS entry %r.", part)
    return networks


def _valid_ip(value: str) -> Optional[str]:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def resolve_client_ip(
    peer: Optional[str],
    forwarded_for: str,
    *,
    hops: int,
    trusted_networks: Iterable[ipaddress.IPv4Network | ipaddress.IPv6Network] = (),
) -> str:
    """Return the client's address from the TCP *peer* and the X-Forwarded-For value.

    Pure, so the rules above can be tested without a running server.
    """
    peer_ip = _valid_ip(peer or "")
    fallback = peer_ip or LOCAL_CLIENT
    if hops <= 0:
        return fallback
    networks = list(trusted_networks)
    if networks:
        if peer_ip is None:
            return fallback
        peer_addr = ipaddress.ip_address(peer_ip)
        if not any(peer_addr in network for network in networks):
            return fallback
    entries = [entry.strip() for entry in (forwarded_for or "").split(",") if entry.strip()]
    if len(entries) < hops:
        # Fewer entries than proxies: the request did not come through all of them.
        return fallback
    return _valid_ip(entries[-hops]) or fallback


def client_ip() -> str:
    """Return the current request's client address, or "local" when there is none."""
    try:
        import streamlit as st

        peer = st.context.ip_address
        # get_all: a client can send the header more than once, and every copy counts.
        forwarded = ",".join(st.context.headers.get_all("X-Forwarded-For"))
    except Exception:
        # Outside a browser request (a script or test) this is expected; in a request it
        # would put every client in one rate-limit bucket, so say so.
        _logger.warning("Could not read the client address; using %s", LOCAL_CLIENT, exc_info=True)
        return LOCAL_CLIENT
    return resolve_client_ip(
        peer, forwarded, hops=_trusted_hops(), trusted_networks=_trusted_networks()
    )

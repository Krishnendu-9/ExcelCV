"""The shared rate limiter and the client address it keys on."""

import ipaddress
import threading
import unittest
from unittest.mock import patch

from src import database, rate_limit
from src.client_identity import LOCAL_CLIENT, resolve_client_ip
from tests.temp_db import TempDatabaseTestCase


class FixedWindowTests(TempDatabaseTestCase):
    LIMIT = rate_limit.Limit(max_hits=3, window_seconds=60)

    def test_allows_up_to_the_limit_then_refuses(self) -> None:
        decisions = [rate_limit.hit("k", self.LIMIT, now=1000.0) for _ in range(4)]
        self.assertEqual([d.allowed for d in decisions], [True, True, True, False])
        self.assertEqual(decisions[-1].count, 4)
        self.assertEqual(decisions[-1].retry_after, 20)  # window 960-1020

    def test_a_new_window_starts_fresh(self) -> None:
        for _ in range(4):
            rate_limit.hit("k", self.LIMIT, now=1000.0)
        self.assertTrue(rate_limit.hit("k", self.LIMIT, now=1021.0).allowed)

    def test_keys_are_independent(self) -> None:
        for _ in range(4):
            rate_limit.hit("a", self.LIMIT, now=1000.0)
        self.assertTrue(rate_limit.hit("b", self.LIMIT, now=1000.0).allowed)

    def test_peek_does_not_count(self) -> None:
        for _ in range(3):
            self.assertTrue(rate_limit.peek("k", self.LIMIT, now=1000.0).allowed)
        rate_limit.hit("k", self.LIMIT, now=1000.0)
        self.assertEqual(rate_limit.peek("k", self.LIMIT, now=1000.0).count, 1)

    def test_reset_forgets_the_key(self) -> None:
        for _ in range(4):
            rate_limit.hit("k", self.LIMIT, now=1000.0)
        rate_limit.reset("k")
        self.assertTrue(rate_limit.peek("k", self.LIMIT, now=1000.0).allowed)

    def test_concurrent_hits_are_all_counted(self) -> None:
        """The upsert is atomic: no two hits can read the same count."""
        limit = rate_limit.Limit(max_hits=1000, window_seconds=3600)

        def worker() -> None:
            for _ in range(10):
                rate_limit.hit("race", limit, now=5000.0)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(rate_limit.peek("race", limit, now=5000.0).count, 80)

    def test_expired_rows_are_purged(self) -> None:
        rate_limit.hit("old", self.LIMIT, now=1000.0)
        with patch.object(rate_limit.random, "random", return_value=0.0):
            rate_limit.hit("new", self.LIMIT, now=99999.0)
        with database.engine.connect() as conn:
            keys = {row[0] for row in conn.exec_driver_sql("SELECT key FROM rate_limit_counters")}
        self.assertEqual(keys, {"new"})


class ClaimOnceTests(TempDatabaseTestCase):
    def test_first_claim_wins(self) -> None:
        self.assertTrue(rate_limit.claim_once("nonce", 600, now=1000.0))
        self.assertFalse(rate_limit.claim_once("nonce", 600, now=1001.0))

    def test_an_expired_claim_can_be_taken_over_once(self) -> None:
        rate_limit.claim_once("nonce", 600, now=1000.0)
        self.assertTrue(rate_limit.claim_once("nonce", 600, now=2000.0))
        self.assertFalse(rate_limit.claim_once("nonce", 600, now=2001.0))


class ClientIdentityTests(unittest.TestCase):
    """docs/KNOWN_ISSUES.md §1: a client must not be able to pick its own address."""

    def test_without_a_proxy_headers_are_ignored(self) -> None:
        self.assertEqual(resolve_client_ip("203.0.113.9", "1.2.3.4", hops=0), "203.0.113.9")

    def test_localhost_has_no_peer_address(self) -> None:
        self.assertEqual(resolve_client_ip(None, "", hops=0), LOCAL_CLIENT)

    def test_behind_one_proxy_the_rightmost_entry_is_used(self) -> None:
        # The client sent "1.2.3.4" itself; HAProxy appended the address it really saw.
        self.assertEqual(
            resolve_client_ip("172.18.0.5", "1.2.3.4, 203.0.113.9", hops=1), "203.0.113.9"
        )

    def test_behind_two_proxies(self) -> None:
        self.assertEqual(
            resolve_client_ip("10.0.0.2", "1.2.3.4, 203.0.113.9, 10.0.0.1", hops=2),
            "203.0.113.9",
        )

    def test_too_few_entries_falls_back_to_the_peer(self) -> None:
        self.assertEqual(resolve_client_ip("172.18.0.5", "", hops=1), "172.18.0.5")

    def test_garbage_entries_fall_back_to_the_peer(self) -> None:
        self.assertEqual(resolve_client_ip("172.18.0.5", "not-an-ip", hops=1), "172.18.0.5")

    def test_untrusted_peer_cannot_use_the_header(self) -> None:
        proxies = [ipaddress.ip_network("172.18.0.0/16")]
        self.assertEqual(
            resolve_client_ip("203.0.113.50", "1.2.3.4", hops=1, trusted_networks=proxies),
            "203.0.113.50",
        )
        self.assertEqual(
            resolve_client_ip("172.18.0.5", "198.51.100.7", hops=1, trusted_networks=proxies),
            "198.51.100.7",
        )


if __name__ == "__main__":
    unittest.main()

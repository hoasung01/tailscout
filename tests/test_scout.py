"""Unit tests for TailScout scoring. No network access.

Run: python -m unittest discover tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tailscout.scout import pool_summary, score_pool, select_pools


def _summary(**overrides):
    base = {
        "pool_id": "solana_TEST",
        "pool_address": "TESTPOOL",
        "name": "TEST / SOL",
        "dex": "raydium",
        "base_mint": "TestMint111111111111111111111111111111111",
        "quote_mint": "So11111111111111111111111111111111111111112",
        "base_price_usd": 0.001,
        "quote_price_usd": 62.0,
        "fdv_usd": 100000.0,
        "reserve_usd": 20000.0,
        "volume_h24_usd": 5000.0,
        "buys_h24": 40,
        "sells_h24": 10,
        "traders_h24": 25,
        "change_h24_pct": 12.0,
        "age_hours": 2.0,
        "created_at": "2026-12-06T10:00:00Z",
    }
    base.update(overrides)
    return base


def _authorities(mint_live=False, freeze_live=False):
    return {
        "program": "spl-token",
        "mint_authority_live": mint_live,
        "freeze_authority_live": freeze_live,
        "supply": 1000000,
        "decimals": 6,
    }


def _holders(top1=5.0, top10=30.0):
    return [
        {"rank": 1, "percentage": str(top1), "value": "1000"},
        {"rank": 2, "percentage": str(top10 - top1), "value": "500"},
    ]


class TestScoring(unittest.TestCase):
    def test_healthy_pool_is_watch(self):
        result = score_pool(
            _summary(), None, _holders(), _authorities()
        )
        self.assertEqual(result["verdict"], "WATCH")
        self.assertGreaterEqual(result["score"], 60)

    def test_live_mint_authority_forces_avoid(self):
        result = score_pool(
            _summary(), None, _holders(), _authorities(mint_live=True)
        )
        self.assertEqual(result["verdict"], "AVOID")
        self.assertIn("Mint authority is LIVE", " ".join(result["flags"]))

    def test_live_freeze_authority_caps_at_monitor(self):
        result = score_pool(
            _summary(), None, _holders(), _authorities(freeze_live=True)
        )
        self.assertNotEqual(result["verdict"], "WATCH")
        self.assertIn(result["verdict"], ("MONITOR", "AVOID"))

    def test_thin_liquidity_forces_avoid(self):
        result = score_pool(
            _summary(reserve_usd=500.0),
            None,
            _holders(),
            _authorities(),
        )
        self.assertEqual(result["verdict"], "AVOID")

    def test_dead_pool_forces_avoid(self):
        result = score_pool(
            _summary(volume_h24_usd=0.0, traders_h24=0, buys_h24=0, sells_h24=0),
            None,
            _holders(),
            _authorities(),
        )
        self.assertEqual(result["verdict"], "AVOID")

    def test_no_holder_data_caps_at_monitor(self):
        result = score_pool(_summary(), None, None, _authorities())
        self.assertNotEqual(result["verdict"], "WATCH")

    def test_concentrated_holders_lose_points(self):
        wide = score_pool(_summary(), None, _holders(5.0, 30.0), _authorities())
        narrow = score_pool(
            _summary(), None, _holders(45.0, 80.0), _authorities()
        )
        self.assertGreater(wide["score"], narrow["score"])

    def test_score_stays_in_range(self):
        result = score_pool(
            _summary(reserve_usd=10**9, volume_h24_usd=10**9, traders_h24=10**6),
            None,
            _holders(),
            _authorities(),
        )
        self.assertLessEqual(result["score"], 100)
        self.assertGreaterEqual(result["score"], 0)


class TestSelection(unittest.TestCase):
    def _pool(self, token, reserve, quote="So11111111111111111111111111111111111111112"):
        return {
            "id": "solana_POOL" + token[:4],
            "type": "pool",
            "attributes": {
                "address": "POOL" + token[:4],
                "name": "T / SOL",
                "pool_created_at": "2026-12-06T16:00:00Z",
                "base_token_price_usd": "0.001",
                "quote_token_price_usd": "62",
                "fdv_usd": "100000",
                "reserve_in_usd": str(reserve),
                "volume_usd": {"h24": "100"},
                "transactions": {
                    "h24": {"buys": 1, "sells": 0, "unique_traders": 1}
                },
                "price_change_percentage": {"h24": "0"},
            },
            "relationships": {
                "base_token": {"data": {"id": "solana_" + token, "type": "token"}},
                "quote_token": {"data": {"id": "solana_" + quote, "type": "token"}},
                "dex": {"data": {"id": "raydium", "type": "dex"}},
            },
        }

    def test_dedupes_by_token_keeping_highest_reserve(self):
        response = {
            "data": [
                self._pool("TokenA", 1000),
                self._pool("TokenA", 9000),
                self._pool("TokenB", 5000),
            ]
        }
        selected = select_pools(response, max_enrich=10)
        self.assertEqual(len(selected), 2)
        token_a = [s for s in selected if s["base_mint"] == "TokenA"][0]
        self.assertEqual(token_a["reserve_usd"], 9000.0)

    def test_skips_non_sol_quotes(self):
        response = {
            "data": [
                self._pool("TokenA", 9000, quote="WeirdQuoteMint1111111111111"),
                self._pool("TokenB", 5000),
            ]
        }
        selected = select_pools(response, max_enrich=10)
        self.assertEqual([s["base_mint"] for s in selected], ["TokenB"])

    def test_pool_summary_parses(self):
        summary = pool_summary(self._pool("TokenA", 9000))
        self.assertEqual(summary["base_mint"], "TokenA")
        self.assertEqual(summary["reserve_usd"], 9000.0)
        self.assertEqual(summary["dex"], "raydium")


if __name__ == "__main__":
    unittest.main()

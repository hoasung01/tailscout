"""TailScout command line.

Commands:
  python -m tailscout ping
      Verify CoinGecko API access.
  python -m tailscout run [--max-enrich N] [--out DIR]
      Fetch new Solana pools, screen and score them, write the daily brief
      as Markdown and HTML into the output directory.
  python -m tailscout wallet <solana-address>
      Show a wallet's SPL holdings priced live by CoinGecko, with 24h
      change per holding and a total value.

The CoinGecko key comes from COINGECKO_API_KEY in the environment or in a
.env file at the project root. On this machine the helper transport can be
used instead: TAILSCOUT_TRANSPORT=helper.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tailscout import brief as brief_mod
from tailscout.coingecko import CoinGeckoClient, CoinGeckoError
from tailscout.scout import pool_summary, score_pool, select_pools
from tailscout.solana import SolanaClient, SolanaError


def _to_float(value):
    """Parse a number from the API, tolerating empty strings and junk."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_dotenv(path):
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


def _holders_list(response):
    """Normalise the top_holders response to a list or None."""
    if not response:
        return None
    data = response.get("data")
    if isinstance(data, list):
        return data or None
    if isinstance(data, dict):
        holders = data.get("attributes", {}).get("holders")
        return holders or None
    return None


def _top_shares(holders):
    if not holders:
        return None, None
    try:
        top1 = float(holders[0].get("percentage"))
    except (TypeError, ValueError, KeyError, IndexError):
        top1 = None
    top10 = 0.0
    for holder in holders[:10]:
        try:
            top10 += float(holder.get("percentage") or 0)
        except (TypeError, ValueError):
            continue
    return top1, top10


def run_brief(max_enrich, out_dir):
    client = CoinGeckoClient()
    solana = SolanaClient()
    os.makedirs(out_dir, exist_ok=True)

    sol_price = None
    sol_change = None
    try:
        price = client.token_price(
            "solana", "So11111111111111111111111111111111111111112"
        )
        attrs = (
            price.get("data", {}).get("attributes", {})
            if isinstance(price.get("data"), dict)
            else {}
        )
        token_prices = attrs.get("token_prices", {}) or {}
        price_raw = token_prices.get(
            "So11111111111111111111111111111111111111112"
        )
        sol_price = _to_float(price_raw)
        changes = attrs.get("h24_price_change_percentage", {}) or {}
        change_raw = changes.get(
            "So11111111111111111111111111111111111111112"
        )
        sol_change = _to_float(change_raw)
    except (CoinGeckoError, KeyError, TypeError, ValueError) as exc:
        print("SOL reference price unavailable: %s" % exc, file=sys.stderr)

    pools_response = client.new_pools("solana")
    scanned = len(pools_response.get("data", []) or [])
    selected = select_pools(pools_response, max_enrich=max_enrich)

    results = []
    for summary in selected:
        mint = summary["base_mint"]
        token_attrs = None
        token_name = None
        token_symbol = None
        holders = None
        authorities = None
        try:
            info = client.token_info("solana", mint)
            token_attrs = info.get("data", {}).get("attributes", {})
            token_name = token_attrs.get("name")
            token_symbol = token_attrs.get("symbol")
        except CoinGeckoError as exc:
            print("token info failed for %s: %s" % (mint, exc), file=sys.stderr)
        try:
            holders = _holders_list(client.top_holders("solana", mint))
        except CoinGeckoError as exc:
            print("top holders failed for %s: %s" % (mint, exc), file=sys.stderr)
        try:
            authorities = solana.mint_authorities(mint)
        except SolanaError as exc:
            print("mint check failed for %s: %s" % (mint, exc), file=sys.stderr)
        scored = score_pool(summary, token_attrs, holders, authorities)
        top1, top10 = _top_shares(holders)
        entry = dict(summary)
        entry.update(
            {
                "token_name": token_name,
                "token_symbol": token_symbol,
                "top1_pct": top1,
                "top10_pct": top10,
                "holders_count": len(holders) if holders else 0,
                "mint_live": (
                    authorities.get("mint_authority_live")
                    if authorities
                    else None
                ),
                "freeze_live": (
                    authorities.get("freeze_authority_live")
                    if authorities
                    else None
                ),
                "score": scored["score"],
                "verdict": scored["verdict"],
                "reasons": scored["reasons"],
                "flags": scored["flags"],
            }
        )
        results.append(entry)
        print(
            "%s %s %d/100 %s"
            % (entry["verdict"], entry["name"], entry["score"], mint[:12])
        )

    counts = {"WATCH": 0, "MONITOR": 0, "AVOID": 0}
    for entry in results:
        counts[entry["verdict"]] = counts.get(entry["verdict"], 0) + 1

    now = datetime.now(timezone.utc)
    brief = {
        "date": now.strftime("%Y-%m-%d"),
        "generated_at": now.strftime("%Y-%m-%d %H:%M"),
        "scanned": scanned,
        "enriched": len(results),
        "counts": counts,
        "sol_price_usd": sol_price,
        "sol_change_24h": sol_change,
        "pools": results,
    }
    md_path = os.path.join(out_dir, "brief-%s.md" % brief["date"])
    html_path = os.path.join(out_dir, "brief-%s.html" % brief["date"])
    with open(md_path, "w", encoding="utf-8") as handle:
        handle.write(brief_mod.render_markdown(brief))
    with open(html_path, "w", encoding="utf-8") as handle:
        handle.write(brief_mod.render_html(brief))
    with open(
        os.path.join(out_dir, "brief-%s.json" % brief["date"]),
        "w",
        encoding="utf-8",
    ) as handle:
        json.dump(brief, handle, indent=2, ensure_ascii=False)
    with open(os.path.join(out_dir, "brief.md"), "w", encoding="utf-8") as handle:
        handle.write(brief_mod.render_markdown(brief))
    with open(
        os.path.join(out_dir, "brief.html"), "w", encoding="utf-8"
    ) as handle:
        handle.write(brief_mod.render_html(brief))
    entries = []
    for name in sorted(os.listdir(out_dir)):
        if name.startswith("brief-") and name.endswith(".html"):
            date = name[len("brief-"):-len(".html")]
            entries.append(
                (date, "brief-%s.md" % date, "brief-%s.html" % date)
            )
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as handle:
        handle.write(brief_mod.render_index(entries))
    print(
        "Brief written: %s, %s (%d WATCH, %d MONITOR, %d AVOID)"
        % (
            md_path,
            html_path,
            counts.get("WATCH", 0),
            counts.get("MONITOR", 0),
            counts.get("AVOID", 0),
        )
    )
    return 0


def run_wallet(address):
    client = CoinGeckoClient()
    solana = SolanaClient()
    holdings = solana.token_accounts(address)
    if not holdings:
        print("No SPL token holdings found for %s" % address)
        return 0
    prices = {}
    changes = {}
    mints = [h["mint"] for h in holdings]
    for start in range(0, len(mints), 20):
        chunk = mints[start : start + 20]
        try:
            price_resp = client.token_prices("solana", chunk)
            attrs = (
                price_resp.get("data", {}).get("attributes", {})
                if isinstance(price_resp.get("data"), dict)
                else {}
            )
            for mint, raw in (attrs.get("token_prices", {}) or {}).items():
                prices[mint] = _to_float(raw)
            for mint, raw in (
                attrs.get("h24_price_change_percentage", {}) or {}
            ).items():
                changes[mint] = _to_float(raw)
        except (CoinGeckoError, KeyError, TypeError, ValueError) as exc:
            print("batch price failed: %s" % exc, file=sys.stderr)
    rows = []
    total = 0.0
    for holding in holdings:
        mint = holding["mint"]
        price = prices.get(mint)
        change = changes.get(mint)
        value = (price * holding["amount"]) if price else None
        if value:
            total += value
        rows.append(
            {
                "mint": mint,
                "amount": holding["amount"],
                "price": price,
                "change_24h": change,
                "value": value,
            }
        )
    print("Wallet %s" % address)
    print("%-46s %18s %14s %10s %14s" % ("mint", "amount", "price", "24h", "value"))
    for row in sorted(rows, key=lambda r: r["value"] or 0, reverse=True):
        print(
            "%-46s %18.4f %14s %10s %14s"
            % (
                row["mint"],
                row["amount"],
                brief_mod.fmt_price(row["price"]),
                brief_mod.fmt_pct(row["change_24h"]),
                brief_mod.fmt_usd(row["value"]),
            )
        )
    print("Total value: %s" % brief_mod.fmt_usd(total))
    print("Data by CoinGecko API. Holdings read from Solana RPC.")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_dotenv(os.path.join(root, ".env"))
    parser = argparse.ArgumentParser(prog="tailscout")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ping", help="verify CoinGecko API access")
    run_parser = sub.add_parser("run", help="publish the daily brief")
    run_parser.add_argument("--max-enrich", type=int, default=15)
    run_parser.add_argument("--out", default=os.path.join(root, "output"))
    wallet_parser = sub.add_parser("wallet", help="check a wallet")
    wallet_parser.add_argument("address")
    args = parser.parse_args(argv)
    if args.command == "ping":
        print(json.dumps(CoinGeckoClient().ping(), indent=2))
        return 0
    if args.command == "run":
        return run_brief(args.max_enrich, args.out)
    if args.command == "wallet":
        return run_wallet(args.address)
    return 2


if __name__ == "__main__":
    sys.exit(main())

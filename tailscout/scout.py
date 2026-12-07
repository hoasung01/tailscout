"""Screening and scoring for TailScout.

Every rule below is stated in one place so the brief can show exactly why
a pool got its score. Nothing here calls a network. All numbers come from
the CoinGecko onchain API or Solana RPC, passed in as plain dicts.

Scoring (0-100), each rule adds points and a human-readable reason:
- Liquidity: >=$50k +25, >=$10k +18, >=$5k +12, >=$1k +6
- 24h volume: >=$10k +15, >=$1k +10, >0 +5
- Unique traders (24h): >=50 +10, >=10 +6, >=3 +3
- Mint authority revoked +10, unknown +3, live 0 and the pool is AVOID
- Freeze authority revoked +10, unknown +3, live 0 and verdict caps at MONITOR
- Top holder share: <=10% +15, <=25% +10; top-10 share <=40% +5
- Pump.fun graduation completed +5
- 24h price change inside -50%..+200% +5

Verdicts: score >= 60 WATCH, 35-59 MONITOR, below 35 AVOID.
Hard rules: reserve under $1,000 is AVOID, zero 24h volume and zero traders
is AVOID, a live mint authority is AVOID, no holder data caps at MONITOR.
"""

from datetime import datetime, timezone

# Thresholds, in USD unless stated otherwise.
MIN_RESERVE_USD = 1000.0
MAX_POOL_AGE_HOURS = 24
MAX_ENRICH = 15
QUOTE_TOKENS = {
    "So11111111111111111111111111111111111111112",  # SOL
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",  # USDT
}


def _f(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_time(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return None


def pool_age_hours(pool):
    created = _parse_time(pool["attributes"].get("pool_created_at"))
    if created is None:
        return None
    return (datetime.now(timezone.utc) - created).total_seconds() / 3600.0


def pool_summary(pool):
    """Flatten one new-pool entry into the numbers the brief shows."""
    attrs = pool.get("attributes", {})
    rels = pool.get("relationships", {})
    base = rels.get("base_token", {}).get("data", {}).get("id", "")
    quote = rels.get("quote_token", {}).get("data", {}).get("id", "")
    base_mint = base.replace("solana_", "")
    quote_mint = quote.replace("solana_", "")
    txns = attrs.get("transactions", {}).get("h24", {}) or {}
    volume = attrs.get("volume_usd", {}) or {}
    change = attrs.get("price_change_percentage", {}) or {}
    return {
        "pool_id": pool.get("id", ""),
        "pool_address": attrs.get("address", ""),
        "name": attrs.get("name", "?"),
        "dex": rels.get("dex", {}).get("data", {}).get("id", "?"),
        "base_mint": base_mint,
        "quote_mint": quote_mint,
        "base_price_usd": _f(attrs.get("base_token_price_usd")),
        "quote_price_usd": _f(attrs.get("quote_token_price_usd")),
        "fdv_usd": _f(attrs.get("fdv_usd")),
        "reserve_usd": _f(attrs.get("reserve_in_usd")),
        "volume_h24_usd": _f(volume.get("h24")),
        "buys_h24": int(txns.get("buys") or 0),
        "sells_h24": int(txns.get("sells") or 0),
        "traders_h24": int(txns.get("unique_traders") or 0),
        "change_h24_pct": _f(change.get("h24")),
        "age_hours": pool_age_hours(pool),
        "created_at": attrs.get("pool_created_at"),
    }


def score_pool(summary, token, holders, authorities):
    """Score one pool. Returns score, verdict, reasons, flags.

    token: token-info attributes dict or None.
    holders: list of holder dicts (rank, percentage, value) or None.
    authorities: Solana mint-authority dict or None.
    """
    score = 0
    reasons = []
    flags = []

    reserve = summary.get("reserve_usd") or 0.0
    if reserve >= 50000:
        score += 25
        reasons.append("Liquidity $%.0f (>= $50k)" % reserve)
    elif reserve >= 10000:
        score += 18
        reasons.append("Liquidity $%.0f (>= $10k)" % reserve)
    elif reserve >= 5000:
        score += 12
        reasons.append("Liquidity $%.0f (>= $5k)" % reserve)
    elif reserve >= 1000:
        score += 6
        reasons.append("Liquidity $%.0f (>= $1k)" % reserve)
    else:
        flags.append("Liquidity under $1k ($%.0f)" % reserve)

    volume = summary.get("volume_h24_usd") or 0.0
    if volume >= 10000:
        score += 15
        reasons.append("24h volume $%.0f (>= $10k)" % volume)
    elif volume >= 1000:
        score += 10
        reasons.append("24h volume $%.0f (>= $1k)" % volume)
    elif volume > 0:
        score += 5
        reasons.append("24h volume $%.2f" % volume)

    traders = summary.get("traders_h24") or 0
    if traders >= 50:
        score += 10
        reasons.append("%d unique traders in 24h" % traders)
    elif traders >= 10:
        score += 6
        reasons.append("%d unique traders in 24h" % traders)
    elif traders >= 3:
        score += 3
        reasons.append("%d unique traders in 24h" % traders)

    mint_live = None
    freeze_live = None
    if authorities is not None:
        mint_live = authorities.get("mint_authority_live")
        freeze_live = authorities.get("freeze_authority_live")
    if mint_live is False:
        score += 10
        reasons.append("Mint authority revoked")
    elif mint_live is True:
        flags.append("Mint authority is LIVE (creator can mint more)")
    else:
        score += 3
        flags.append("Mint authority unreadable onchain")
    if freeze_live is False:
        score += 10
        reasons.append("Freeze authority revoked")
    elif freeze_live is True:
        flags.append("Freeze authority is LIVE (creator can freeze holders)")
    else:
        score += 3
        flags.append("Freeze authority unreadable onchain")

    if holders:
        top1 = _f(holders[0].get("percentage"))
        top10 = sum((_f(h.get("percentage")) or 0.0) for h in holders[:10])
        if top1 is not None and top1 <= 10:
            score += 15
            reasons.append("Top holder owns %.1f%% (<= 10%%)" % top1)
        elif top1 is not None and top1 <= 25:
            score += 10
            reasons.append("Top holder owns %.1f%% (<= 25%%)" % top1)
        else:
            flags.append("Top holder owns %.1f%%" % (top1 or 0.0))
        if top10 <= 40:
            score += 5
            reasons.append("Top 10 holders own %.1f%% (<= 40%%)" % top10)
        else:
            flags.append("Top 10 holders own %.1f%%" % top10)
    else:
        flags.append("No holder data from CoinGecko yet")

    if token:
        launchpad = token.get("launchpad_details") or {}
        if launchpad.get("completed") is True:
            score += 5
            reasons.append("Graduated from its launchpad")
        elif launchpad:
            # The API reports graduation as a 0-100 percentage.
            grad = float(launchpad.get("graduation_percentage") or 0)
            flags.append(
                "Still on its launchpad (graduation %.1f%%)" % grad
            )

    change = summary.get("change_h24_pct")
    if change is not None and -50.0 <= change <= 200.0:
        score += 5
        reasons.append("24h change %+.1f%% (inside -50%%..+200%%)" % change)
    elif change is not None:
        flags.append("24h change %+.1f%% (extreme move)" % change)

    score = max(0, min(100, score))

    if score >= 60:
        verdict = "WATCH"
    elif score >= 35:
        verdict = "MONITOR"
    else:
        verdict = "AVOID"

    if mint_live is True:
        verdict = "AVOID"
    if freeze_live is True and verdict == "WATCH":
        verdict = "MONITOR"
    if reserve < MIN_RESERVE_USD:
        verdict = "AVOID"
    if (summary.get("volume_h24_usd") or 0.0) <= 0 and traders <= 0:
        verdict = "AVOID"
    if not holders and verdict == "WATCH":
        verdict = "MONITOR"

    return {
        "score": score,
        "verdict": verdict,
        "reasons": reasons,
        "flags": flags,
    }


def select_pools(new_pools_response, max_enrich=MAX_ENRICH):
    """Pick the pools worth enriching from a new_pools response.

    Dedupes by base token (keeps the highest-reserve pool), keeps SOL /
    stablecoin-quoted pools created in the last 24h, and returns the top
    entries by reserve in USD.
    """
    pools = new_pools_response.get("data", []) or []
    best_by_token = {}
    for pool in pools:
        summary = pool_summary(pool)
        if summary["age_hours"] is None:
            continue
        if summary["age_hours"] > MAX_POOL_AGE_HOURS:
            continue
        if summary["quote_mint"] not in QUOTE_TOKENS:
            continue
        key = summary["base_mint"]
        prev = best_by_token.get(key)
        if prev is None or (summary["reserve_usd"] or 0) > (
            prev["reserve_usd"] or 0
        ):
            best_by_token[key] = summary
    ranked = sorted(
        best_by_token.values(),
        key=lambda s: s["reserve_usd"] or 0,
        reverse=True,
    )
    return ranked[:max_enrich]

"""Render the TailScout daily brief as Markdown and as a static HTML page.

Every number in the brief comes from the live run and is linked to its
CoinGecko source (the GeckoTerminal pool or token page). The page carries
the required "Data by CoinGecko API" attribution.
"""

import html as html_lib
from datetime import datetime, timezone


def fmt_usd(value):
    if value is None:
        return "n/a"
    if value >= 1_000_000:
        return "$%.2fM" % (value / 1_000_000)
    if value >= 1_000:
        return "$%.1fk" % (value / 1_000)
    if value >= 1:
        return "$%.2f" % value
    return "$%.4f" % value


def fmt_price(value):
    if value is None:
        return "n/a"
    if value >= 1:
        return "$%.4f" % value
    if value >= 0.01:
        return "$%.6f" % value
    return "$%.9f" % value


def fmt_pct(value):
    if value is None:
        return "n/a"
    return "%+.1f%%" % value


def _pool_links(pool):
    return {
        "geckoterminal_pool": (
            "https://www.geckoterminal.com/solana/pools/%s"
            % pool["pool_address"]
        ),
        "geckoterminal_token": (
            "https://www.geckoterminal.com/solana/tokens/%s"
            % pool["base_mint"]
        ),
        "solscan": "https://solscan.io/token/%s" % pool["base_mint"],
    }


def _authority_text(pool):
    mint = pool.get("mint_live")
    freeze = pool.get("freeze_live")
    def _word(value):
        if value is True:
            return "LIVE"
        if value is False:
            return "revoked"
        return "unknown"
    return "mint %s, freeze %s" % (_word(mint), _word(freeze))


def render_markdown(brief):
    lines = []
    lines.append("# TailScout daily brief — %s" % brief["date"])
    lines.append("")
    lines.append(
        "Autonomous scout for new Solana pools. Generated %s UTC."
        % brief["generated_at"]
    )
    lines.append("")
    counts = brief["counts"]
    lines.append(
        "Scanned %d new pools, enriched %d. Verdicts: **%d WATCH**, "
        "%d MONITOR, %d AVOID."
        % (
            brief["scanned"],
            brief["enriched"],
            counts.get("WATCH", 0),
            counts.get("MONITOR", 0),
            counts.get("AVOID", 0),
        )
    )
    if brief.get("sol_price_usd"):
        lines.append(
            "SOL reference price at run time: %s (24h %s)."
            % (
                fmt_price(brief["sol_price_usd"]),
                fmt_pct(brief.get("sol_change_24h")),
            )
        )
    lines.append("")
    lines.append("## How the score works")
    lines.append("")
    lines.append(
        "Score 0-100. Liquidity up to +25, 24h volume up to +15, unique "
        "traders up to +10, mint authority revoked +10, freeze authority "
        "revoked +10, top holder share up to +15, top-10 share +5, "
        "launchpad graduation +5, sane 24h move +5. WATCH at 60+, "
        "MONITOR at 35+, otherwise AVOID. A live mint authority, "
        "liquidity under $1,000, or zero 24h activity forces AVOID. "
        "No holder data caps a pool at MONITOR."
    )
    lines.append("")
    for pool in brief["pools"]:
        links = _pool_links(pool)
        lines.append(
            "## %s — %s %d/100"
            % (
                pool["name"],
                pool["verdict"],
                pool["score"],
            )
        )
        lines.append("")
        lines.append(
            "- Token: %s (%s), mint [%s](%s)"
            % (
                pool.get("token_name") or "?",
                pool.get("token_symbol") or "?",
                pool["base_mint"][:8] + "...",
                links["geckoterminal_token"],
            )
        )
        lines.append(
            "- Pool: [%s on %s](%s), created %s (%.1f h ago)"
            % (
                pool["pool_address"][:8] + "...",
                pool["dex"],
                links["geckoterminal_pool"],
                pool.get("created_at") or "?",
                pool.get("age_hours") or 0,
            )
        )
        lines.append(
            "- Price: %s, FDV: %s, liquidity: %s"
            % (
                fmt_price(pool.get("base_price_usd")),
                fmt_usd(pool.get("fdv_usd")),
                fmt_usd(pool.get("reserve_usd")),
            )
        )
        lines.append(
            "- 24h volume: %s, buys %d / sells %d, %d unique traders, "
            "24h change %s"
            % (
                fmt_usd(pool.get("volume_h24_usd")),
                pool.get("buys_h24") or 0,
                pool.get("sells_h24") or 0,
                pool.get("traders_h24") or 0,
                fmt_pct(pool.get("change_h24_pct")),
            )
        )
        lines.append(
            "- Top holder: %s, top 10: %s, authorities: %s"
            % (
                fmt_pct(pool.get("top1_pct")),
                fmt_pct(pool.get("top10_pct")),
                _authority_text(pool),
            )
        )
        if pool.get("reasons"):
            lines.append("- Why it scored: " + "; ".join(pool["reasons"]))
        if pool.get("flags"):
            lines.append("- Flags: " + "; ".join(pool["flags"]))
        lines.append(
            "- Sources: [pool](%s), [token](%s), [Solscan](%s)"
            % (
                links["geckoterminal_pool"],
                links["geckoterminal_token"],
                links["solscan"],
            )
        )
        lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(
        "Data by CoinGecko API. Pool and holder data from the CoinGecko "
        "onchain API; mint and freeze authority read from Solana RPC. "
        "This brief is research, not financial advice."
    )
    lines.append("")
    return "\n".join(lines)


def render_html(brief):
    esc = html_lib.escape
    counts = brief["counts"]
    cards = []
    for pool in brief["pools"]:
        links = _pool_links(pool)
        badge_class = pool["verdict"].lower()
        reasons = "".join(
            "<li>%s</li>" % esc(r) for r in pool.get("reasons", [])
        )
        flags = "".join(
            "<li class='flag'>%s</li>" % esc(f) for f in pool.get("flags", [])
        )
        cards.append(
            """
      <article class="card">
        <header>
          <h2>{name}</h2>
          <span class="badge {badge}">{verdict} {score}/100</span>
        </header>
        <p class="sub">{token_name} ({token_symbol}) &middot; {dex} &middot;
        pool created {created} ({age:.1f} h ago)</p>
        <table>
          <tr><th>Price</th><td>{price}</td><th>FDV</th><td>{fdv}</td></tr>
          <tr><th>Liquidity</th><td>{reserve}</td><th>24h volume</th><td>{volume}</td></tr>
          <tr><th>Trades 24h</th><td>{buys} buys / {sells} sells</td><th>Traders 24h</th><td>{traders}</td></tr>
          <tr><th>24h change</th><td>{change}</td><th>Top holder</th><td>{top1} (top 10: {top10})</td></tr>
          <tr><th>Authorities</th><td colspan="3">{authorities}</td></tr>
        </table>
        <h3>Why it scored</h3>
        <ul>{reasons}</ul>
        <h3>Flags</h3>
        <ul>{flags}</ul>
        <p class="links"><a href="{pool_link}">Pool on GeckoTerminal</a> &middot;
        <a href="{token_link}">Token on GeckoTerminal</a> &middot;
        <a href="{solscan}">Solscan</a></p>
      </article>
            """.format(
                name=esc(pool["name"]),
                badge=badge_class,
                verdict=esc(pool["verdict"]),
                score=pool["score"],
                token_name=esc(pool.get("token_name") or "?"),
                token_symbol=esc(pool.get("token_symbol") or "?"),
                dex=esc(pool["dex"]),
                created=esc(pool.get("created_at") or "?"),
                age=pool.get("age_hours") or 0,
                price=fmt_price(pool.get("base_price_usd")),
                fdv=fmt_usd(pool.get("fdv_usd")),
                reserve=fmt_usd(pool.get("reserve_usd")),
                volume=fmt_usd(pool.get("volume_h24_usd")),
                buys=pool.get("buys_h24") or 0,
                sells=pool.get("sells_h24") or 0,
                traders=pool.get("traders_h24") or 0,
                change=fmt_pct(pool.get("change_h24_pct")),
                top1=fmt_pct(pool.get("top1_pct")),
                top10=fmt_pct(pool.get("top10_pct")),
                authorities=esc(_authority_text(pool)),
                reasons=reasons or "<li>No scoring reasons recorded.</li>",
                flags=flags or "<li>None.</li>",
                pool_link=links["geckoterminal_pool"],
                token_link=links["geckoterminal_token"],
                solscan=links["solscan"],
            )
        )
    sol_line = ""
    if brief.get("sol_price_usd"):
        sol_line = (
            "<p>SOL reference price at run time: %s (24h %s).</p>"
            % (
                fmt_price(brief["sol_price_usd"]),
                fmt_pct(brief.get("sol_change_24h")),
            )
        )
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TailScout daily brief — {date}</title>
<style>
body {{ font-family: -apple-system, Segoe UI, Helvetica, Arial, sans-serif;
  max-width: 860px; margin: 0 auto; padding: 24px; color: #1a1a1a;
  background: #fafafa; line-height: 1.5; }}
h1 {{ font-size: 28px; margin-bottom: 4px; }}
.summary {{ background: #fff; border: 1px solid #ddd; border-radius: 8px;
  padding: 16px; }}
.card {{ background: #fff; border: 1px solid #ddd; border-radius: 8px;
  padding: 16px; margin: 16px 0; }}
.card header {{ display: flex; justify-content: space-between;
  align-items: baseline; gap: 12px; }}
.card h2 {{ margin: 0; font-size: 20px; }}
.badge {{ font-weight: 700; padding: 4px 10px; border-radius: 999px;
  font-size: 14px; white-space: nowrap; }}
.watch {{ background: #dcfce7; color: #166534; }}
.monitor {{ background: #fef9c3; color: #854d0e; }}
.avoid {{ background: #fee2e2; color: #991b1b; }}
.sub {{ color: #555; margin-top: 4px; }}
table {{ width: 100%; border-collapse: collapse; margin: 12px 0; }}
th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #eee;
  vertical-align: top; }}
th {{ color: #555; font-weight: 600; width: 18%; }}
li.flag {{ color: #991b1b; }}
.links {{ font-size: 14px; }}
footer {{ color: #666; font-size: 13px; margin-top: 24px; }}
</style>
</head>
<body>
<h1>TailScout daily brief — {date}</h1>
<p>Autonomous scout for new Solana pools. Generated {generated} UTC.</p>
<div class="summary">
<p>Scanned {scanned} new pools, enriched {enriched}. Verdicts:
<strong>{watch} WATCH</strong>, {monitor} MONITOR, {avoid} AVOID.</p>
{sol_line}
<p>Score 0-100. Liquidity up to +25, 24h volume up to +15, unique traders
up to +10, mint authority revoked +10, freeze authority revoked +10, top
holder share up to +15, top-10 share +5, launchpad graduation +5, sane 24h
move +5. WATCH at 60+, MONITOR at 35+, otherwise AVOID. A live mint
authority, liquidity under $1,000, or zero 24h activity forces AVOID.
No holder data caps a pool at MONITOR.</p>
</div>
{cards}
<footer>
<p>Data by CoinGecko API. Pool and holder data from the CoinGecko onchain
API; mint and freeze authority read from Solana RPC. This brief is research,
not financial advice. Page rendered {now}.</p>
</footer>
</body>
</html>
""".format(
        date=esc(brief["date"]),
        generated=esc(brief["generated_at"]),
        scanned=brief["scanned"],
        enriched=brief["enriched"],
        watch=counts.get("WATCH", 0),
        monitor=counts.get("MONITOR", 0),
        avoid=counts.get("AVOID", 0),
        sol_line=sol_line,
        cards="\n".join(cards),
        now=now,
    )


def render_index(entries):
    """entries: list of (date, md_filename, html_filename)."""
    items = "".join(
        '<li><a href="{h}">{d}</a> &middot; '
        '<a href="{m}">Markdown</a></li>\n'.format(h=h, d=d, m=m)
        for d, m, h in entries
    )
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TailScout — daily briefs</title>
<style>
body {{ font-family: -apple-system, Segoe UI, Helvetica, Arial, sans-serif;
  max-width: 720px; margin: 0 auto; padding: 24px; color: #1a1a1a;
  background: #fafafa; line-height: 1.5; }}
</style>
</head>
<body>
<h1>TailScout — daily briefs</h1>
<p>An autonomous scout for new Solana pools. Every number is sourced from
live CoinGecko onchain data and Solana RPC. Data by CoinGecko API.</p>
<ul>
{items}</ul>
<p><a href="brief.html">Latest brief</a></p>
</body>
</html>
""".format(items=items or "<li>No briefs yet.</li>\n")

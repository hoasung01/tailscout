# TailScout

An autonomous scout for new Solana pools. It reads the newest pools from
the CoinGecko onchain API, screens out obvious risks, scores the survivors
with transparent rules, and publishes a short daily brief as a web page and
as Markdown. Every number in the brief links to its CoinGecko source.

Built for the Long Tail hackathon (CoinGecko API x Superteam), AI Agents
track. This is an original build. It learned from the Builder Kit's
"24/7 market agent" recipe (which endpoints to use, how to attribute data)
but it is a different product: a pool screener with onchain authority
checks, not a portfolio explainer.

## What it does

1. **Fetch** — pulls the newest Solana pools from
   `GET /api/v3/onchain/networks/solana/new_pools`.
2. **Enrich** — for the top pools by liquidity it fetches token info
   (`/onchain/networks/solana/tokens/{address}`), top holders
   (`.../tokens/{address}/top_holders`), and reads the mint account from
   Solana RPC to check the mint and freeze authorities.
3. **Screen and score** — transparent 0-100 rules (see "How the score
   works" below). A live mint authority, liquidity under $1,000, or zero
   24h activity forces AVOID. No holder data caps a pool at MONITOR.
4. **Publish** — writes `output/brief-YYYY-MM-DD.md`,
   `output/brief-YYYY-MM-DD.html`, `output/brief-YYYY-MM-DD.json`, plus
   `output/brief.md`, `output/brief.html` and `output/index.html` for the
   latest brief.
5. **Wallet check** — `python -m tailscout wallet <address>` lists a
   wallet's SPL holdings from Solana RPC and prices each holding live
   through CoinGecko, with 24h change and a total value.

## Quickstart

```bash
cp .env.example .env
# edit .env and add your CoinGecko Pro API key (Analyst plan or above)
python -m tailscout ping
python -m tailscout run
# open output/brief.html
python -m tailscout wallet <any-solana-address>
```

Requirements: Python 3.10 or newer. No third-party packages — the standard
library only, so `pip install` is not needed.

## How CoinGecko API is used

CoinGecko API is the source of truth for every market number in this
project:

- `onchain/networks/solana/new_pools` — the candidate list, newest first.
- `onchain/networks/solana/tokens/{address}` — token name, symbol,
  decimals, supply, price, FDV, and launchpad graduation state.
- `onchain/networks/solana/tokens/{address}/top_holders` — holder
  concentration (top holder share, top-10 share, USD values).
- `onchain/simple/networks/solana/token_price/{address}` — live price and
  24h change for the SOL reference price and for wallet holdings.

Solana RPC (`https://api.mainnet-beta.solana.com`, no key needed) supplies
the onchain half: mint and freeze authority flags from the mint account,
and token accounts for the wallet check. Every figure in the brief is
fetched live at run time and linked to its GeckoTerminal source page.
Nothing is invented, cached from an earlier day, or hardcoded.

Data shown anywhere in the brief is labelled "Data by CoinGecko API".

## How Solana is used

- Solana onchain data is the product's second source of truth: mint
  authority and freeze authority are read directly from the mint account
  on Solana mainnet, and the wallet check reads token accounts from
  Solana RPC.
- The scout only covers Solana pools (new_pools on network `solana`,
  SOL/USDC/USDT quotes) and links every pool and token to Solscan.

## How the score works

Score 0-100, each rule adds points and a reason that appears in the brief:

- Liquidity: >= $50k +25, >= $10k +18, >= $5k +12, >= $1k +6
- 24h volume: >= $10k +15, >= $1k +10, >0 +5
- Unique traders (24h): >= 50 +10, >= 10 +6, >= 3 +3
- Mint authority revoked +10, unreadable +3, live 0 and forces AVOID
- Freeze authority revoked +10, unreadable +3, live 0 and caps at MONITOR
- Top holder share: <= 10% +15, <= 25% +10; top-10 share <= 40% +5
- Launchpad graduation completed +5
- 24h price change inside -50%..+200% +5

Verdicts: 60+ WATCH, 35-59 MONITOR, below 35 AVOID. Hard rules: reserve
under $1,000 is AVOID; zero 24h volume and zero traders is AVOID; a live
mint authority is AVOID; no holder data caps at MONITOR.

## Commands

```bash
python -m tailscout ping                    # verify API access
python -m tailscout run                     # publish today's brief
python -m tailscout run --max-enrich 10     # enrich fewer pools
python -m tailscout wallet <address>        # price a wallet's holdings
python -m unittest discover tests -v        # run the unit tests (no network)
```

## Configuration

`.env` (copy from `.env.example`):

- `COINGECKO_API_KEY` — your CoinGecko Pro API key. Required for the
  default `http` transport. Keep it in `.env` only; never commit it.
- `TAILSCOUT_TRANSPORT` — `http` (default) or `helper`.
- `CG_HELPER` — path to the `cg.py` helper, only used with the `helper`
  transport (the author's own machine, where the key lives in a vault).

## What this is not

- Not financial advice. The brief is research: it flags pools that pass
  mechanical checks and explains why. A WATCH verdict is not a buy signal.
- The agent never trades, never moves funds, and never signs transactions.

## License

MIT. See `LICENSE`.

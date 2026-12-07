"""Solana JSON-RPC client for TailScout.

Reads public onchain data only. No keys, no signing, no transactions.

Two checks power the scout's risk screen:
- Mint authority: the SPL Token mint account holds a mint-authority flag
  and a freeze-authority flag. A live mint authority means the creator can
  mint new supply at will. A live freeze authority means the creator can
  freeze any holder's tokens. Both are read from the mint account bytes,
  which follow the same 82-byte base layout for SPL Token and Token-2022.
- Token accounts: getTokenAccountsByOwner lists a wallet's SPL holdings,
  which the wallet check prices through CoinGecko.
"""

import base64
import json
import struct
import urllib.request

DEFAULT_RPC = "https://api.mainnet-beta.solana.com"
TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"


class SolanaError(Exception):
    pass


class SolanaClient:
    def __init__(self, rpc_url=None):
        self.rpc_url = rpc_url or DEFAULT_RPC

    def _rpc(self, method, params):
        payload = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        ).encode("utf-8")
        request = urllib.request.Request(
            self.rpc_url,
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise SolanaError("Solana RPC failed: %s" % exc) from exc
        if body.get("error"):
            raise SolanaError("Solana RPC error: %s" % body["error"])
        return body["result"]

    def mint_authorities(self, mint_address):
        """Return mint/freeze authority status for a token mint.

        Returns a dict with:
        - program: "spl-token" or "token-2022" (or None when unknown)
        - mint_authority_live: True, False, or None when unreadable
        - freeze_authority_live: True, False, or None when unreadable
        - supply: raw supply as int, or None
        - decimals: int, or None
        """
        result = self._rpc(
            "getAccountInfo",
            [mint_address, {"encoding": "base64"}],
        )
        value = result.get("value")
        if not value or not value.get("data"):
            return {
                "program": None,
                "mint_authority_live": None,
                "freeze_authority_live": None,
                "supply": None,
                "decimals": None,
            }
        owner = value.get("owner")
        program = None
        if owner == TOKEN_PROGRAM:
            program = "spl-token"
        elif owner == TOKEN_2022_PROGRAM:
            program = "token-2022"
        raw = base64.b64decode(value["data"][0])
        if len(raw) < 82:
            return {
                "program": program,
                "mint_authority_live": None,
                "freeze_authority_live": None,
                "supply": None,
                "decimals": None,
            }
        mint_opt = struct.unpack_from("<I", raw, 0)[0]
        supply = struct.unpack_from("<Q", raw, 36)[0]
        decimals = raw[44]
        freeze_opt = struct.unpack_from("<I", raw, 46)[0]
        return {
            "program": program,
            "mint_authority_live": bool(mint_opt),
            "freeze_authority_live": bool(freeze_opt),
            "supply": supply,
            "decimals": decimals,
        }

    def token_accounts(self, wallet_address):
        """List a wallet's SPL token holdings with amounts.

        Returns a list of dicts: mint, amount (float), decimals.
        Zero-balance accounts are skipped.
        """
        holdings = []
        for program in (TOKEN_PROGRAM, TOKEN_2022_PROGRAM):
            result = self._rpc(
                "getTokenAccountsByOwner",
                [
                    wallet_address,
                    {"programId": program},
                    {"encoding": "jsonParsed"},
                ],
            )
            for entry in result.get("value", []):
                info = entry["account"]["data"]["parsed"]["info"]
                amount = info["tokenAmount"]
                ui_amount = float(amount.get("uiAmount") or 0)
                if ui_amount <= 0:
                    continue
                holdings.append(
                    {
                        "mint": info["mint"],
                        "amount": ui_amount,
                        "decimals": int(amount["decimals"]),
                        "program": (
                            "token-2022"
                            if program == TOKEN_2022_PROGRAM
                            else "spl-token"
                        ),
                    }
                )
        return holdings

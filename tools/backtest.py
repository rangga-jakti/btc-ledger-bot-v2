#!/usr/bin/env python3
"""Local backtest on the kit practice dataset.

Mirrors the ledger rules in RULES.txt with exact integer arithmetic:
orders decided on one step fill at the next step opens, a 0.3 percent
fee applies to every fill and to the closing sale, and the score is
final BTC times (1 minus worst drawdown).

Usage: python3 tools/backtest.py <kit-dataset-dir>
"""

import gzip
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import main as bot_module  # noqa: E402

SCALE = 1_000_000_000_000
ASSETS = ("ETH", "SOL", "RAY")


def load_series(dataset_dir, symbol):
    path = os.path.join(dataset_dir, "candles", symbol + ".ndjson.gz")
    with gzip.open(path, "rt") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def quoted_candles(dataset_dir):
    """Return per step BTC quoted candles, following RULES.txt."""
    btc = load_series(dataset_dir, "BTC")
    series = {name: load_series(dataset_dir, name) for name in ASSETS}
    steps = []
    for i, b in enumerate(btc):
        step = {}
        for name in ASSETS:
            a = series[name][i]
            open_p = int(a["o"]) * SCALE // int(b["o"])
            close_p = int(a["c"]) * SCALE // int(b["c"])
            high_p = int(a["h"]) * SCALE // int(b["l"])
            low_p = int(a["l"]) * SCALE // int(b["h"])
            high_p = max(high_p, open_p, close_p)
            low_p = min(low_p, open_p, close_p)
            step[name] = {
                "asset": name,
                "t": a["t"],
                "open": str(open_p),
                "high": str(high_p),
                "low": str(low_p),
                "close": str(close_p),
                "volume": "0",
            }
        steps.append(step)
    return steps


class Ledger:
    def __init__(self):
        self.cash = SCALE
        self.qty = {name: 0 for name in ASSETS}
        self.latest = {name: 0 for name in ASSETS}
        self.pending = []
        self.trades = 0
        self.rejected = 0
        self.fees = 0
        self.equity_curve = [SCALE]

    def equity(self):
        total = self.cash
        for name in ASSETS:
            if self.qty[name] and self.latest[name]:
                total += self.qty[name] * self.latest[name] // SCALE
        return total

    def fill_pending(self, step):
        for order in self.pending:
            asset = order["asset"]
            if asset not in step:
                self.rejected += 1
                continue
            open_p = int(step[asset]["open"])
            if order["action"] == "buy":
                spend = order["spend"]
                net = spend * 9970 // 10000
                bought = net * SCALE // open_p
                if bought <= 0 or spend > self.cash:
                    self.rejected += 1
                    continue
                self.cash -= spend
                self.qty[asset] += bought
                self.fees += spend - net
                self.trades += 1
            else:
                sell_qty = min(order["qty"], self.qty[asset])
                if sell_qty <= 0:
                    self.rejected += 1
                    continue
                value = sell_qty * open_p // SCALE
                proceeds = value * 9970 // 10000
                self.cash += proceeds
                self.qty[asset] -= sell_qty
                self.fees += value - proceeds
                self.trades += 1
        self.pending = []

    def decide(self, asset, decision, is_last_step):
        action = decision.get("action")
        if action == "hold" and set(decision) == {"action"}:
            return
        pct = decision.get("pct")
        valid = (
            action in ("buy", "sell")
            and set(decision) == {"action", "pct"}
            and isinstance(pct, int)
            and 20 <= pct <= 100
        )
        if not valid:
            self.rejected += 1
            return
        if is_last_step:
            self.rejected += 1
            return
        equity = self.equity()
        if action == "buy":
            spend = equity * pct // 100
            reserved = sum(o["spend"] for o in self.pending if o["action"] == "buy")
            if spend > self.cash - reserved:
                self.rejected += 1
                return
            self.pending.append({"asset": asset, "action": "buy", "spend": spend})
        else:
            amount = (equity * pct // 100) * SCALE // self.latest[asset]
            sell_qty = min(amount, self.qty[asset])
            if sell_qty <= 0:
                self.rejected += 1
                return
            self.pending.append({"asset": asset, "action": "sell", "qty": sell_qty})

    def finish(self):
        for name in ASSETS:
            if self.qty[name] and self.latest[name]:
                value = self.qty[name] * self.latest[name] // SCALE
                proceeds = value * 9970 // 10000
                self.cash += proceeds
                self.fees += value - proceeds
                self.qty[name] = 0
        self.equity_curve.append(self.cash)
        peak = self.equity_curve[0]
        worst_ratio_num = None
        worst = None
        for equity in self.equity_curve:
            peak = max(peak, equity)
            if worst is None or equity * worst[1] < worst[0] * peak:
                worst = (equity, peak)
        score = self.cash * worst[0] // worst[1]
        drawdown = 1.0 - worst[0] / worst[1]
        return {
            "final_btc": self.cash / SCALE,
            "score_btc": score / SCALE,
            "worst_drawdown_pct": drawdown * 100,
            "trades": self.trades,
            "rejected": self.rejected,
            "fees_btc": self.fees / SCALE,
        }


def run(dataset_dir, bot=None):
    steps = quoted_candles(dataset_dir)
    bot = bot or bot_module.Bot()
    ledger = Ledger()
    for index, step in enumerate(steps):
        ledger.fill_pending(step)
        for name in ASSETS:
            candle = step[name]
            ledger.latest[name] = int(candle["close"])
            decision = bot.on_candle(dict(candle))
            ledger.decide(name, decision, index == len(steps) - 1)
        ledger.equity_curve.append(ledger.equity())
    return ledger.finish()


if __name__ == "__main__":
    dataset = sys.argv[1] if len(sys.argv) > 1 else "dataset"
    result = run(dataset)
    for key, value in result.items():
        print(key, value)

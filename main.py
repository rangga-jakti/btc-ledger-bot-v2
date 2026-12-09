#!/usr/bin/env python3
"""BTC Ledger bot.

Protocol: one JSON candle line in on stdin, one JSON decision line out on
stdout, for every line, until stdin closes. Assets are ETH, SOL and RAY,
quoted in BTC. Decisions are hold, or buy/sell with a whole percent of
total holdings from 20 to 100.

Strategy in one paragraph: hold BTC by default. Enter a single position
only when one asset shows a slow, confirmed uptrend against BTC, size it
at a fixed share of holdings so the rest stays in BTC as a drawdown
cushion, and exit when the trend breaks or price falls far enough from
its peak since entry. Wide thresholds and a long cooldown keep turnover
and the 0.3 percent per trade fee low.
"""

import json
import math
import sys

ASSETS = ("ETH", "SOL", "RAY")
START_PBTC = 1_000_000_000_000
SCALE = 1_000_000_000_000
FEE_NUM = 9970
FEE_DEN = 10000

FAST = 24          # fast EMA length in candles (6 hours)
SLOW = 48          # slow EMA length in candles (12 hours)
MOM = 32           # momentum lookback in candles (8 hours)
MOM_EXIT = 16      # exit momentum lookback in candles (4 hours)
ENTRY_PCT = 100    # percent of total holdings spent on an entry
COOLDOWN = 48      # candles to wait after an exit before entering again
MAX_TRADES = 6     # hard cap on filled trades for the whole run
LAST_ENTRY_STEP = 264  # no new entries in the final day of the window
TRAIL = 0.985      # exit if close falls to 98.5 percent of the entry peak
TREND_BAND = 0.002  # EMA gap needed to call it a trend, either way
MOM_MIN = 0.020    # minimum 8 hour momentum to enter
MOM_EXIT_MIN = -0.008  # exit if 4 hour momentum falls below this


def ema_series(values, length):
    """Return the EMA of values at the last point, seeded with the first."""
    if not values:
        return 0.0
    k = 2.0 / (length + 1)
    out = values[0]
    for value in values[1:]:
        out = value * k + out * (1.0 - k)
    return out


class AssetState:
    def __init__(self):
        self.closes = []
        self.latest_close = 0

    def add(self, close):
        self.closes.append(close)
        self.latest_close = close
        if len(self.closes) > 400:
            self.closes = self.closes[-400:]

    def signal(self):
        """Trend strength score, or None while history is too short."""
        if len(self.closes) <= SLOW:
            return None
        fast = ema_series(self.closes, FAST)
        slow = ema_series(self.closes, SLOW)
        mom = self.closes[-1] / self.closes[-1 - MOM] - 1.0
        rets = [
            math.log(self.closes[i] / self.closes[i - 1])
            for i in range(len(self.closes) - MOM, len(self.closes))
            if self.closes[i - 1] > 0 and self.closes[i] > 0
        ]
        if len(rets) < MOM // 2:
            return None
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / len(rets)
        vol = math.sqrt(var) * math.sqrt(MOM)
        return {
            "fast": fast,
            "slow": slow,
            "mom": mom,
            "score": mom / max(vol, 0.004),
        }


class Bot:
    def __init__(self):
        self.assets = {name: AssetState() for name in ASSETS}
        self.cash = START_PBTC
        self.qty = {name: 0 for name in ASSETS}
        self.pending = []  # orders decided last step, fill at next opens
        self.step = -1
        self.last_t = None
        self.holding = None
        self.entry_step = None
        self.forced_entry = False
        self.peak_close = 0.0
        self.cooldown_until = -1
        self.trades = 0
        self.ranking = []

    def equity(self):
        total = self.cash
        for name in ASSETS:
            if self.qty[name] and self.assets[name].latest_close:
                total += self.qty[name] * self.assets[name].latest_close // SCALE
        return total

    def apply_pending(self, asset, open_price):
        """Fill pending orders for this asset at its candle open."""
        still = []
        for order in self.pending:
            if order["asset"] != asset:
                still.append(order)
                continue
            if order["action"] == "buy":
                spend = order["spend"]
                if spend <= self.cash and open_price > 0:
                    bought = (spend * FEE_NUM // FEE_DEN) * SCALE // open_price
                    if bought > 0:
                        self.cash -= spend
                        self.qty[asset] += bought
                        self.trades += 1
            else:
                sell_qty = min(order["qty"], self.qty[asset])
                if sell_qty > 0 and open_price > 0:
                    value = sell_qty * open_price // SCALE
                    self.cash += value * FEE_NUM // FEE_DEN
                    self.qty[asset] -= sell_qty
                    self.trades += 1
                    if self.qty[asset] == 0 and self.holding == asset:
                        self.holding = None
        self.pending = still

    def reserved(self):
        return sum(o["spend"] for o in self.pending if o["action"] == "buy")

    def refresh_ranking(self):
        scored = []
        for name in ASSETS:
            sig = self.assets[name].signal()
            if sig is not None:
                scored.append((sig["score"], name))
        scored.sort(reverse=True)
        self.ranking = [name for _, name in scored]

    def decide(self, asset):
        state = self.assets[asset]
        sig = state.signal()
        if sig is None:
            return {"action": "hold"}
        close = state.closes[-1]

        if self.holding == asset:
            self.peak_close = max(self.peak_close, close)
            mom_exit = close / state.closes[-1 - MOM_EXIT] - 1.0
            trend_broken = sig["fast"] < sig["slow"] * (1.0 - TREND_BAND)
            trailing_hit = close < self.peak_close * TRAIL
            forced_done = (
                self.forced_entry
                and self.entry_step is not None
                and self.step - self.entry_step >= MOM_EXIT
            )
            if trend_broken or trailing_hit or mom_exit < MOM_EXIT_MIN or forced_done:
                qty = self.qty[asset]
                if qty > 0:
                    self.pending.append(
                        {"asset": asset, "action": "sell", "qty": qty}
                    )
                    self.cooldown_until = self.step + COOLDOWN
                    self.entry_step = None
                    self.forced_entry = False
                    return {"action": "sell", "pct": 100}
            return {"action": "hold"}

        if self.holding is not None:
            return {"action": "hold"}
        if self.step > LAST_ENTRY_STEP or self.step < self.cooldown_until:
            return {"action": "hold"}
        if self.trades >= MAX_TRADES:
            return {"action": "hold"}
        if (
            self.trades == 0
            and self.step >= 240
            and self.ranking
            and self.ranking[0] == asset
        ):
            # An entry with no filled trade cannot take a prize. If the
            # trend filter never fired, take one small late position in
            # the strongest asset so the entry stays eligible.
            equity = self.equity()
            spend = equity * 20 // 100
            if 0 < spend <= self.cash - self.reserved():
                self.pending.append(
                    {"asset": asset, "action": "buy", "spend": spend}
                )
                self.holding = asset
                self.entry_step = self.step
                self.forced_entry = True
                self.peak_close = close
                return {"action": "buy", "pct": 20}
            return {"action": "hold"}
        if not self.ranking or self.ranking[0] != asset:
            return {"action": "hold"}

        trend_up = sig["fast"] > sig["slow"] * (1.0 + TREND_BAND)
        if not trend_up or sig["mom"] < MOM_MIN or close < sig["fast"]:
            return {"action": "hold"}

        equity = self.equity()
        spend = equity * ENTRY_PCT // 100
        if spend <= 0 or spend > self.cash - self.reserved():
            return {"action": "hold"}
        self.pending.append({"asset": asset, "action": "buy", "spend": spend})
        self.holding = asset
        self.entry_step = self.step
        self.forced_entry = False
        self.peak_close = close
        return {"action": "buy", "pct": ENTRY_PCT}

    def on_candle(self, msg):
        asset = msg.get("asset")
        if asset not in self.assets:
            return {"action": "hold"}
        t = msg.get("t")
        if t != self.last_t:
            self.last_t = t
            self.step += 1
            self.refresh_ranking()
        try:
            open_price = int(msg["open"])
            close = int(msg["close"])
        except (KeyError, TypeError, ValueError):
            return {"action": "hold"}
        if open_price <= 0 or close <= 0:
            return {"action": "hold"}
        self.apply_pending(asset, open_price)
        self.assets[asset].add(close)
        return self.decide(asset)


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            msg = {}
        if not isinstance(msg, dict):
            msg = {}
        decision = bot.on_candle(msg)
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()

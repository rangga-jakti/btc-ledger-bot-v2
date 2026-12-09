# BTC Ledger Bot

[![make.fun BTC Ledger](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/rangga-jakti/btc-ledger-bot-v2/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/rangga-jakti/btc-ledger-bot-v2/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A deterministic Python bot for the make.fun BTC Ledger bounty. It reads
one JSON candle line per asset on stdin and answers each line with one
JSON decision on stdout: hold, or buy/sell with a whole percent of
total holdings from 20 to 100.

Assets are ETH, SOL and RAY, quoted in BTC on 15-minute candles. The
bot holds BTC by default, enters a single position only on a slow and
confirmed uptrend against BTC, and exits when the trend breaks. See
STRATEGY.md for the full reasoning.

## Run

```sh
python3 main.py
```

It reads candle lines until stdin closes, then exits. It needs only the
Python standard library, and uses no network, no files and no clock.

## Test

```sh
python3 -m unittest discover -s tests
```

## Local backtest

With the official kit unpacked somewhere on disk:

```sh
python3 tools/backtest.py <kit-dir>/dataset
```

The backtest mirrors the ledger rules with exact integer arithmetic:
next-open fills, the 0.3 percent fee, the closing sale, and the score
as final BTC times (1 minus worst drawdown).

## License

MIT. See LICENSE.

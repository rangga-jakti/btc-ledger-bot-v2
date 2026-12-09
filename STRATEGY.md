# Strategy

The bot trades ETH, SOL and RAY against BTC on 15-minute candles. It
starts with 1 BTC of paper money and is scored on final BTC multiplied
by (1 minus worst drawdown), with a 0.3 percent fee on every fill.

## Core idea

Hold BTC by default. BTC is the safe asset in this scoring system, so
the bot only leaves it when one asset shows a slow, confirmed uptrend
against BTC. It holds at most one position at a time, sized at the
full holdings. The entry signal is deliberately rare and slow, so when
it finally fires the bot commits fully: in a winner-take-most field a
cautious partial size caps the upside that decides the prizes, while
the trend filter, trailing stop and cooldown carry the drawdown
protection instead of a cash cushion.

## Entry

An entry needs all of these at once:

- Enough history for the slow trend filter.
- The fast EMA above the slow EMA by a clear band, not just touching it.
- Positive momentum over the last 8 hours above a minimum threshold.
- Price above the fast EMA, so the bot is not buying a dip inside a
  trend that is already rolling over.
- The asset ranked first by momentum divided by recent volatility, so
  the bot picks the strongest risk-adjusted trend of the three, using
  the ranking from the previous step for every asset in the step.
- No entry in the final day of the window, none during the cooldown
  after an exit, and a hard cap on the number of trades in the run.

## Exit

The position is closed in full when any of these happens:

- The fast EMA falls below the slow EMA by the same clear band.
- Price falls to the trailing stop level under the highest close seen
  since entry.
- Short-term momentum turns clearly negative.

After an exit the bot waits through a long cooldown before it may enter
again. This is deliberate: the fee is charged on both sides, and the
score punishes drawdown, so a fast re-entry into noise costs twice.

One exception protects eligibility. An entry with no filled trade of
its own ranks below every entry that traded and takes no prize. So if
the trend filter never fires, late in the window the bot takes one
small position, 20 percent of holdings in the strongest asset, and
closes it after a short holding period or on the usual exit rules.

## Accounting and safety

The bot keeps its own ledger of cash, positions and pending orders.
Orders decided on one step fill at the next step opens, and the bot
applies each fill when that asset's next candle arrives. Before buying
it checks that the spend fits the cash left after reserving pending
buys, so its orders are not rejected for lack of funds. Every answer
is exactly one protocol decision: hold, or buy/sell with a whole
percent from 20 to 100. Bad or unknown input lines are answered hold.

The bot is deterministic. It uses no randomness, no network, no clock
and no files, so two runs on the same candles decide identically.

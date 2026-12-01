"""Slow-trend BTC bot for make.fun btc-race-24h-20261201-1800.

Trades CBBTC/USDC minute by minute on agent-fun/bars-replay/v1, long only,
one full-size position at a time. The strategy is deliberately slow: one-minute
bars are mostly noise (per-bar stdev ~7 bps) while a full round trip costs
~26 bps in fees, slippage and price impact, so anything fast enough to trade
the noise is chopped to pieces. Only sustained multi-hour trends are worth
riding.

Rules, per symbol, over its closes:
  * Trend: EMA(60) vs EMA(180). Each EMA is seeded as the mean of its first
    span of closes, then moves 2 / (span + 1) of the way to each new close.
  * Entry: buy with all cash when EMA(60) crosses above EMA(180).
  * Exit: sell the whole position when EMA(60) crosses back below EMA(180).
  * Re-entry cooldown: after a sell decision, wait 180 bars before buying
    again. A trend that just broke usually needs time to re-establish itself;
    the first bounce back across the EMAs is most often a whipsaw, not a new
    trend. The cooldown is the same length as the slow EMA span.
  * Every order caps its slippage at 100 bps from the latest close, so a fill
    into a sudden gap is refused rather than filled for almost nothing.

Determinism: the bot keeps its state in plain floats and ints, updated only
from the bars the harness sends. It reads no clock, no environment, no files
and no randomness, so two executions on the same data produce the same orders.
Diagnostics, if any, go to stderr; stdout carries only protocol replies.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

FAST_SPAN = 60
SLOW_SPAN = 180
# Bars to wait after a sell decision before a new entry is allowed.
REENTRY_COOLDOWN_BARS = 180
MAX_SLIPPAGE_BPS = 100


class Ema:
    """One exponential moving average over closes.

    Seeded as the mean of its first ``span`` closes, then each new close
    moves it 2 / (span + 1) of the way. Float64, so the same bars always
    give the same value.
    """

    __slots__ = ("span", "warm", "value")

    def __init__(self, span):
        self.span = span
        self.warm = []
        self.value = None

    def push(self, close):
        if self.value is not None:
            self.value += (2.0 / (self.span + 1)) * (close - self.value)
            return
        self.warm.append(close)
        if len(self.warm) == self.span:
            self.value = sum(self.warm) / self.span


class Series:
    """The trend state of one symbol: its two EMAs and their last gap."""

    __slots__ = ("fast", "slow", "gap", "prev_gap")

    def __init__(self):
        self.fast = Ema(FAST_SPAN)
        self.slow = Ema(SLOW_SPAN)
        self.gap = None
        self.prev_gap = None

    def push(self, close):
        self.fast.push(close)
        self.slow.push(close)
        if self.fast.value is None or self.slow.value is None:
            return
        self.prev_gap = self.gap
        self.gap = self.fast.value - self.slow.value


class TrendBot:
    def __init__(self):
        self.series = {}
        # Batch seq of the last sell decision (-10**9: never sold).
        self.last_sell_seq = -10**9

    def on_batch(self, state, batch):
        fresh = set()
        for bar in batch["bars"]:
            symbol = bar["symbol"]
            s = self.series.get(symbol)
            if s is None:
                s = self.series[symbol] = Series()
            s.push(float(bar["c"]))
            fresh.add(symbol)
        if state.warming_up:
            return []
        hello = state.hello
        caps = hello["caps"]
        min_notional = int(hello["fees"]["min_notional_quote_units"])
        orders = []
        for symbol in hello["symbols"]:
            symbol = symbol["symbol"]
            if symbol not in fresh:
                continue
            s = self.series[symbol]
            if s.gap is None:
                continue
            prev_gap = s.prev_gap
            held = state.positions.get(symbol)
            if held is not None:
                # Exit on the slow cross back down.
                if prev_gap is not None and s.gap < 0 and prev_gap >= 0:
                    orders.append({
                        "side": "sell",
                        "symbol": symbol,
                        "qty": held.qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    })
                    self.last_sell_seq = state.seq
                continue
            # Entry on the slow cross up, once the cooldown has passed.
            if (
                prev_gap is not None
                and s.gap > 0
                and prev_gap <= 0
                and state.seq - self.last_sell_seq >= REENTRY_COOLDOWN_BARS
            ):
                stake = state.cash
                room = state.weight_room(symbol)
                if room < stake:
                    stake = room
                if stake >= min_notional:
                    orders.append({
                        "side": "buy",
                        "symbol": symbol,
                        "notional_quote_units": stake,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    })
        return orders[: caps["max_orders_per_bar"]]


def main():
    bot = TrendBot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()

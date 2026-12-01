# BTC Race 24h Bot — Slow-Trend Trader

A bot for make.fun's **"Race a BTC trading bot live for 24 hours"**
(`btc-race-24h-20261201-1800`). It trades Coinbase Wrapped BTC (CBBTC) against
USDC on 1-minute bars, long only, starting from $1,000 of paper money.

## Strategy

One-minute bars are mostly noise (per-bar stdev ~7 bps) while a full round
trip costs ~26 bps in fees, slippage and price impact, so fast signals get
chopped to pieces. This bot only rides sustained multi-hour trends:

- **Trend:** EMA(60) vs EMA(180) of the closes. Each EMA is seeded as the
  mean of its first span of closes, then moves 2 / (span + 1) toward each new
  close.
- **Entry:** buy with all cash when EMA(60) crosses above EMA(180).
- **Exit:** sell the whole position when EMA(60) crosses back below EMA(180).
- **Re-entry cooldown:** after a sell, wait 180 bars before buying again —
  the first bounce back across the EMAs after a broken trend is usually a
  whipsaw, not a new trend.
- Every order caps slippage at 100 bps from the latest close.

On the published dev window this made **+$31.38 net PnL** (2 trades, max
drawdown 1.1%).

## Run

Python 3.13, standard library only. The bot speaks
`agent-fun/bars-replay/v1` (newline-delimited JSON on stdin/stdout) via the
vendored kit SDK in `vendor/`:

```
python3 -P -s main.py
```

## Files

- `main.py` — the bot (entry point)
- `vendor/makefun_bars.py` — byte-identical copy of the kit's Python SDK shim
- `LICENSE` — MIT

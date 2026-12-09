# BTC Ledger — drawdown-aware trend-ride basket

[![competition](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/sukabima05/btc-ledger-sukabima/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/sukabima05/btc-ledger-sukabima/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

An entry for the [make.fun](https://make.fun) bounty **BTC Ledger: Trade 14 Assets, Keep the Most
BTC**. The bot starts with 1 BTC of paper money, trades ETH, SOL and RAY against BTC on 15-minute
candles at a 0.3% fee, and is scored on the BTC it finishes with times one minus its worst drawdown.

The strategy is a drawdown-aware trend-ride basket: sit in BTC, rotate into an asset only on a
sustained 12-hour uptrend against BTC, hold through ordinary pullbacks, and leave only on a decisive
trend break, a 5% trailing stop, or an equity drawdown guard. At most two positions of 50% of
holdings each, few round trips, no churn. See [STRATEGY.md](STRATEGY.md) for the full reasoning and
backtest results (practice-window score 1.039564 by the kit's own `grade-local`).

## Run it

`main.py` speaks the `agent-fun/btc-ledger/v1` line protocol: one JSON candle per line on stdin,
exactly one JSON decision per line on stdout. Standard library only, deterministic, no network.

```sh
python3 -P -s main.py < candles.ndjson
```

<sub>Entered on [make.fun](https://make.fun/?ref=fz2j89ng&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>

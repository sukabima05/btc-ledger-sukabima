# Strategy — drawdown-aware trend-ride basket

## What the score rewards

The score is **final BTC × (1 − worst drawdown)** of the equity curve. Two consequences drive
everything:

1. Giving BTC back hurts twice: it lowers the final balance *and* deepens the drawdown multiplier.
   A bot that ends at 1.05 BTC after a 10% peak-to-trough dip scores 0.945 — worse than doing
   nothing but one tiny trade.
2. Every round trip costs about 0.6% in fees (0.3% each way), so frequent trading is a steady leak
   that must be repaid by trend capture before it earns anything.

So this bot's first job is to **not lose BTC**; its second is to ride the occasional sustained
alt-vs-BTC trend with enough size to matter.

## How it decides

The bot holds at most **two positions at once** (ETH, SOL, RAY quoted in BTC), each bought with
**50% of total holdings** (reduced automatically when the BTC balance cannot fund the full size).
It mirrors the harness's exact integer accounting for its own balance and positions, applying each
order's fill at the next candle's open, so its view of holdings never drifts from the replay's.

**Entry** (per asset, independently): the asset's 12-hour momentum against BTC (48 candles) is at
least **+0.6%** (RAY needs +0.9% — its pool is the thinnest and choppiest), its 4-hour momentum is
positive, and its close is above its 48-candle EMA. No entries in the last 6 hours of the window,
none during a post-exit cooldown (24 steps per asset), and at most 8 completed round trips.

**Exit** — deliberately stubborn, because pullbacks inside a trend are normal and each exit/re-entry
pair burns 0.6%: leave only when the trend actually breaks — a **5% trailing stop** from the highest
close since entry, 24-hour momentum below **−2%**, 12-hour momentum below **−3.5%** (momentum exits
only after a 6-hour minimum hold), an **equity drawdown guard** (exit everything and pause 16 hours
if equity falls 6% below its peak), or the end of the window approaching (flat by step 284 of 288).

**Trade bar:** an entry with no filled trade ranks below every trader, so if nothing has traded by
step 240 the bot makes one small 20% buy of an asset with non-negative 4-hour momentum. In practice
the trend entries fire long before that.

## Development and backtest

Built against the kit's practice window (1–4 Dec 2026, 288 steps) with an exact-integer replica of
the harness market model, then verified with the kit's own `grade-local`. Several designs were
compared (single-asset momentum rotation, EMA-cross trend following, per-asset baskets, pyramiding);
the shipped design won on a robustness criterion — the worse of the practice window and a
time-reversed mirror of it (a synthetic downtrend stress test) — not on practice score alone.
Parameters were chosen in a flat region of the sensitivity sweep, not at a spike.

Results (score = final BTC × (1 − worst drawdown), start 1 BTC):

| Run | Final BTC | Worst drawdown | Score | Trades |
|---|---|---|---|---|
| This bot, practice window (official `grade-local`) | 1.064554 | 2.35% | **1.039564** | 6 |
| This bot, reversed-window stress test | 0.995468 | 1.48% | 0.980712 | 8 |
| Hold BTC only (reference; ineligible, no trades) | 1.000000 | 0.00% | 1.000000 | 0 |
| Kit momentum baseline, practice window | 0.787967 | 21.20% | 0.620892 | 440 |

The practice window was a strong alt-up period (ETH +8.9%, RAY +9.2% against BTC), which is why
holding wins there; the reversed mirror punishes exactly that. The shipped parameters keep most of
the upside (+6.5% final BTC, shallow 2.35% drawdown) while giving back only ~0.45% of BTC in the
downtrend mirror. Determinism: two `grade-local` executions reproduced byte for byte, and two direct
runs of `main.py` on the practice protocol input produced identical output. The bot is pure
standard-library Python with no randomness, clock, or network use, and answers malformed lines with
a hold so it can never fall out of lockstep with the replay.

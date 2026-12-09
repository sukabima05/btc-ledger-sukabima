# Strategy — efficiency-filtered trend rider with staged sizing

## What the score rewards

The score is **final BTC × (1 − worst drawdown)** of the equity curve. Two consequences drive
everything:

1. Giving BTC back hurts twice: it lowers the final balance *and* deepens the drawdown multiplier.
   A bot that ends at 1.05 BTC after a 10% peak-to-trough dip scores 0.945 — worse than doing
   nothing but one tiny trade.
2. Every round trip costs about 0.6% in fees (0.3% each way), so frequent trading is a steady leak
   that must be repaid by trend capture before it earns anything.

## Why momentum alone is not enough

The first version of this bot entered on 12-hour momentum (+0.6%) and scored 1.0396 on the practice
window. Stress-testing it on hundreds of unseen windows (block-bootstrapped and synthetic regimes)
showed the flaw: in sideways and whipsaw markets it scored ~0.89 — a +0.6% 12-hour blip is usually
noise, so it kept buying noise, paying fees, and stacking drawdown. Its median unseen-window score
was 0.963, with 46% of windows below 0.95.

The fix is to demand an *efficient* trend: the Kaufman efficiency ratio — the net 12-hour move
divided by the total path travelled — separates directional trends from random walks that merely
ended higher. Entries now require efficiency ≥ 0.30 on top of strong momentum.

## How it decides

The bot holds at most **two positions at once** (ETH, SOL, RAY quoted in BTC). It mirrors the
harness's exact integer accounting for its own balance and positions, applying each order's fill at
the next candle's open, so its view of holdings never drifts from the replay's.

**Entry** (per asset, independently): 12-hour momentum against BTC at least **+3.5%** (RAY needs
+7% — its pool is the thinnest and choppiest), 4-hour momentum positive, close above the 48-candle
EMA, and **efficiency ratio ≥ 0.30** over 48 candles. Size is **70% of total holdings** (reduced
automatically when the BTC balance cannot fund the full size). No entries in the last 12 hours of
the window, and at most 3 completed round trips — the bot is deliberately selective.

**Staged sizing:** once a position is **+2%** in profit with 12-hour momentum still above the entry
threshold, the bot adds **40%** more; a second add at **+4%**. Size therefore concentrates only in
trends that have already proven themselves, while unproven entries stay at starter size.

**Exit:** a **1.5% hard stop** below the entry fill price cuts losers before they can stack
drawdown; a **3% trailing stop** from the highest close since entry rides winners; momentum exits
(24-hour below −2%, 12-hour below −4%, after a 3-hour minimum hold) catch decisive trend breaks; an
**equity drawdown guard** exits everything and pauses 16 hours if equity falls 5% below its peak;
everything is flat by step 284 of 288.

**Trade bar:** an entry with no filled trade ranks below every trader, so if nothing has traded by
step 284 the bot makes one minimal 20% buy (preferring an asset with non-negative 4-hour momentum,
unconditionally from step 286) and exits it immediately — about one step of exposure, ~0.12% in fees.

## Development and backtest

Built against the kit's practice window (1–4 Dec 2026, 288 steps) with an exact-integer replica of
the harness market model (verified to reproduce `grade-local` to the pBTC), then tuned for
robustness — not practice score — across 487 unseen windows: circular block bootstraps of the
practice returns (including mirrored, downtrend versions), a time-reversed practice window, and
synthetic up/down/sideways/whipsaw/jump/V-shaped regimes at calibrated volatilities. Parameters sit
in a flat region: perturbing any single parameter by one step changes the robustness utility by at
most ~0.007.

Results (score = final BTC × (1 − worst drawdown), start 1 BTC):

| Run | Final BTC | Worst drawdown | Score | Trades |
|---|---|---|---|---|
| This bot, practice window (official `grade-local`) | 1.036261 | 1.80% | **1.017615** | 3 |
| This bot, reversed-window stress test | 0.9989 | 0.11% | 0.9979 | 2 |
| Previous version, practice window | 1.064554 | 2.35% | 1.039564 | 6 |
| Hold BTC only (reference; ineligible, no trades) | 1.000000 | 0.00% | 1.000000 | 0 |
| Kit momentum baseline, practice window | 0.787967 | 21.20% | 0.620892 | 440 |

Across the 487 unseen windows the previous version scored a median of 0.963 (10th percentile 0.877,
worst 0.847, 46% of windows below 0.95); this version scores a median of **0.998** (10th percentile
**0.960**, worst 0.893, only 7% below 0.95) while keeping comparable trend capture (90th percentile
1.050 vs 1.072; up-trend regime medians 1.009–1.025 vs 1.014–1.016). It gives up ~2 points on the
practice window — a strong alt-up period that rewards loose entries — in exchange for not bleeding
in the chop and downtrend regimes the practice window does not show. Determinism: two `grade-local`
executions reproduced byte for byte. The bot is pure standard-library Python with no randomness,
clock, or network use, and answers malformed lines with a hold so it can never fall out of lockstep
with the replay.

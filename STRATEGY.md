# Strategy — efficiency-filtered trend rider with per-asset gates and drawdown-aware sizing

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

The second version demanded an *efficient* trend — the Kaufman efficiency ratio (net 12-hour move
divided by the total path travelled) at least 0.30 on top of +3.5% momentum — and staged its sizing
with pyramid adds. That repaired the tail (median 0.998, 7% below 0.95) but left upside on the
table: a fixed +3.5% bar is strict for quiet ETH and loose for wild RAY, and full-size entries taken
while the book was already losing kept feeding drawdown.

This version keeps the efficiency idea and fixes those two gaps:

- **Per-asset, volatility-normalised entries.** Thresholds are ETH +2.2%, SOL +3.5%, RAY +9% over
  12 hours, and the move must also exceed **1.1× its own recent 12-hour volatility** (a z-score
  gate), so each pool is judged against its own noise level rather than one fixed percentage.
- **Drawdown-aware sizing.** Entries are 60% of holdings across up to three concurrent trends, but
  once equity sits 1.5% below its peak, new entries shrink to 40% of normal size — a losing stretch
  cannot compound at full size. Pyramiding is gone; the stress tests showed staged adds bought
  upside at the cost of the left tail, while smaller, broader entries did the opposite.

## How it decides

The bot holds at most **three positions at once** (ETH, SOL, RAY quoted in BTC). It mirrors the
harness's exact integer accounting for its own balance and positions, applying each order's fill at
the next candle's open, so its view of holdings never drifts from the replay's.

**Entry** (per asset, independently): 12-hour momentum against BTC at least **+2.2% (ETH), +3.5%
(SOL), +9% (RAY)**; 4-hour momentum positive; close above the 48-candle EMA; **efficiency ratio
≥ 0.25** over 48 candles; and the 12-hour return at least **1.1× the asset's trailing 12-hour
volatility**. Size is **60% of total holdings** (reduced automatically when the BTC balance cannot
fund it, and cut to 40% of normal — 24% — while equity is ≥1.5% below its peak). No entries after
step 252 of 288, and at most 3 completed round trips.

**Exit:** a **2.5% hard stop** below the entry fill price; a **4% trailing stop** from the highest
close since entry rides winners; momentum exits (24-hour below −3%, 12-hour below −4%) catch
decisive trend breaks; an **equity drawdown guard** exits everything and pauses 16 hours if equity
falls 4% below its peak; everything is flat by step 284.

**Trade bar:** an entry with no filled trade ranks below every trader, so if nothing has traded by
step 284 the bot makes one minimal 20% buy (preferring an asset with non-negative 4-hour momentum,
unconditionally from step 286) and exits it immediately — about one step of exposure, ~0.12% in fees.

## Development and backtest

Built against the kit's practice window (1–4 Dec 2026, 288 steps) with an exact-integer replica of
the harness market model (verified to reproduce `grade-local` to the pBTC, and the shipped bot
verified decision-for-decision against the replica on practice, bootstrap and synthetic windows),
then tuned for robustness — not practice score — across **1,137 unseen windows**: circular block
bootstraps of the practice returns at block sizes 16/32/96 (including mirrored, downtrend versions),
a time-reversed practice window, and synthetic up/down/sideways/whipsaw/jump/V-shaped regimes at
0.7–1.7× calibrated volatilities. A 650-window holdout with fresh seeds was kept out of the search
and used only to confirm the final choice. Parameters sit in a flat region: perturbing any single
parameter by one step changes the robustness utility by at most ~0.003.

Results (score = final BTC × (1 − worst drawdown), start 1 BTC):

| Run | Final BTC | Worst drawdown | Score | Trades |
|---|---|---|---|---|
| This bot, practice window (official `grade-local`) | 1.044178 | 2.03% | **1.022970** | 4 |
| This bot, reversed-window stress test | 0.9989 | 0.11% | 0.9979 | 2 |
| Previous version, practice window | 1.036261 | 1.80% | 1.017615 | 3 |
| Hold BTC only (reference; ineligible, no trades) | 1.000000 | 0.00% | 1.000000 | 0 |
| Kit momentum baseline, practice window | 0.787967 | 21.20% | 0.620892 | 440 |

Across the 650 fresh holdout windows the previous version scored a median of 0.9976 (10th percentile
0.9538, worst 0.8936, 8.8% of windows below 0.95, 15.5% above 1.03); this version scores a median
of **0.9978** (10th percentile **0.9603**, worst **0.9168**, only **6.0%** below 0.95, **19.4%**
above 1.03 and 12.5% above 1.05). Across all 1,137 unseen windows: median 0.9977 vs 0.9975, 10th
percentile 0.9609 vs 0.9584, worst 0.9168 vs 0.8923, 5.6% vs 8.4% below 0.95, 19.3% vs 15.3% above
1.03. The median window is a near-flat chop market where both bots mostly sit in BTC, so the gains
show where they matter for placement: a thinner left tail and materially more windows in genuine
trend capture, bought with a slightly higher median drawdown (1.21% vs 0.98%) that the score's own
drawdown multiplier already prices in. Determinism: two `grade-local` executions reproduced byte
for byte. The bot is pure standard-library Python with no randomness, clock, or network use, and
answers malformed lines with a hold so it can never fall out of lockstep with the replay.

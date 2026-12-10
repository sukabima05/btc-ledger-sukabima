# Strategy — extreme-tail capture: step-24 breakout entry, single-asset concentration, gain-widening trail

## What the score rewards, and what only three places pay for

The score is **final BTC × (1 − worst drawdown)**. Only three entries take a prize, so a
score below the paid places is worth the same as a mediocre one. This version therefore
maximises the **extreme upper tail** — the share of windows scoring above 1.20 and 1.30 —
and deliberately accepts a fatter left tail in exchange, while keeping the share of
windows below 0.90 (near-ruin for placement purposes) in single digits and guaranteeing at
least one filled trade. Two facts shape the design:

1. The windows that win prizes are the ones where a trend runs for days and is captured
   early at full size. On synthetic strong-trend windows the previous version captured a
   median of about 72% of the best asset's buy-and-hold excess; entering from step 24
   instead of step 48 and concentrating in one asset raises the share of windows above
   1.30 from 11.7% to 16.7% on those windows.
2. Drawdown is taxed twice — it lowers the final balance *and* the multiplier — so losers
   still have to be cut, but a winner that is shaken out by an ordinary pullback cannot
   reach 1.30. The trailing stop therefore starts tight (2%) and widens in proportion to
   the gain (up to 15%), so a large trend is given room proportional to what it has
   already proven, while the score's own drawdown multiplier prices the give-back.

## How it decides

The bot holds **at most one position** (ETH, SOL, RAY quoted in BTC), always the strongest
asset by momentum, at **100% of holdings**, and mirrors the harness's exact integer
accounting for its own balance and positions, applying each order's fill at the next
candle's open.

**Early entry (steps 24–47).** Before 48 candles of history exist, the bot buys the
strongest asset by 6-hour momentum when that momentum is at least **+1.2% (ETH), +2.2%
(SOL), +4.2% (RAY)**, 4-hour momentum is positive, the 6-hour efficiency ratio is at least
0.35, and the close is within 0.3% of the prior 24-candle high. A trend that starts with
the window is therefore held from hour 6, not hour 12.

**Regular entry.** 6-hour momentum at least **+1.2% (ETH), +2.3% (SOL), +4.2% (RAY)**;
4-hour momentum at least +0.3%; close above the 48-candle EMA; close within 0.3% of the
prior 48-candle high; the 4-hour move at least 0.5× its own recent volatility; and the
12-hour efficiency ratio at least 0.25. A second path buys **pullbacks inside an
established uptrend**: 24-hour momentum at least +5%, price at least 2% below its
48-candle high but still above the EMA, with 4-hour momentum no longer falling. Entries
are allowed until step 280 of 288, at most 3 completed round trips.

**Exit.** A **2% hard stop** below the entry fill cuts losers. Winners ride a trailing
stop with a 2% floor (scaled by the asset's 12-hour volatility) that **widens by half the
current gain, up to 15%** — a position up 20% tolerates a 12% pullback, one up 2%
tolerates 3%. Momentum exits (24-hour below −2%, 12-hour below −3%, after a 24-step
minimum hold) and a 24-hour time stop for positions that have not gained 1% catch
decisive reversals. An **equity guard** exits and pauses 16 hours if equity falls 6%
below its peak; everything is flat by step 284.

**Trade bar:** if nothing has traded by step 284 the bot makes one minimal 20% buy
(preferring an asset with non-negative 4-hour momentum, unconditionally from step 286)
and exits it immediately — about one step of exposure, ~0.12% in fees.

## Development and backtest

Built against the kit's practice window (1–4 Dec 2026, 288 steps) with an exact-integer
replica of the harness market model (verified to reproduce `grade-local` to the pBTC, and
the shipped bot verified decision-for-decision against the replica on practice, bootstrap
and synthetic windows, including the step-24 early entry). Parameters were chosen by
coordinate ascent and random perturbation on an extreme-tail objective (rewarding
P(score>1.30), P(score>1.20), P(score>1.10) and the 95th/99th percentiles, with a penalty
only once P(score<0.90) exceeds 2%) over 487 training windows (circular block bootstraps
of the practice returns at block sizes 16/32/96, including mirrored versions, plus
synthetic up/down/sideways/whipsaw/jump/V-shaped regimes) and 120 strong-trend and
regime-switching windows. The final choice was confirmed on **two fresh 701-window
holdouts** (new seeds throughout: block bootstraps at 16/32/96/144 including mirrored,
the same six synthetic regimes at 0.7–1.7× volatilities, strong-trend and
regime-switching windows, and a time-reversed practice window) that played no part in the
search; 240 random multi-key perturbations around the final choice did not improve it.

Results (score = final BTC × (1 − worst drawdown), start 1 BTC):

| Run | Final BTC | Worst drawdown | Score | Trades |
|---|---|---|---|---|
| This bot, practice window (official `grade-local`, twice identical) | 1.049672 | 1.81% | **1.030671** | 3 |
| Previous version, practice window | 1.049672 | 1.81% | 1.030671 | 3 |
| This bot, reversed-window stress test | 0.998929 | 0.11% | 0.997859 | 2 |
| Hold BTC only (reference; ineligible, no trades) | 1.000000 | 0.00% | 1.000000 | 0 |
| Kit momentum baseline, practice window | 0.787967 | 21.20% | 0.620892 | 440 |

On the two fresh 701-window holdouts (previous version → this version): windows above
1.10: 11.3% → **12.4%** and 9.0% → **10.3%**; above 1.20: 3.3% → **4.4%** and 2.9% →
**3.7%**; above 1.30: 1.4% → **1.6%** and 1.9% → 1.9%; above 1.40: 0.4% → **1.3%** and
0.4% → **1.0%**; 95th percentile 1.164 → **1.190** and 1.125 → **1.148**; 99th
percentile 1.354 → **1.443** and 1.324 → **1.384**; best window 1.526 → **1.590** and
1.535 → **1.614**. The price, paid deliberately because only three places are rewarded:
windows below 0.95 rise from 8.1% → 17.0% and 9.8% → 19.8%, while windows below 0.90 stay
at 4.6% and 6.0% and the median window is essentially unchanged (0.998 → 0.998 and
0.998 → 0.997). On the 120 strong-trend training windows the same trade is clearer:
above 1.20 in 31.7% vs 26.7% of windows, above 1.30 in 16.7% vs 11.7%, above 1.40 in
7.5% vs 5.8%. Determinism: two `grade-local` executions reproduced byte for byte (and
each run's internal regrade matched). The bot is pure standard-library Python with no
randomness, clock, or network use, and answers malformed lines with a hold so it can
never fall out of lockstep with the replay.

# Strategy — upper-tail trend capture: full-size entries, staged pyramids, widening volatility trail

## What the score rewards, and what only three places pay for

The score is **final BTC × (1 − worst drawdown)**. Only three entries take a prize, so this
version is built for the **upper tail** of that score, not for a safe median: it accepts a
slightly higher chance of a mediocre window in exchange for materially more windows above
1.10 and 1.20, while keeping the share of windows below 0.95 under a hard budget. Two facts
shape the design:

1. Drawdown is taxed twice — it lowers the final balance *and* the multiplier — so losers
   must be cut fast, but winners must not be shaken out by ordinary pullbacks, because the
   windows that win prizes are the ones where a trend runs for days.
2. Every round trip costs about 0.6% in fees, so entries need confirmation, yet a confirmed
   trend entered late at partial size captures only a fraction of the move. On our synthetic
   strong-trend windows the previous version captured a median of 66% of the best asset's
   buy-and-hold excess; this version captures about 72–75%.

## How it decides

The bot holds at most **two positions at once** (ETH, SOL, RAY quoted in BTC), only among the
**two strongest** by 12-hour momentum, and mirrors the harness's exact integer accounting for
its own balance and positions, applying each order's fill at the next candle's open.

**Entry** (per asset): 12-hour momentum against BTC at least **+2.6% (ETH), +3.9% (SOL),
+11.7% (RAY)**; 4-hour momentum at least +0.3%; close above the 48-candle EMA; close at or
near the prior 48-candle high (within 0.3%); the 4-hour move at least **0.5× its own recent
volatility** (a short-horizon z-score); and the **efficiency ratio ≥ 0.20** over 48 candles,
so the move is directional rather than a random walk that happened to end up. A second entry
path buys **pullbacks inside an established uptrend**: 24-hour momentum ≥ +5%, price at least
2% below its 48-candle high but still above the EMA, with 4-hour momentum no longer falling.
No entries after step 252 of 288, and at most 5 completed round trips.

**Sizing.** Size is volatility-targeted: 100% of holdings scaled by target volatility ÷
the asset's own 12-hour volatility, capped at 100% and floored at 20%, so quiet assets get
the full book and wild ones a smaller slice; while equity is ≥2% below its peak, new
entries shrink to 70% of normal size. In practice the first entry deploys most of the book
and a second concurrent trend takes what remains.

**Pyramiding.** Winners are added to in three stages — **+60% of holdings at +1.5%, +4% and
+8% gains** (each stage only while 12-hour momentum still confirms, and only with BTC
actually available), so a trend that keeps proving itself ends up carrying the full book.

**Exit.** Losers are cut by a **1.5% hard stop** below the entry fill. Once a position is up
**2%**, a breakeven lock exits it if it falls back to the entry price. Winners ride a
**volatility-scaled trailing stop** — at least 3%, widening with the asset's volatility and
with the size of the gain (up to 10%) — so a large trend is given room proportional to its
own noise, while momentum exits (24-hour below −2%, 12-hour below −3%, after a 24-step
minimum hold) and a 24-hour time stop for positions that have not gained 1% catch decisive
reversals. An **equity guard** exits everything and pauses 8 hours if equity falls 6% below
its peak; everything is flat by step 284.

**Trade bar:** if nothing has traded by step 284 the bot makes one minimal 20% buy
(preferring an asset with non-negative 4-hour momentum, unconditionally from step 286) and
exits it immediately — about one step of exposure, ~0.12% in fees.

## Development and backtest

Built against the kit's practice window (1–4 Dec 2026, 288 steps) with an exact-integer
replica of the harness market model (verified to reproduce `grade-local` to the pBTC, and
the shipped bot verified decision-for-decision against the replica on practice, bootstrap
and synthetic windows, including every mechanism above). Parameters were chosen by
coordinate ascent on an upper-tail objective (rewarding P(score>1.10), P(score>1.20), the
90th/95th percentiles, with a penalty once P(score<0.95) exceeds 8%) over 487 training
windows (circular block bootstraps of the practice returns at block sizes 16/32/96,
including mirrored versions, plus synthetic up/down/sideways/whipsaw/jump/V-shaped regimes)
and 120 strong-trend/regime-switching windows. The final choice was confirmed on a **fresh
701-window holdout** (new seeds throughout: block bootstraps at 16/32/96/144 including
mirrored, the same six synthetic regimes at 0.7–1.7× volatilities, strong-trend and
regime-switching windows, and a time-reversed practice window) that played no part in the
search. Perturbing any single key parameter by one step changes the combined objective by
at most ~0.01 — the choice sits in a flat region, not on a spike.

Results (score = final BTC × (1 − worst drawdown), start 1 BTC):

| Run | Final BTC | Worst drawdown | Score | Trades |
|---|---|---|---|---|
| This bot, practice window (official `grade-local`, twice identical) | 1.049672 | 1.81% | **1.030671** | 3 |
| Previous version, practice window | 1.044178 | 2.03% | 1.022970 | 4 |
| This bot, reversed-window stress test | 0.998929 | 0.11% | 0.997859 | 2 |
| Hold BTC only (reference; ineligible, no trades) | 1.000000 | 0.00% | 1.000000 | 0 |
| Kit momentum baseline, practice window | 0.787967 | 21.20% | 0.620892 | 440 |

On the 701 fresh holdout windows, previous version vs this version: median 0.9979 vs
**0.9980**; 10th percentile 0.9599 vs 0.9590; 90th percentile 1.0920 vs **1.1062**; 95th
percentile 1.1271 vs **1.1638**; windows above 1.03: 24.3% vs **28.4%**; above 1.10: 9.0%
vs **11.3%**; above 1.20: 2.9% vs **3.3%**; windows below 0.95: 5.8% vs 8.1% (the
deliberate price of the fatter right tail, kept inside a 10% budget); median drawdown 1.53%
in both. On the 120 strong-trend training windows the same trade is clearer: above 1.10 in
40.8% vs 36.7% of windows, above 1.20 in 26.7% vs 21.7%, 95th percentile 1.467 vs 1.346.
The median window is a near-flat chop market where both bots mostly sit in BTC, so the
gains show where they matter for placement: more windows in genuine trend capture, bought
with a thinner-but-budgeted left tail that the score's own drawdown multiplier already
prices in. Determinism: two `grade-local` executions reproduced byte for byte (and each
run's internal regrade matched). The bot is pure standard-library Python with no randomness,
clock, or network use, and answers malformed lines with a hold so it can never fall out of
lockstep with the replay.

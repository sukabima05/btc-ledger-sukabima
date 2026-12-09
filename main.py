# BTC Ledger entry: drawdown-aware trend-ride basket (agent-fun/btc-ledger/v1 line protocol).
#
# Idea: the score is final BTC x (1 - worst drawdown), so the bot's first job is to not give BTC back.
# It sits in BTC most of the time and only rotates into ETH/SOL/RAY when an asset shows a sustained
# 12-hour uptrend against BTC, holds through ordinary pullbacks, and leaves only on a decisive trend
# break, a 5% trailing stop, or an equity drawdown guard. At most two positions, 50% of holdings
# each (reduced when the BTC balance cannot fund the full size), few round trips, no churn: every
# round trip costs about 0.6% in fees, so trades must be rare and deliberate.
#
# The bot mirrors the harness's exact integer accounting (pBTC, floor divisions, 0.3% fee) for its own
# BTC balance and positions, applying each pending order's fill at the open of the asset's next candle
# when that line arrives, and clearing orders the replay must have rejected (no candle next step, or
# no position appeared). Decisions are a pure function of the lines read: no randomness, no clock, no
# network, standard library only, so two runs on the same candles answer identically.
#
# Protocol: one JSON candle line in ({"asset","t","open","high","low","close","volume"}, prices as
# decimal integer strings in pBTC per unit), exactly one decision line out
# ({"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}, N a whole 20..100),
# flushed before the next line is read; read until end of input, then exit.

import json
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
TOTAL_STEPS = 288  # the final replays 288 fifteen-minute steps (competition rules)

# Strategy parameters (tuned on the kit practice window, chosen in a flat region; see STRATEGY.md).
ENTRY48 = 0.006        # 12h momentum vs BTC needed to enter
RAY_MULT = 1.5         # RAY is the thinnest, choppiest pool: demand half again as much momentum
SIZE = 50              # percent of total holdings per entry
MAX_POSITIONS = 2
TRAIL = 0.05           # trailing stop from the highest close since entry
EXIT96 = -0.02         # leave when 24h momentum is decisively negative
EXIT48 = -0.035        # leave when 12h momentum collapses
MIN_HOLD = 24          # steps (6h) before momentum exits may fire
COOLDOWN = 24          # steps before the same asset may re-enter
MAX_TRIPS = 8          # completed round trips cap
EQ_STOP = 0.06         # equity drawdown guard: exit everything at 6% below the equity peak
EQ_PAUSE = 64          # steps paused after the guard fires
LAST_ENTRY_STEP = 264  # no new entries in the last 6 hours
FORCE_EXIT_STEP = 284  # be back in BTC before the window ends
FALLBACK_STEP = 240    # if nothing ever traded, one small trade so the entry can place

ASSETS = ("ETH", "SOL", "RAY")
HOLD = {"action": "hold"}


def _mom(closes, n):
    if len(closes) <= n:
        return None
    return closes[-1] / closes[-1 - n] - 1.0


def _ema(closes, n):
    if len(closes) < n:
        return None
    k = 2.0 / (n + 1)
    e = sum(closes[:n]) / n
    for c in closes[n:]:
        e = c * k + e * (1.0 - k)
    return e


def _value(qty, price):
    return qty * price // PBTC


def _after_fee(x):
    return x * 9970 // 10000


class Bot:
    def __init__(self):
        self.closes = {a: [] for a in ASSETS}
        self.latest_close = {}
        self.btc = PBTC
        self.pos = {a: 0 for a in ASSETS}
        # pending orders: asset -> (side, amount, decided_t); amount is spend (buy) or qty (sell)
        self.pending = {}
        self.step = -1
        self.last_t = None
        self.peak = {}
        self.entry_step = {}
        self.cooldown_until = {}
        self.round_trips = 0
        self.trades = 0
        self.fallback_done = False
        self.eq_peak = PBTC
        self.paused_until = -1

    def _equity(self):
        e = self.btc
        for a in ASSETS:
            if a in self.latest_close and self.pos[a]:
                e += _value(self.pos[a], self.latest_close[a])
        return e

    def _apply_fill(self, asset, t, open_):
        """Apply or clear the pending order for this asset now that its new line is in."""
        p = self.pending.pop(asset, None)
        if p is None:
            return
        side, amount, decided_t = p
        if t != decided_t + STEP_MS:
            return  # no candle at the next step: the replay rejected it
        if side == "buy":
            qty = _after_fee(amount) * PBTC // open_
            if qty == 0 or amount > self.btc:
                return
            self.btc -= amount
            self.pos[asset] += qty
            self.trades += 1
            if asset not in self.entry_step:
                self.entry_step[asset] = self.step
                self.peak[asset] = self.latest_close.get(asset, open_)
        else:
            qty = min(amount, self.pos[asset])
            if qty == 0:
                return
            self.pos[asset] -= qty
            self.btc += _after_fee(_value(qty, open_))
            self.trades += 1
            if self.pos[asset] == 0:
                self.round_trips += 1
                self.cooldown_until[asset] = self.step + COOLDOWN
                self.entry_step.pop(asset, None)
                self.peak.pop(asset, None)

    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        open_s, close_s = c.get("open"), c.get("close")
        if asset not in ASSETS or type(t) is not int:
            return HOLD
        if not (isinstance(open_s, str) and open_s.isascii() and open_s.isdigit()
                and isinstance(close_s, str) and close_s.isascii() and close_s.isdigit()):
            return HOLD
        if len(open_s) > 20 or len(close_s) > 20:
            return HOLD
        open_, close = int(open_s), int(close_s)
        if open_ <= 0 or close <= 0:
            return HOLD

        if t != self.last_t:
            self.step += 1
            self.last_t = t
        si = self.step

        self._apply_fill(asset, t, open_)
        self.latest_close[asset] = close
        self.closes[asset].append(close)
        closes = self.closes[asset]

        equity = self._equity()
        if equity > self.eq_peak:
            self.eq_peak = equity
        eq_dd = 1.0 - equity / self.eq_peak

        if self.pos[asset] > 0:
            if close > self.peak.get(asset, close):
                self.peak[asset] = close
            held = si - self.entry_step.get(asset, si)
            m96 = _mom(closes, 96)
            m48 = _mom(closes, 48)
            trail = close / self.peak[asset] - 1.0
            exit_now = (
                trail <= -TRAIL
                or (m96 is not None and m96 < EXIT96 and held >= MIN_HOLD)
                or (m48 is not None and m48 < EXIT48 and held >= MIN_HOLD)
                or si >= FORCE_EXIT_STEP
                or eq_dd >= EQ_STOP
            )
            if exit_now and asset not in self.pending:
                want = equity  # sell 100: the whole position
                qty = want * PBTC // close
                qty = min(qty, self.pos[asset])
                if qty > 0:
                    self.pending[asset] = ("sell", qty, t)
                    if eq_dd >= EQ_STOP:
                        self.paused_until = si + EQ_PAUSE
                    return {"action": "sell", "pct": 100}
            return HOLD

        if asset in self.pending:
            return HOLD
        held_count = sum(1 for a in ASSETS if self.pos[a] > 0) + len(self.pending)
        if held_count >= MAX_POSITIONS:
            return HOLD
        if si < self.cooldown_until.get(asset, -1) or si < self.paused_until:
            return HOLD
        if self.round_trips >= MAX_TRIPS:
            return HOLD

        if si > LAST_ENTRY_STEP:
            if not self.fallback_done and self.trades == 0 and si >= FALLBACK_STEP:
                m = _mom(closes, 16)
                if m is not None and m > -0.002:
                    self.fallback_done = True
                    spend = equity * 20 // 100
                    if 0 < spend <= self.btc:
                        self.pending[asset] = ("buy", spend, t)
                        return {"action": "buy", "pct": 20}
            return HOLD

        m48 = _mom(closes, 48)
        m16 = _mom(closes, 16)
        ema48 = _ema(closes, 48)
        if m48 is None or m16 is None or ema48 is None:
            return HOLD
        thresh = ENTRY48 * (RAY_MULT if asset == "RAY" else 1.0)
        if m48 >= thresh and m16 > 0 and close > ema48:
            pct = SIZE
            spend = equity * pct // 100
            if spend > self.btc:
                pct = self.btc * 100 // equity
                if pct < 20:
                    return HOLD
                spend = equity * pct // 100
            if spend <= 0:
                return HOLD
            self.pending[asset] = ("buy", spend, t)
            return {"action": "buy", "pct": pct}
        return HOLD


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()

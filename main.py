# BTC Ledger entry: aggressive trend-capture rotation (agent-fun/btc-ledger/v1 line protocol).
#
# Idea: only three places pay, so this bot is built for the extreme upper tail, not the median:
# a score below the paid places is worth the same as a mediocre one, so it trades a fatter left
# tail for materially more windows above 1.20 and 1.30. It can enter as early as step 24 on a
# 6-hour momentum breakout of the strongest asset, then on 6-hour momentum confirmed by trend
# efficiency, a short-horizon volatility-normalised strength gate, a near-breakout close, or a
# pullback inside an established uptrend. It concentrates the whole book in the single strongest
# asset at 100% size, and lets winners breathe with a trailing stop that widens as the gain
# grows, while a hard stop, momentum exits, a time stop and an equity guard cut losers before
# they can tax the score's drawdown multiplier too heavily. The score is final BTC x (1 - worst
# drawdown), so drawdown is taxed twice — losers are cut, winners are given room, and the equity
# guard caps the damage. In chop with no confirmed trend the bot mostly sits in BTC; a late
# minimal trade (20%, about one step of exposure) guarantees the entry qualifies even if no
# trend ever fired.
#
# The bot mirrors the harness's exact integer accounting (pBTC, floor divisions, 0.3% fee) for
# its own BTC balance and positions, applying each pending order's fill at the open of the
# asset's next candle when that line arrives, and clearing orders the replay must have rejected.
# Decisions are a pure function of the lines read: no randomness, no clock, no network, standard
# library only, so two runs on the same candles answer identically.
#
# Protocol: one JSON candle line in ({"asset","t","open","high","low","close","volume"}, prices
# as decimal integer strings in pBTC per unit), exactly one decision line out
# ({"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}, N a whole 20..100),
# flushed before the next line is read; read until end of input, then exit.

import json
import math
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
TOTAL_STEPS = 288

# Strategy parameters (chosen for upper-tail capture across bootstrap/synthetic unseen windows; see STRATEGY.md).
ENTRY48 = 0.012
ENTRY_N = 24
ENTRY96 = 0
RAY_MULT = 1.5
ETH_TH = 0.012
SOL_TH = 0.0228
RAY_TH = 0.0415
Z_MIN = 0.0
Z16_MIN = 0.5
ER_MIN = 0.25
ER_N = 48
ER_SIZE = 100
M16_MIN = 0.003
EMA_SLOPE = 0
BREAKOUT_LB = 48
BREAKOUT_TOL = 0.003
VOLR_MIN = 0.0
DIP96 = 0.05
DIP_PULL = 0.02
RS_TOP = 1
SIZE = 100
SIZE_MAX = 100
STR_K = 40.0
VOL_SIZE = 0
TARGET_VOL = 0.0035
DD_SIZE = 0.0
DD_SIZE_F = 0.5
PROBE_PCT = 0
PROBE_F = 0.5
PROBE_ER = 0.0
MAX_POSITIONS = 1
TRAIL = 0.02
TRAIL_WIDEN_K = 0.5
TRAIL_MAX = 0.15
VOL_TRAIL_K = 0.8
VOL_TRAIL_MIN = 0.02
TRAIL_TIGHTEN_GAIN = 0.0
TRAIL2 = 0.025
HARD_STOP = 0.02
BE_GAIN = 0.0
BE_LOCK = 0.005
EXIT96 = -0.02
EXIT48 = -0.03
EXIT16 = -1.0
EXIT24 = -1.0
LOSS_CD = 0
EMA_EXIT = 0.0
MIN_HOLD = 24
TIME_STOP = 96
TIME_GAIN = 0.01
TRIM_GAIN = 0.0
PYRAMID = 1
PYR_SIZE = 34
PYR_GAIN = 0.015
PYR2 = 1
PYR_GAIN2 = 0.04
PYR3 = 1
PYR_GAIN3 = 0.08
ROTATE_GAP = 0.0
ROTATE_MULT = 1.3
ROTATE_MAXGAIN = 0.04
ADD_CONFIRM = 0
ADD_PCT = 60
REENTRY = 0
REENTRY_GAP = 48
REENTRY_MULT = 0.8
REENTRY_PCT = 0
ADD_HIGH_PCT = 0
ADD_HIGH_LB = 48
ADD_HIGH_COOL = 24
SCOUT_PCT = 0
SCOUT_ER = 0.35
SCOUT_Z16 = 1.0
EARLY_PCT = 100
EARLY_ER = 0.35
EARLY_ETH = 0.012
EARLY_SOL = 0.022
EARLY_RAY = 0.042
COOLDOWN = 0
MAX_TRIPS = 3
EQ_STOP = 0.06
EQ_PAUSE = 64
LAST_ENTRY_STEP = 280
FORCE_EXIT_STEP = 284
FALLBACK_LATE = 1
FALLBACK_STEP = 240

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


def _ema_slope(closes):
    if len(closes) < 60:
        return None
    k = 2.0 / 49
    e = sum(closes[:48]) / 48
    vals = [None] * 48 + [e]
    for c in closes[48:]:
        e = c * k + e * (1.0 - k)
        vals.append(e)
    if vals[-1] is None or vals[-13] is None:
        return None
    return vals[-1] / vals[-13] - 1.0


def _er(closes, n):
    if len(closes) <= n:
        return None
    denom = 0
    for j in range(len(closes) - n, len(closes)):
        denom += abs(closes[j] - closes[j - 1])
    if denom == 0:
        return 0.0
    return abs(closes[-1] - closes[-1 - n]) / denom


def _vol(closes, n):
    if len(closes) < n + 1:
        return None
    rets = [math.log(closes[j] / closes[j - 1]) for j in range(len(closes) - n, len(closes))]
    mu = sum(rets) / len(rets)
    return math.sqrt(sum((x - mu) ** 2 for x in rets) / len(rets))


def _phigh(closes, lb):
    if len(closes) <= lb:
        return None
    return max(closes[-1 - lb:-1])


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
        self.pending = {}
        self.step = -1
        self.last_t = None
        self.peak = {}
        self.entry_step = {}
        self.entry_price = {}
        self.cooldown_until = {}
        self.round_trips = 0
        self.trades = 0
        self.eq_peak = PBTC
        self.paused_until = -1
        self.trimmed = set()
        self.pyramided = set()
        self.pyramided2 = set()
        self.pyramided3 = set()
        self.be_on = set()
        self.probed = set()
        self.added = set()
        self.last_exit_step = {}
        self.last_exit_profit = {}
        self.last_add_high = {}
        self.fallback_done = False

    def _equity(self):
        e = self.btc
        for a in ASSETS:
            if a in self.latest_close and self.pos[a]:
                e += _value(self.pos[a], self.latest_close[a])
        return e

    def _clear_pos_state(self, asset):
        self.entry_step.pop(asset, None)
        self.peak.pop(asset, None)
        self.entry_price.pop(asset, None)
        self.trimmed.discard(asset)
        self.pyramided.discard(asset)
        self.pyramided2.discard(asset)
        self.pyramided3.discard(asset)
        self.be_on.discard(asset)
        self.probed.discard(asset)
        self.added.discard(asset)

    def _apply_fill(self, asset, t, open_):
        p = self.pending.pop(asset, None)
        if p is None:
            return
        side, amount, decided_t = p
        if t != decided_t + STEP_MS:
            self.probed.discard(asset)
            self.added.discard(asset)
            return
        if side == "buy":
            qty = _after_fee(amount) * PBTC // open_
            if qty == 0 or amount > self.btc:
                self.probed.discard(asset)
                self.added.discard(asset)
                return
            self.btc -= amount
            self.pos[asset] += qty
            self.trades += 1
            if asset not in self.entry_step:
                self.entry_step[asset] = self.step
                self.peak[asset] = self.latest_close.get(asset, open_)
                self.entry_price[asset] = open_
                self.trimmed.discard(asset)
                self.pyramided.discard(asset)
                self.pyramided2.discard(asset)
                self.pyramided3.discard(asset)
                self.be_on.discard(asset)
        else:
            qty = min(amount, self.pos[asset])
            if qty == 0:
                return
            self.pos[asset] -= qty
            self.btc += _after_fee(_value(qty, open_))
            self.trades += 1
            if self.pos[asset] == 0:
                self.round_trips += 1
                cd = COOLDOWN
                if LOSS_CD > cd and not self.last_exit_profit.get(asset, True):
                    cd = LOSS_CD
                self.cooldown_until[asset] = self.step + cd
                self._clear_pos_state(asset)

    def _thresh(self, asset):
        per = {"ETH": ETH_TH, "SOL": SOL_TH, "RAY": RAY_TH}[asset]
        return per if per > 0 else ENTRY48 * (RAY_MULT if asset == "RAY" else 1.0)

    def _z48(self, closes, m48):
        v = _vol(closes, 48)
        if not v or m48 is None:
            return None
        return m48 / (v * (48 ** 0.5))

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
            m16x = _mom(closes, 16)
            m24x = _mom(closes, 24)
            trail = close / self.peak[asset] - 1.0
            trail_lim = TRAIL
            v48 = _vol(closes, 48)
            if VOL_TRAIL_K > 0 and v48:
                trail_lim = max(VOL_TRAIL_MIN, VOL_TRAIL_K * v48 * (48 ** 0.5))
            ep = self.entry_price.get(asset)
            if TRAIL_WIDEN_K > 0 and ep is not None:
                gain_now = close / ep - 1.0
                if gain_now > 0:
                    trail_lim = min(TRAIL_MAX, trail_lim + TRAIL_WIDEN_K * gain_now)
            if TRAIL_TIGHTEN_GAIN > 0 and ep is not None and close >= ep * (1 + TRAIL_TIGHTEN_GAIN):
                trail_lim = min(trail_lim, TRAIL2)
            if BE_GAIN > 0 and ep is not None and close >= ep * (1 + BE_GAIN):
                self.be_on.add(asset)
            be_hit = (BE_GAIN > 0 and asset in self.be_on and ep is not None
                      and close < ep * (1 + BE_LOCK))
            ema_now = _ema(closes, 48)
            ema_hit = (EMA_EXIT > 0 and ema_now is not None
                       and close < ema_now * (1 - EMA_EXIT) and held >= MIN_HOLD)
            rotate_hit = False
            if ROTATE_GAP > 0 and ep is not None and (close / ep - 1.0) < ROTATE_MAXGAIN and m48 is not None:
                for b in ASSETS:
                    if b == asset or self.pos[b] > 0 or b in self.pending:
                        continue
                    cb = self.closes[b]
                    if len(cb) <= 48:
                        continue
                    mb = cb[-1] / cb[-1 - 48] - 1.0
                    if mb >= self._thresh(b) * ROTATE_MULT and mb - m48 >= ROTATE_GAP:
                        rotate_hit = True
                        break
            exit_now = (
                (HARD_STOP > 0 and ep is not None and close < ep * (1 - HARD_STOP))
                or be_hit
                or ema_hit
                or rotate_hit
                or trail <= -trail_lim
                or (m96 is not None and m96 < EXIT96 and held >= MIN_HOLD)
                or (m48 is not None and m48 < EXIT48 and held >= MIN_HOLD)
                or (EXIT16 > -1.0 and m16x is not None and m16x < EXIT16 and held >= MIN_HOLD)
                or (EXIT24 > -1.0 and m24x is not None and m24x < EXIT24 and held >= MIN_HOLD)
                or (TIME_STOP > 0 and held >= TIME_STOP and ep is not None and close < ep * (1 + TIME_GAIN))
                or si >= FORCE_EXIT_STEP
                or eq_dd >= EQ_STOP
            )
            if exit_now and asset not in self.pending:
                qty = min(equity * PBTC // close, self.pos[asset])
                if qty > 0:
                    self.pending[asset] = ("sell", qty, t)
                    self.last_exit_step[asset] = si
                    self.last_exit_profit[asset] = bool(ep is not None and close >= ep)
                    if eq_dd >= EQ_STOP:
                        self.paused_until = si + EQ_PAUSE
                    return {"action": "sell", "pct": 100}
            if (TRIM_GAIN > 0 and asset not in self.trimmed and asset not in self.pending
                    and ep is not None and close >= ep * (1 + TRIM_GAIN)):
                pos_val = _value(self.pos[asset], close)
                pct = int(round(50 * pos_val / equity))
                if pct >= 20:
                    pct = min(pct, 100)
                    want = equity * pct // 100
                    qty = min(want * PBTC // close, self.pos[asset])
                    if qty > 0:
                        self.pending[asset] = ("sell", qty, t)
                        self.trimmed.add(asset)
                        return {"action": "sell", "pct": pct}
            if (ADD_HIGH_PCT > 0 and asset not in self.pending and ep is not None and close > ep
                    and si - self.last_add_high.get(asset, -10**9) >= ADD_HIGH_COOL):
                ph_h = _phigh(closes, ADD_HIGH_LB)
                if ph_h is not None and close >= ph_h and m48 is not None and m48 >= self._thresh(asset) * 0.8:
                    pct = ADD_HIGH_PCT
                    spend = equity * pct // 100
                    if spend > self.btc:
                        pct = self.btc * 100 // equity
                        spend = equity * pct // 100
                    if pct >= 20 and spend > 0:
                        self.pending[asset] = ("buy", spend, t)
                        self.last_add_high[asset] = si
                        return {"action": "buy", "pct": pct}
            if (ADD_CONFIRM and asset in self.probed and asset not in self.added
                    and asset not in self.pending):
                thr_c = self._thresh(asset)
                ema_c = _ema(closes, 48)
                zc = self._z48(closes, m48)
                erc = _er(closes, ER_N)
                if (m48 is not None and m48 >= thr_c and ema_c is not None and close > ema_c
                        and (Z_MIN <= 0 or (zc is not None and zc >= Z_MIN))
                        and (ER_MIN <= 0 or (erc is not None and erc >= ER_MIN))):
                    pct = ADD_PCT
                    spend = equity * pct // 100
                    if spend > self.btc:
                        pct = self.btc * 100 // equity
                        spend = equity * pct // 100
                    if pct >= 20 and spend > 0:
                        self.pending[asset] = ("buy", spend, t)
                        self.added.add(asset)
                        return {"action": "buy", "pct": pct}
            pyr_stage = 0
            if asset in self.pyramided:
                pyr_stage = 1
            if asset in self.pyramided2:
                pyr_stage = 2
            if asset in self.pyramided3:
                pyr_stage = 3
            if pyr_stage == 0:
                pyr_gain_needed = PYR_GAIN
            elif pyr_stage == 1:
                pyr_gain_needed = PYR_GAIN2 if PYR2 else None
            elif pyr_stage == 2:
                pyr_gain_needed = PYR_GAIN3 if PYR3 else None
            else:
                pyr_gain_needed = None
            if (PYRAMID and pyr_gain_needed is not None and asset not in self.pending
                    and ep is not None and close >= ep * (1 + pyr_gain_needed)):
                thresh = ENTRY48 * (RAY_MULT if asset == "RAY" else 1.0)
                if m48 is not None and m48 >= thresh:
                    pct = PYR_SIZE
                    spend = equity * pct // 100
                    if spend > self.btc:
                        pct = self.btc * 100 // equity
                        spend = equity * pct // 100
                    if pct >= 20 and spend > 0:
                        self.pending[asset] = ("buy", spend, t)
                        if pyr_stage == 0:
                            self.pyramided.add(asset)
                        elif pyr_stage == 1:
                            self.pyramided2.add(asset)
                        else:
                            self.pyramided3.add(asset)
                        return {"action": "buy", "pct": pct}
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

        if FALLBACK_LATE and self.trades == 0 and not self.pending and si >= 284:
            m = _mom(closes, 16)
            if si >= 286 or (m is not None and m > -0.002):
                spend = equity * 20 // 100
                if 0 < spend <= self.btc:
                    self.pending[asset] = ("buy", spend, t)
                    return {"action": "buy", "pct": 20}
            return HOLD

        if si > LAST_ENTRY_STEP:
            if not FALLBACK_LATE and not self.fallback_done and self.trades == 0 and si >= FALLBACK_STEP:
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
        if m48 is None and EARLY_PCT > 0 and si >= 24:
            m24e = _mom(closes, 24)
            ere = _er(closes, 24)
            phe = _phigh(closes, 24)
            ethr = {"ETH": EARLY_ETH, "SOL": EARLY_SOL, "RAY": EARLY_RAY}[asset]
            if (m24e is not None and m24e >= ethr and m16 is not None and m16 > 0
                    and ere is not None and ere >= EARLY_ER
                    and phe is not None and close >= phe * (1 - 0.003)):
                top = True
                for b in ASSETS:
                    if b == asset:
                        continue
                    cb = self.closes[b]
                    if len(cb) <= 24:
                        continue
                    mb = cb[-1] / cb[-1 - 24] - 1.0
                    if mb > m24e:
                        top = False
                        break
                if top:
                    pct = EARLY_PCT
                    spend = equity * pct // 100
                    if spend > self.btc:
                        pct = self.btc * 100 // equity
                        spend = equity * pct // 100
                    if pct >= 20 and spend > 0:
                        self.pending[asset] = ("buy", spend, t)
                        return {"action": "buy", "pct": pct}
            return HOLD
        if m48 is None or m16 is None or ema48 is None:
            return HOLD
        m_entry = _mom(closes, ENTRY_N)
        if m_entry is None:
            return HOLD
        thresh = self._thresh(asset)
        probe = False
        scout = False
        enter = m_entry >= thresh and m16 > M16_MIN and close > ema48
        if not enter and PROBE_PCT > 0 and m_entry >= thresh * PROBE_F and m16 > M16_MIN and close > ema48:
            enter = True
            probe = True
        if not enter and SCOUT_PCT > 0 and m48 > 0 and close > ema48 and m_entry >= thresh * 0.4:
            er24 = _er(closes, 24)
            v48s = _vol(closes, 48)
            z16s = (m16 / (v48s * 4.0)) if v48s else None
            if er24 is not None and er24 >= SCOUT_ER and z16s is not None and z16s >= SCOUT_Z16:
                enter = True
                probe = True
                scout = True
        reentry = False
        if not enter and REENTRY and self.last_exit_profit.get(asset) and si - self.last_exit_step.get(asset, -10**9) <= REENTRY_GAP:
            ph24 = _phigh(closes, 24)
            if (m48 >= thresh * REENTRY_MULT and close > ema48 and m16 > 0
                    and ph24 is not None and close >= ph24 * (1 - 0.003)):
                enter = True
                reentry = True
        if enter and ENTRY96:
            m96 = _mom(closes, 96)
            enter = m96 is not None and m96 > 0
        if enter and EMA_SLOPE:
            es = _ema_slope(closes)
            enter = es is not None and es > 0
        if enter and Z_MIN > 0:
            z = self._z48(closes, m48)
            enter = z is not None and z >= Z_MIN
        if enter and Z16_MIN > 0:
            v48 = _vol(closes, 48)
            z16 = (m16 / (v48 * 4.0)) if v48 else None
            enter = z16 is not None and z16 >= Z16_MIN
        if enter and VOLR_MIN > 0:
            v48 = _vol(closes, 48)
            v144 = _vol(closes, 144)
            vr = (v48 / v144) if (v48 and v144) else None
            enter = vr is not None and vr >= VOLR_MIN
        if not enter and DIP96 > 0:
            m96d = _mom(closes, 96)
            ph = _phigh(closes, 48)
            if (m96d is not None and m96d >= DIP96 and m48 >= 0
                    and ph is not None and close <= ph * (1 - DIP_PULL) and close > ema48
                    and m16 > -0.005):
                if Z_MIN > 0:
                    zd = self._z48(closes, m48)
                    enter = zd is not None and zd >= Z_MIN * 0.7
                else:
                    enter = True
        if enter and RS_TOP > 0:
            ms = {}
            ok = True
            for b in ASSETS:
                cb = self.closes[b]
                if len(cb) <= 48:
                    ok = False
                    break
                ms[b] = cb[-1] / cb[-1 - 48] - 1.0
            if ok:
                rank = 1 + sum(1 for b in ASSETS if b != asset and ms[b] > ms[asset])
                enter = rank <= RS_TOP
        if enter and BREAKOUT_LB > 0:
            ph = _phigh(closes, BREAKOUT_LB)
            enter = ph is not None and close >= ph * (1 - BREAKOUT_TOL)
        if not enter:
            return HOLD
        er = _er(closes, ER_N)
        er_need = ER_MIN
        if probe and PROBE_ER > 0:
            er_need = PROBE_ER
        if scout:
            er_need = 0.0
        if reentry:
            er_need = ER_MIN * 0.8
        if er_need > 0 and (er is None or er < er_need):
            return HOLD
        if reentry:
            pct = REENTRY_PCT if REENTRY_PCT > 0 else SIZE
        elif scout:
            pct = SCOUT_PCT
        else:
            pct = PROBE_PCT if probe else SIZE
        if STR_K > 0 and not probe:
            z = self._z48(closes, m48)
            if z is not None:
                pct = int(round(pct + STR_K * max(0.0, z - Z_MIN)))
                pct = max(20, min(SIZE_MAX, pct))
        if ER_SIZE > 0 and er is not None:
            pct = int(round(pct + ER_SIZE * (er - ER_MIN)))
            pct = max(20, min(SIZE_MAX, pct))
        if VOL_SIZE:
            v48 = _vol(closes, 48)
            if v48:
                pct = int(round(SIZE * TARGET_VOL / v48))
                pct = max(20, min(SIZE_MAX, pct))
        if DD_SIZE > 0 and eq_dd >= DD_SIZE:
            pct = max(20, int(round(pct * DD_SIZE_F)))
        spend = equity * pct // 100
        if spend > self.btc:
            pct = self.btc * 100 // equity
            if pct < 20:
                return HOLD
            spend = equity * pct // 100
        if spend <= 0:
            return HOLD
        self.pending[asset] = ("buy", spend, t)
        if probe:
            self.probed.add(asset)
        return {"action": "buy", "pct": pct}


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

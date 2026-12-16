"""Base-layer control and supervisory policies.

A supervisory policy is called once per minute with the measured tags and
returns setpoints. Write your own APC / MPC / RL agent as a class with the
same `update(k, meas)` signature and pass it to `simulate()`.

Returned dict keys:
    mode         'weight'  -> base-layer PI manipulates feed to hold weight_sp
                 'feed'    -> feed_sp used directly (manual / APC direct)
    weight_sp    t
    feed_sp      t/h
    water_ratio  m3 water per t fresh feed
    speed_pct    % critical speed
"""
import math
import numpy as np


class PI:
    def __init__(self, kc, ti_min, lo, hi, rate_per_min=None):
        self.kc, self.ti, self.lo, self.hi, self.rate = kc, ti_min, lo, hi, rate_per_min
        self.i = 0.0
        self.out = lo

    def reset(self, out):
        self.out = out
        self.i = out

    def update(self, sp, pv, freeze=False):
        if pv is None or (isinstance(pv, float) and math.isnan(pv)) or freeze:
            return self.out                       # bad PV / freeze: hold output
        e = sp - pv
        self.i += self.kc * e / self.ti
        self.i = min(max(self.i, self.lo), self.hi)  # anti-windup
        u = min(max(self.kc * e + self.i, self.lo), self.hi)
        if self.rate is not None:
            u = min(max(u, self.out - self.rate), self.out + self.rate)
        self.out = u
        return u


def _ok(x):
    return x is not None and not (isinstance(x, float) and math.isnan(x))


# --------------------------------------------------------------------------
class OperatorPolicy:
    """Imitates a typical control-room operator running the SAG weight cascade.

    * picks a conservative weight setpoint each 12-h shift
    * cuts the setpoint when he sees power falling while weight rises (overload)
    * sometimes runs feed in manual for a few hours
    * nudges speed and water ratio per shift
    """
    def __init__(self, seed=1, weight_base=174.0, weight_spread=6.0, manual_prob=0.12):
        self.rng = np.random.default_rng(seed)
        self.base, self.spread, self.manual_prob = weight_base, weight_spread, manual_prob
        self.hist = []
        self.hold_until = -1
        self.penalty = 0.0
        self._new_shift(0, 330.0)

    def _new_shift(self, k, feed_now):
        r = self.rng
        self.weight_sp = self.base + r.uniform(-self.spread, self.spread)
        self.speed = float(np.clip(75 + r.normal(0, 1.5), 70, 80))
        self.ratio = float(np.clip(0.36 + r.normal(0, 0.02), 0.30, 0.42))
        self.manual_until = -1
        if r.random() < self.manual_prob:
            self.manual_until = k + int(r.uniform(60, 360))
            self.manual_feed = float(np.clip(feed_now if feed_now > 100 else 320, 250, 400))

    def update(self, k, m):
        if k % 720 == 0 and k > 0:
            self._new_shift(k, m.get("SAG01_FEED_TPH") or 0.0)
        w, pw = m.get("SAG01_WEIGHT_T"), m.get("SAG01_POWER_KW")
        self.hist.append((w, pw))
        if len(self.hist) > 20:
            self.hist.pop(0)
        # overload recognition: power down >80 kW and weight up >3 t over 15 min
        if k > self.hold_until and len(self.hist) >= 15:
            w0, p0 = self.hist[-15]
            if all(_ok(x) for x in (w, pw, w0, p0)) and pw > 1000:
                if (p0 - pw) > 80 and (w - w0) > 3:
                    self.penalty = 10.0
                    self.hold_until = k + 120
        if k > self.hold_until:
            self.penalty = max(0.0, self.penalty - 0.05)
        sp = dict(water_ratio=self.ratio, speed_pct=self.speed,
                  weight_sp=self.weight_sp - self.penalty)
        if k < self.manual_until:
            sp.update(mode="feed", feed_sp=self.manual_feed)
            # even in manual, operator cuts feed if weight is obviously high
            if _ok(w) and w > 195:
                self.manual_feed = max(220.0, self.manual_feed - 2.0)
        else:
            sp.update(mode="weight")
        sp["ctrl_mode"] = "MANUAL" if sp["mode"] == "feed" else "PID_WEIGHT"
        return sp


class FixedWeightPolicy:
    """Weight cascade at a fixed setpoint (e.g. an aggressive 192 t)."""
    def __init__(self, weight_sp=192.0, water_ratio=0.36, speed_pct=75.0):
        self.sp = dict(mode="weight", weight_sp=weight_sp, water_ratio=water_ratio,
                       speed_pct=speed_pct, ctrl_mode="PID_WEIGHT")

    def update(self, k, m):
        return dict(self.sp)


class StepTestPolicy:
    """Plant step-test campaign for model identification.

    Feed in manual; random steps (GBN-like) on feed, water ratio and speed,
    each held 20-60 min, with an operator safety override on high weight.
    """
    def __init__(self, seed=7, feed0=295.0, dfeed=30.0, ratio0=0.36, dratio=0.04,
                 speed0=75.0, dspeed=3.0):
        self.rng = np.random.default_rng(seed)
        self.c = dict(feed=feed0, ratio=ratio0, speed=speed0)
        self.d = dict(feed=dfeed, ratio=dratio, speed=dspeed)
        self.v = dict(self.c)
        self.next = dict(feed=0, ratio=0, speed=0)
        self.safety = 0.0

    def update(self, k, m):
        for key in self.v:
            if k >= self.next[key]:
                self.v[key] = self.c[key] + self.rng.choice([-1, 1]) * self.d[key]
                self.next[key] = k + int(self.rng.uniform(20, 60))
        w = m.get("SAG01_WEIGHT_T")
        if _ok(w) and w > 188:
            self.safety = min(150.0, self.safety + 5.0)
        elif _ok(w) and w < 178:
            self.safety = max(0.0, self.safety - 1.0)
        return dict(mode="feed", feed_sp=max(150.0, self.v["feed"] - self.safety),
                    water_ratio=self.v["ratio"], speed_pct=self.v["speed"],
                    ctrl_mode="STEP_TEST")


# --------------------------------------------------------------------------
class RuleBasedController:
    """Maximise feed subject to load, overload signature and grind (PSI P80)."""
    def __init__(self, feed0=330.0, w_max=186.0, p80_max=145.0):
        self.feed, self.w_max, self.p80_max = feed0, w_max, p80_max
        self.last = {}
        self.hist = []

    def update(self, k, m):
        for tag in ("SAG01_WEIGHT_T", "SAG01_POWER_KW", "CYC01_OF_P80_UM"):
            if _ok(m.get(tag)):
                self.last[tag] = m[tag]          # hold last good value
        w = self.last.get("SAG01_WEIGHT_T", 170.0)
        pw = self.last.get("SAG01_POWER_KW", 2400.0)
        p80 = self.last.get("CYC01_OF_P80_UM", 130.0)
        self.hist.append((w, pw)); self.hist = self.hist[-15:]
        w0, p0 = self.hist[0]
        overload_sig = (w - w0) > 2.5 and (p0 - pw) > 60      # weight up, power down

        running = m.get("SAG01_RUNNING", 1) and _ok(m.get("SAG01_FEED_TPH")) and m["SAG01_FEED_TPH"] > 50
        if overload_sig or w > self.w_max + 6:
            self.feed -= 6.0
        elif w > self.w_max:
            self.feed -= 2.0
        elif p80 > self.p80_max + 5:
            self.feed -= 2.0
        elif p80 > self.p80_max:
            self.feed -= 0.5
        elif running:
            self.feed += 0.8
        self.feed = min(max(self.feed, 180.0), 520.0)
        return dict(mode="feed", feed_sp=self.feed, water_ratio=0.36, speed_pct=75.0,
                    ctrl_mode="APC_RULES")

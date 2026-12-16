"""Disturbance and event schedules, generated up front on a 1-minute grid.

Everything here is 'what the world does to the plant' - ore properties,
equipment availability, stoppages - independent of the controller, so
different controllers can be compared on exactly the same disturbances.
"""
import numpy as np
from .params import ORE_TYPES

ORE_KEYS = list(ORE_TYPES)


def make_schedule(days, seed=0, planned_shutdown_day=None, trips_per_day=0.5,
                  crusher_outages_per_week=1.5, hangups_per_day=0.6,
                  ore_mix=(0.30, 0.40, 0.30)):
    rng = np.random.default_rng(seed)
    n = int(days * 24 * 60)
    t_min = np.arange(n)

    # ---- ore type campaigns (Markov, 4-36 h blocks) ------------------------
    ore_code = np.empty(n, dtype=object)
    i = 0
    cur = rng.choice(ORE_KEYS, p=ore_mix)
    while i < n:
        dur = int(rng.uniform(4, 36) * 60)
        ore_code[i:i + dur] = cur
        i += dur
        nxt = rng.choice(ORE_KEYS, p=ore_mix)
        cur = nxt if nxt != cur else rng.choice([k for k in ORE_KEYS if k != cur])

    axb_tgt = np.array([ORE_TYPES[k]["axb"] for k in ore_code])
    bwi_tgt = np.array([ORE_TYPES[k]["bwi"] for k in ore_code])
    f80_tgt = np.array([ORE_TYPES[k]["f80"] for k in ore_code])

    # stockpile blending: first-order mixing, tau ~ 2 h
    def blend(x, tau_min):
        y = np.empty_like(x)
        y[0] = x[0]
        a = 1.0 / tau_min
        for k in range(1, len(x)):
            y[k] = y[k - 1] + a * (x[k] - y[k - 1])
        return y

    def ar1(sigma, tau_min):
        phi = np.exp(-1.0 / tau_min)
        e = rng.normal(0, sigma * np.sqrt(1 - phi ** 2), n)
        y = np.zeros(n)
        for k in range(1, n):
            y[k] = phi * y[k - 1] + e[k]
        return y

    axb = blend(axb_tgt, 120) * (1 + ar1(0.07, 90))
    bwi = blend(bwi_tgt, 120) * (1 + ar1(0.04, 90))
    # F80: blasting/segregation; coarse surges when the stockpile draws down
    f80 = blend(f80_tgt, 60) * (1 + ar1(0.12, 45))
    axb = np.clip(axb, 25, 110)
    bwi = np.clip(bwi, 8, 20)
    f80 = np.clip(f80, 50, 220)

    # ---- availability events --------------------------------------------
    feed_avail = np.ones(n, bool)       # False = conveyor/feeder trip (no feed)
    mill_run = np.ones(n, bool)         # False = mill stopped
    crusher_on = np.ones(n, bool)
    feed_max = np.full(n, 1.0)          # fraction of feeder capacity (hang-ups)
    events = []

    for _ in range(rng.poisson(trips_per_day * days)):
        s = int(rng.uniform(0, n))
        d = int(rng.uniform(8, 75))
        feed_avail[s:s + d] = False
        events.append(("feed_trip", s, d))
        if d > 30:                       # long trip: operators stop the mill
            mill_run[s + 25:s + d] = False

    for _ in range(rng.poisson(crusher_outages_per_week * days / 7)):
        s = int(rng.uniform(0, n))
        d = int(rng.uniform(60, 360))
        crusher_on[s:s + d] = False
        events.append(("pebble_crusher_down", s, d))

    for _ in range(rng.poisson(hangups_per_day * days)):
        s = int(rng.uniform(0, n))
        d = int(rng.uniform(20, 180))
        feed_max[s:s + d] = rng.uniform(0.55, 0.85)   # chute hang-up / low stockpile
        events.append(("feeder_hangup", s, d))

    if planned_shutdown_day is not None:
        s = int(planned_shutdown_day * 1440)
        d = 12 * 60
        feed_avail[s:s + d] = False
        mill_run[s + 10:s + d] = False
        crusher_on[s:s + d] = False
        events.append(("planned_shutdown", s, d))

    cyc_density = 62.0 + ar1(1.2, 20)

    return dict(n=n, t_min=t_min, ore_code=ore_code, axb=axb, bwi=bwi, f80=f80,
                feed_avail=feed_avail, mill_run=mill_run, crusher_on=crusher_on,
                feed_max=feed_max, cyc_density=cyc_density, events=events)

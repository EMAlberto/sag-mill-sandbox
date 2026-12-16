"""Sensor models: noise, bias drift, flatlines (stuck transmitter), comms
gaps (NaN), sample-and-hold analysers and a delayed lab (LIMS) record.

The goal is historian data that is as annoying as the real thing, so that
any soft sensor / APC developed on it has to cope with bad data.
"""
import numpy as np


class Sensor:
    def __init__(self, rng, n_min, noise_abs=0.0, noise_rel=0.0, drift_sigma=0.0,
                 drift_lim=0.0, flatlines_per_week=0.0, gaps_per_week=0.0,
                 decimals=2, lo=None, hi=None):
        self.rng = rng
        self.noise_abs, self.noise_rel = noise_abs, noise_rel
        self.drift_sigma, self.drift_lim = drift_sigma, drift_lim
        self.decimals, self.lo, self.hi = decimals, lo, hi
        self.bias = 0.0
        self.last = np.nan
        self.fault = np.zeros(n_min, dtype=np.int8)   # 1 = flatline, 2 = gap
        weeks = n_min / 10080
        for _ in range(rng.poisson(flatlines_per_week * weeks)):
            s = int(rng.uniform(0, n_min)); d = int(rng.uniform(30, 600))
            self.fault[s:s + d] = 1
        for _ in range(rng.poisson(gaps_per_week * weeks)):
            s = int(rng.uniform(0, n_min)); d = int(rng.uniform(2, 90))
            self.fault[s:s + d] = 2

    def read(self, k, true_value):
        if self.drift_sigma:
            self.bias += self.rng.normal(0, self.drift_sigma)
            self.bias = float(np.clip(self.bias, -self.drift_lim, self.drift_lim))
        f = self.fault[k]
        if f == 2:
            return np.nan
        if f == 1 and not np.isnan(self.last):
            return self.last
        v = true_value + self.bias
        v += self.rng.normal(0, self.noise_abs + self.noise_rel * abs(true_value))
        if self.lo is not None: v = max(self.lo, v)
        if self.hi is not None: v = min(self.hi, v)
        v = round(float(v), self.decimals)
        self.last = v
        return v

    def recalibrate(self):
        self.bias = 0.0


class Analyser:
    """Sample-and-hold on-line analyser (e.g. PSI): new value every `cycle_min`."""
    def __init__(self, rng, n_min, cycle_min=6, noise_abs=4.0, drift_sigma=0.03,
                 drift_lim=12.0, offline_per_week=1.0):
        self.s = Sensor(rng, n_min, noise_abs=noise_abs, drift_sigma=drift_sigma,
                        drift_lim=drift_lim, gaps_per_week=0, decimals=1, lo=20)
        self.cycle = cycle_min
        self.hold = np.nan
        self.offline = np.zeros(n_min, bool)
        for _ in range(rng.poisson(offline_per_week * n_min / 10080)):
            st = int(rng.uniform(0, n_min)); d = int(rng.uniform(60, 480))
            self.offline[st:st + d] = True

    def read(self, k, true_value):
        if self.offline[k]:
            self.hold = np.nan
            return np.nan
        if k % self.cycle == 0:
            self.hold = self.s.read(k, true_value)
        return self.hold


class Lab:
    """2-hourly composite P80 sample, reported ~3 h later (LIMS table)."""
    def __init__(self, rng, period_min=120, report_delay_min=180, noise_rel=0.04):
        self.rng, self.period, self.delay, self.noise = rng, period_min, report_delay_min, noise_rel
        self.acc, self.cnt = 0.0, 0
        self.records = []

    def update(self, k, true_p80, running):
        if running:
            self.acc += true_p80; self.cnt += 1
        if k > 0 and k % self.period == 0:
            if self.cnt > self.period * 0.5:
                comp = self.acc / self.cnt
                val = comp * (1 + self.rng.normal(0, self.noise))
                self.records.append(dict(sample_end_min=k, report_min=k + self.delay,
                                         p80_um=round(val, 1)))
            self.acc, self.cnt = 0.0, 0


def build_instruments(rng, n_min):
    S = lambda **kw: Sensor(rng, n_min, **kw)
    return {
        "SAG01_FEED_TPH":     S(noise_rel=0.02, drift_sigma=0.002, drift_lim=6, gaps_per_week=1, decimals=1, lo=0),
        "SAG01_WATER_M3H":    S(noise_rel=0.015, gaps_per_week=1, decimals=1, lo=0),
        "SAG01_SPEED_PCT":    S(noise_abs=0.05, decimals=2, lo=0),
        "SAG01_POWER_KW":     S(noise_abs=20, noise_rel=0.008, gaps_per_week=1, decimals=0, lo=0),
        "SAG01_WEIGHT_T":     S(noise_abs=0.8, drift_sigma=0.03, drift_lim=6, flatlines_per_week=0.5, gaps_per_week=1, decimals=1),
        "SAG01_BEARING_KPA":  S(noise_abs=40, gaps_per_week=1, decimals=0),
        "SAG01_DISCH_DENS_PCT": S(noise_abs=1.2, flatlines_per_week=1.0, gaps_per_week=1, decimals=1),
        "SAG01_PEBBLE_TPH":   S(noise_rel=0.05, noise_abs=1.0, gaps_per_week=1, decimals=1, lo=0),
        "SAG01_F80_MM":       S(noise_rel=0.15, gaps_per_week=3, decimals=0, lo=10),
        "BM01_POWER_KW":      S(noise_abs=25, gaps_per_week=1, decimals=0, lo=0),
        "CYC01_FEED_DENS_PCT": S(noise_abs=0.6, flatlines_per_week=0.5, gaps_per_week=1, decimals=1),
    }

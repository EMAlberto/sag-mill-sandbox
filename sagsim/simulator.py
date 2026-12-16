"""Closed-loop simulation runner.

simulate(policy, days, seed) -> (historian_df, truth_df, lab_df, events_df)

historian_df : what you would pull from PI (measured tags, 1-min, with faults)
truth_df     : hidden true states and properties (for validating soft sensors)
lab_df       : LIMS-style delayed P80 composites
events_df    : trips, crusher outages, hang-ups, shutdowns (ground-truth labels)
"""
from collections import deque
import numpy as np
import pandas as pd

from .params import SAGParams
from .plant import SABCPlant
from .disturbances import make_schedule
from .instruments import build_instruments, Analyser, Lab
from .control import PI


def simulate(policy, days=30, seed=0, params: SAGParams = None, start="2026-01-01 00:00",
             planned_shutdown_day=None, schedule_kwargs=None, verbose=False):
    p = params or SAGParams()
    rng = np.random.default_rng(seed + 1000)
    sch = make_schedule(days, seed=seed, planned_shutdown_day=planned_shutdown_day,
                        **(schedule_kwargs or {}))
    n = sch["n"]
    plant = SABCPlant(p)
    inst = build_instruments(rng, n)
    psi = Analyser(rng, n)
    lab = Lab(rng)
    sub = int(round(p.log_every_s / p.dt_s))
    dt_h = p.dt_s / 3600.0

    weight_pi = PI(kc=2.0, ti_min=16.0, lo=0.0, hi=p.feed_max_tph, rate_per_min=6.0)
    weight_pi.reset(330.0)
    feed_pv = 330.0
    water_pv = 0.36 * 330.0
    delay_n = max(1, int(round(p.feed_delay_min * 60 / p.dt_s)))
    belt = deque([feed_pv] * delay_n, maxlen=delay_n)

    # ore label from mine dispatch: right ~85% of the time
    mislabel = rng.random(n) < 0.15
    keys = np.array(["OX", "TR", "SU"])
    ore_label = np.where(mislabel, rng.choice(keys, n), sch["ore_code"]).astype(object)
    ore_label = pd.Series(ore_label).where(pd.Series(np.arange(n) % 60 == 0)).ffill().values

    meas = {}
    H, T = [], []
    ts = pd.date_range(start, periods=n, freq="min")

    for k in range(n):
        sp = policy.update(k, meas) if k > 0 else dict(mode="weight", weight_sp=175.0,
                                                        water_ratio=0.36, speed_pct=75.0,
                                                        ctrl_mode="PID_WEIGHT")
        running = bool(sch["mill_run"][k])
        feed_ok = bool(sch["feed_avail"][k]) and running
        feed_cap = p.feed_max_tph * sch["feed_max"][k]

        # --- supervisory -> base layer -----------------------------------
        if sp["mode"] == "weight":
            w = meas.get("SAG01_WEIGHT_T", np.nan)
            feed_sp = weight_pi.update(sp["weight_sp"], w, freeze=not feed_ok)
            feed_sp = min(feed_sp, feed_cap) if feed_ok else feed_sp
        else:
            feed_sp = float(np.clip(sp["feed_sp"], 0, p.feed_max_tph))
            weight_pi.reset(min(feed_sp, feed_cap))      # bumpless transfer
        speed = sp["speed_pct"] if running else 0.0

        # ball top-up once a day
        if k % 1440 == int(p.ball_topup_hour * 60):
            plant.add_balls(max(0.0, rng.normal(p.ball_topup_t, 0.6)))

        # --- fast loop ----------------------------------------------------
        acc = {}
        for _ in range(sub):
            tgt = min(feed_sp, feed_cap) if feed_ok else 0.0
            feed_pv += (dt_h * 60.0 / p.feeder_tau_min) * (tgt - feed_pv)
            water_tgt = max(sp["water_ratio"] * feed_pv, 45.0) if running else 0.0
            water_pv += (dt_h * 60.0 / 0.3) * (water_tgt - water_pv)
            belt.append(feed_pv)
            o = plant.step(belt[0], water_pv, speed, running, bool(sch["crusher_on"][k]),
                           sch["axb"][k], sch["bwi"][k], sch["f80"][k],
                           sch["cyc_density"][k], dt_h)
            for kk, vv in o.items():
                acc[kk] = acc.get(kk, 0.0) + vv / sub

        # --- measurements -------------------------------------------------
        M = plant.out["charge_t"]
        true_tags = {
            "SAG01_FEED_TPH": feed_pv,
            "SAG01_WATER_M3H": water_pv,
            "SAG01_SPEED_PCT": speed,
            "SAG01_POWER_KW": acc["power_kw"],
            "SAG01_WEIGHT_T": M,
            "SAG01_BEARING_KPA": 1500.0 + 25.0 * M,
            "SAG01_DISCH_DENS_PCT": acc["disch_density_pct"] if running else np.nan,
            "SAG01_PEBBLE_TPH": acc["pebble_tph"],
            "SAG01_F80_MM": sch["f80"][k] if feed_pv > 50 else np.nan,
            "BM01_POWER_KW": p.bm_power_kw if running else 0.0,
            "CYC01_FEED_DENS_PCT": sch["cyc_density"][k] if running else np.nan,
        }
        meas = {tag: (inst[tag].read(k, v) if not (isinstance(v, float) and np.isnan(v)) else np.nan)
                for tag, v in true_tags.items()}
        if k % 10080 == 3000:                     # weekly load-cell recalibration
            inst["SAG01_WEIGHT_T"].recalibrate()
        meas["CYC01_OF_P80_UM"] = psi.read(k, plant.p80) if running else np.nan
        lab.update(k, plant.p80, running)

        row = dict(meas)
        row.update(SAG01_FEED_SP=round(feed_sp, 1), SAG01_WEIGHT_SP=round(sp.get("weight_sp", np.nan), 1)
                   if sp["mode"] == "weight" else np.nan,
                   SAG01_WATER_RATIO_SP=round(sp["water_ratio"], 3), SAG01_SPEED_SP=round(sp["speed_pct"], 2),
                   PEB_CRUSHER_RUN=int(sch["crusher_on"][k]), SAG01_RUNNING=int(running),
                   CTRL_MODE=sp.get("ctrl_mode", sp["mode"]), ORE_BLEND_DISPATCH=ore_label[k])
        H.append(row)
        tr = {k2: round(v2, 4) for k2, v2 in acc.items()}
        tr.update(axb=round(sch["axb"][k], 2), bwi=round(sch["bwi"][k], 2), f80_mm=round(sch["f80"][k], 1),
                  ore_type=sch["ore_code"][k], feed_tph=round(feed_pv, 2), running=int(running),
                  feed_available=int(sch["feed_avail"][k]), feeder_max_frac=round(sch["feed_max"][k], 3),
                  cyc_density_pct=round(sch["cyc_density"][k], 2))
        T.append(tr)
        if verbose and k % 1440 == 0:
            print(f"day {k // 1440}: W={M:.1f} t, P={acc['power_kw']:.0f} kW, F={feed_pv:.0f} t/h, P80={plant.p80:.0f}")

    hist = pd.DataFrame(H, index=ts); hist.index.name = "timestamp"
    truth = pd.DataFrame(T, index=ts); truth.index.name = "timestamp"
    labdf = pd.DataFrame(lab.records)
    if len(labdf):
        labdf["sample_end"] = ts[0] + pd.to_timedelta(labdf.sample_end_min, unit="min")
        labdf["reported_at"] = ts[0] + pd.to_timedelta(labdf.report_min, unit="min")
        labdf = labdf[["sample_end", "reported_at", "p80_um"]]
        labdf = labdf[labdf.reported_at <= ts[-1]]
    ev = pd.DataFrame(sch["events"], columns=["event", "start_min", "duration_min"])
    ev["start"] = ts[0] + pd.to_timedelta(ev.start_min, unit="min")
    ev = ev.sort_values("start")[["start", "event", "duration_min"]].reset_index(drop=True)
    return hist, truth, labdf, ev

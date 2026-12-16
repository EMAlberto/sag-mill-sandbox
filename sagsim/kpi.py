"""Performance KPIs computed on TRUE values (what the plant really did)."""
import numpy as np
import pandas as pd


def kpis(truth: pd.DataFrame, p80_limit=150.0, overload_t=200.0, label=""):
    run = truth.running == 1
    t = truth[run]
    hrs = len(t) / 60.0
    over = (t.charge_t > overload_t)
    # count overload episodes (rising edges)
    episodes = int((over.astype(int).diff() == 1).sum())
    return pd.Series({
        "scenario": label,
        "run_hours": round(hrs, 1),
        "throughput_tph_mean": round(t.disch_solids_tph.mean(), 1),
        "tonnes_milled_kt": round(t.disch_solids_tph.sum() / 60.0 / 1000.0, 1),
        "sag_power_kw_mean": round(t.power_kw.mean(), 0),
        "specific_energy_kwh_t": round(t.power_kw.sum() / max(t.disch_solids_tph.sum(), 1), 2),
        "p80_um_mean": round(t.p80_um.mean(), 1),
        "pct_time_p80_over_limit": round(100 * (t.p80_um > p80_limit).mean(), 1),
        "charge_t_mean": round(t.charge_t.mean(), 1),
        "charge_t_std": round(t.charge_t.std(), 2),
        "pct_time_overloaded": round(100 * over.mean(), 2),
        "overload_episodes": episodes,
        "feed_spill_t": round(t.feed_spill_tph.sum() / 60.0, 1),
    })

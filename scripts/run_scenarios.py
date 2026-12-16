"""Generate the synthetic datasets and baseline KPIs.

    python scripts/run_scenarios.py            # writes to ./output

Scenarios share the same disturbance seed so controllers are compared
on identical ore, trips and equipment outages.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from sagsim import simulate, OperatorPolicy, FixedWeightPolicy, StepTestPolicy, kpis, SAGParams

OUT = os.path.join(os.path.dirname(__file__), "..", "output")
os.makedirs(OUT, exist_ok=True)
DAYS, SEED = 30, 11
EV_COL = {"feed_trip": "tab:red", "pebble_crusher_down": "tab:green",
          "feeder_hangup": "tab:orange", "planned_shutdown": "k"}


def save(name, h, tr, lab, ev):
    d = os.path.join(OUT, name); os.makedirs(d, exist_ok=True)
    h.to_csv(os.path.join(d, "historian_1min.csv.gz"))
    tr.to_csv(os.path.join(d, "truth_1min.csv.gz"))
    lab.to_csv(os.path.join(d, "lab_p80.csv"), index=False)
    ev.to_csv(os.path.join(d, "events.csv"), index=False)


def shade(ax, ev):
    for _, e in ev.iterrows():
        ax.axvspan(e.start, e.start + pd.Timedelta(minutes=int(e.duration_min)),
                   color=EV_COL[e.event], alpha=0.15, lw=0)


def overview(h, tr, ev, title, path, p80_lim=150):
    fig, ax = plt.subplots(6, 1, figsize=(15, 15), sharex=True)
    ax[0].plot(h.SAG01_WEIGHT_T, lw=.5, label="Weight (load cells)")
    ax[0].plot(tr.charge_t, lw=.7, label="True charge")
    ax[0].plot(h.SAG01_WEIGHT_SP, lw=1, label="Weight SP")
    ax[0].axhline(200, c="r", ls="--", lw=.8, label="Overload ~200 t"); ax[0].set_ylabel("t"); ax[0].legend(loc="upper right", fontsize=8)
    ax[1].plot(h.SAG01_POWER_KW, lw=.5); ax[1].set_ylabel("SAG power kW")
    ax[2].plot(h.SAG01_FEED_TPH, lw=.5, label="Fresh feed"); ax[2].plot(tr.disch_solids_tph, lw=.6, label="Throughput (true)")
    ax[2].set_ylabel("t/h"); ax[2].legend(loc="upper right", fontsize=8)
    ax[3].plot(tr.axb, lw=.8, label="A×b (hidden)"); ax[3].plot(h.SAG01_F80_MM, lw=.3, alpha=.6, label="Feed F80 camera mm")
    ax[3].legend(loc="upper right", fontsize=8)
    ax[4].plot(h.CYC01_OF_P80_UM, lw=.5, label="PSI P80"); ax[4].plot(tr.p80_um, lw=.7, label="True P80")
    ax[4].axhline(p80_lim, c="r", ls="--", lw=.8); ax[4].set_ylabel("µm"); ax[4].legend(loc="upper right", fontsize=8)
    ax[5].plot(h.SAG01_PEBBLE_TPH, lw=.5); ax[5].set_ylabel("Pebbles t/h")
    for a in ax: shade(a, ev)
    ax[0].set_title(title + "   (red=feed trip, green=pebble crusher down, orange=feeder hang-up, grey=shutdown)")
    plt.tight_layout(); plt.savefig(path, dpi=80); plt.close()


if __name__ == "__main__":
    SAGParams().to_json(os.path.join(OUT, "plant_params.json"))
    results, runs = [], {}

    scen = {
        "01_operator_pid": OperatorPolicy(seed=1),
        "02_fixed_weight_165": FixedWeightPolicy(165.0),
        "03_fixed_weight_190": FixedWeightPolicy(190.0),
    }
    for name, pol in scen.items():
        h, tr, lab, ev = simulate(pol, days=DAYS, seed=SEED, planned_shutdown_day=15)
        save(name, h, tr, lab, ev); runs[name] = (h, tr, ev)
        results.append(kpis(tr, label=name))
        overview(h, tr, ev, name, os.path.join(OUT, f"{name}_overview.png"))
        print("done", name)

    # step-test campaign for model identification (different days/seed)
    h, tr, lab, ev = simulate(StepTestPolicy(), days=4, seed=21,
                              schedule_kwargs=dict(trips_per_day=0.2, hangups_per_day=0.2,
                                                   crusher_outages_per_week=0.5))
    save("04_step_test", h, tr, lab, ev)
    results.append(kpis(tr, label="04_step_test"))
    overview(h, tr, ev, "04_step_test (feed / water / speed steps)",
             os.path.join(OUT, "04_step_test_overview.png"))

    k = pd.DataFrame(results).set_index("scenario")
    k.to_csv(os.path.join(OUT, "kpi_summary.csv"))
    print(k.T.to_string())

    # weight-power envelope (like a plant scatter study), coloured by true hardness
    h, tr, ev = runs["01_operator_pid"]
    m = (h.SAG01_RUNNING == 1) & (h.SAG01_POWER_KW > 500)
    fig, ax = plt.subplots(figsize=(8, 6))
    sc = ax.scatter(h.SAG01_WEIGHT_T[m], h.SAG01_POWER_KW[m], c=tr.axb[m], s=2, cmap="viridis_r", alpha=.5)
    plt.colorbar(sc, label="A×b (lower = harder)")
    ax.axvline(200, c="r", ls="--", lw=.8)
    ax.set_xlabel("SAG weight (t)"); ax.set_ylabel("SAG power (kW)")
    ax.set_title("Weight vs power, operator run (30 d)")
    plt.tight_layout(); plt.savefig(os.path.join(OUT, "weight_power_envelope.png"), dpi=90); plt.close()

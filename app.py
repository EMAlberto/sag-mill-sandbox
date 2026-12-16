"""SAG Mill Control Sandbox — interactive demo of the SABC circuit simulator.

Run locally:   streamlit run app.py
"""
import io
import zipfile

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from sagsim import (simulate, kpis, OperatorPolicy, FixedWeightPolicy,
                    RuleBasedController, SAGParams)

st.set_page_config(page_title="SAG Mill Control Sandbox", page_icon="⚙️", layout="wide")

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
ORE_MIXES = {
    "Balanced (30% oxide / 40% transition / 30% sulphide)": (0.30, 0.40, 0.30),
    "Mostly hard sulphide": (0.10, 0.30, 0.60),
    "Mostly soft oxide": (0.60, 0.30, 0.10),
}
CONTROLLERS = {
    "Operator + PID weight cascade": "operator",
    "PID at a fixed weight setpoint": "fixed",
    "Rule-based supervisory controller": "rules",
}
EV_COL = {"feed_trip": "rgba(214,39,40,0.15)", "pebble_crusher_down": "rgba(44,160,44,0.15)",
          "feeder_hangup": "rgba(255,127,14,0.15)", "planned_shutdown": "rgba(80,80,80,0.2)"}
EV_NAME = {"feed_trip": "Feed trip", "pebble_crusher_down": "Pebble crusher down",
           "feeder_hangup": "Feeder hang-up", "planned_shutdown": "Planned shutdown"}
KPI_ROWS = [
    ("throughput_tph_mean", "Throughput (t/h)", 1, True),
    ("specific_energy_kwh_t", "Specific energy (kWh/t)", 2, False),
    ("p80_um_mean", "Mean P80 (µm)", 1, False),
    ("pct_time_p80_over_limit", "Time P80 > limit (%)", 1, False),
    ("overload_episodes", "Overload episodes", 0, False),
    ("pct_time_overloaded", "Time overloaded (%)", 2, False),
    ("charge_t_std", "Load std dev (t)", 2, False),
    ("feed_spill_t", "Feed spilled (t)", 0, False),
]


def make_policy(kind, weight_sp):
    if kind == "operator":
        return OperatorPolicy(seed=1)
    if kind == "fixed":
        return FixedWeightPolicy(weight_sp)
    return RuleBasedController()


@st.cache_data(show_spinner=False, max_entries=24)
def run(kind, weight_sp, days, seed, mix, trips, hangups, crusher):
    sk = dict(ore_mix=mix, trips_per_day=trips, hangups_per_day=hangups,
              crusher_outages_per_week=crusher)
    h, tr, lab, ev = simulate(make_policy(kind, weight_sp), days=days, seed=seed,
                              schedule_kwargs=sk)
    return h, tr, lab, ev


def fmt(v, d):
    return f"{v:,.{d}f}"


# --------------------------------------------------------------------------
# Sidebar
# --------------------------------------------------------------------------
with st.sidebar:
    st.header("Scenario")
    ctrl_label = st.selectbox("Controller", list(CONTROLLERS), index=1)
    kind = CONTROLLERS[ctrl_label]
    weight_sp = st.slider("Weight setpoint (t)", 150, 200, 190, 1,
                          disabled=(kind != "fixed"),
                          help="Only used by 'PID at a fixed weight setpoint'. Overload starts near 196–200 t.")
    mix_label = st.selectbox("Ore feed", list(ORE_MIXES))
    days = st.slider("Days to simulate", 1, 7, 5)
    seed = st.number_input("Disturbance seed", 0, 9999, 11, 1,
                           help="Same seed = same ore, trips and outages, so controllers compare fairly.")
    with st.expander("Disturbances"):
        trips = st.slider("Feed trips per day", 0.0, 2.0, 0.5, 0.1)
        hangups = st.slider("Feeder hang-ups per day", 0.0, 2.0, 0.6, 0.1)
        crusher = st.slider("Pebble crusher outages per week", 0.0, 5.0, 1.5, 0.5)
    p80_lim = st.slider("P80 limit (µm)", 110, 190, 150, 5)
    compare = st.checkbox("Compare with operator baseline", value=(kind != "operator"),
                          disabled=(kind == "operator"))
    st.caption("Synthetic data from a generic simulated plant. Not calibrated to any real operation.")

mix = ORE_MIXES[mix_label]
with st.spinner("Simulating the plant..."):
    h, tr, lab, ev = run(kind, weight_sp, days, seed, mix, trips, hangups, crusher)
    k = kpis(tr, p80_limit=p80_lim)
    base = None
    if compare and kind != "operator":
        hb, trb, _, _ = run("operator", 0, days, seed, mix, trips, hangups, crusher)
        base = kpis(trb, p80_limit=p80_lim)

# --------------------------------------------------------------------------
# Header + KPIs
# --------------------------------------------------------------------------
st.title("SAG Mill Control Sandbox")
st.markdown(
    "A dynamic simulator of a **SAG – ball mill – cyclone (SABC)** grinding circuit, with ore changes, "
    "equipment trips and imperfect instruments. Choose a controller on the left and see how the plant runs."
)

cols = st.columns(4)
for i, (key, label, d, higher_better) in enumerate(KPI_ROWS):
    v = float(k[key])
    delta = None
    if base is not None:
        dv = v - float(base[key])
        delta = f"{dv:+,.{d}f} vs operator"
    zero = delta is not None and abs(dv) < 0.5 * 10 ** (-d)
    cols[i % 4].metric(label, fmt(v, d), delta,
                       delta_color="off" if zero else ("normal" if higher_better else "inverse"))

# --------------------------------------------------------------------------
# Tabs
# --------------------------------------------------------------------------
t1, t2, t3, t4 = st.tabs(["Plant trends", "Weight–power envelope", "Data & downloads", "About the model"])

with t1:
    fig = make_subplots(rows=5, cols=1, shared_xaxes=True, vertical_spacing=0.025,
                        subplot_titles=("SAG mill load (t)", "SAG power (kW)", "Feed and throughput (t/h)",
                                        "Ore hardness A×b (hidden from the controller; lower = harder)",
                                        "Grind P80 (µm)"))
    x = h.index
    fig.add_trace(go.Scatter(x=x, y=h.SAG01_WEIGHT_T, name="Load cells (measured)", line=dict(width=1, color="#9DB4CC")), 1, 1)
    fig.add_trace(go.Scatter(x=x, y=tr.charge_t, name="True charge", line=dict(width=1.3, color="#1F4E79")), 1, 1)
    if h.SAG01_WEIGHT_SP.notna().any():
        fig.add_trace(go.Scatter(x=x, y=h.SAG01_WEIGHT_SP, name="Weight SP", line=dict(width=1.5, dash="dot", color="#E07B39")), 1, 1)
    fig.add_hline(y=200, line=dict(color="red", dash="dash", width=1), row=1, col=1)
    fig.add_trace(go.Scatter(x=x, y=h.SAG01_POWER_KW, name="SAG power", line=dict(width=1, color="#B5523B")), 2, 1)
    fig.add_trace(go.Scatter(x=x, y=h.SAG01_FEED_TPH, name="Fresh feed", line=dict(width=1, color="#A8CFA9")), 3, 1)
    fig.add_trace(go.Scatter(x=x, y=tr.disch_solids_tph, name="Throughput", line=dict(width=1.3, color="#2E7D32")), 3, 1)
    fig.add_trace(go.Scatter(x=x, y=tr.axb, name="A×b", line=dict(width=1.5, color="#6A3D9A")), 4, 1)
    fig.add_trace(go.Scatter(x=x, y=h.CYC01_OF_P80_UM, name="PSI analyser (measured)", line=dict(width=1, color="#9DB4CC")), 5, 1)
    fig.add_trace(go.Scatter(x=x, y=tr.p80_um, name="True P80", line=dict(width=1.3, color="#1F4E79")), 5, 1)
    fig.add_hline(y=p80_lim, line=dict(color="red", dash="dash", width=1), row=5, col=1)
    for _, e in ev.iterrows():
        fig.add_vrect(x0=e.start, x1=e.start + pd.Timedelta(minutes=int(e.duration_min)),
                      fillcolor=EV_COL[e.event], line_width=0, row="all", col=1)
    fig.update_layout(height=1050, margin=dict(l=10, r=10, t=40, b=10),
                      legend=dict(orientation="h", y=-0.03), hovermode="x unified")
    st.plotly_chart(fig, width="stretch")
    st.caption("Shaded bands: red = feed trip, green = pebble crusher down, orange = feeder hang-up. "
               "Red dashed lines: overload zone (~200 t) and the P80 limit.")
    if len(ev):
        with st.expander(f"Events in this run ({len(ev)})"):
            st.dataframe(ev.assign(event=ev.event.map(EV_NAME)), hide_index=True, width="stretch")

with t2:
    m = (h.SAG01_RUNNING == 1) & (h.SAG01_POWER_KW > 500)
    sc = go.Figure(go.Scattergl(
        x=h.SAG01_WEIGHT_T[m], y=h.SAG01_POWER_KW[m], mode="markers",
        marker=dict(size=3, color=tr.axb[m], colorscale="Viridis", reversescale=True, opacity=0.6,
                    colorbar=dict(title="A×b")),
        hovertemplate="%{x:.1f} t<br>%{y:.0f} kW<extra></extra>"))
    sc.add_vline(x=200, line=dict(color="red", dash="dash"))
    sc.update_layout(height=560, xaxis_title="SAG weight (t)", yaxis_title="SAG power (kW)",
                     margin=dict(l=10, r=10, t=20, b=10))
    st.plotly_chart(sc, width="stretch")
    st.markdown(
        "Power rises with load up to a peak and then **falls**. Past the peak, less power means less breakage, "
        "so rocks build up and the mill runs away into overload. The peak moves with ore hardness and slurry "
        "conditions, which is why a fixed weight setpoint is always a compromise."
    )

with t3:
    st.markdown("This is what an engineer would pull from the historian: noisy, with gaps, stuck transmitters "
                "and a delayed lab record. The *truth* file holds the hidden states for validating soft sensors.")
    st.dataframe(h.head(200), width="stretch", height=300)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("historian_1min.csv", h.to_csv())
        z.writestr("truth_1min.csv", tr.to_csv())
        z.writestr("lab_p80.csv", lab.to_csv(index=False))
        z.writestr("events.csv", ev.to_csv(index=False))
    c1, c2 = st.columns(2)
    c1.download_button("Download historian CSV", h.to_csv().encode(), "historian_1min.csv", "text/csv")
    c2.download_button("Download full dataset (zip)", buf.getvalue(), "sag_sim_dataset.zip", "application/zip")
    if base is not None:
        st.subheader("KPI comparison")
        comp = pd.DataFrame({"Operator baseline": base, ctrl_label: k}).drop("scenario")
        st.dataframe(comp, width="stretch")

with t4:
    p = SAGParams()
    st.markdown(f"""
**Process model.** Lumped mass balance on the SAG contents (rock, fines, water, steel balls) with:
- a power–load curve peaking near {p.m_peak_t:.0f} t, so overload runs away
- breakage driven by net power and ore competency (A×b), with losses from charge cushioning and off-optimum density
- slurry pooling, viscosity-limited grate discharge, pebble ports and a pebble crusher with a return delay
- ball wear and daily top-ups (a slowly drifting hidden ball load)
- product P80 from Bond's law over the ball mill, plus a cyclone density effect

**Disturbances.** Oxide, transition and sulphide ore campaigns with stockpile blending, feed size drift, feed trips,
feeder hang-ups and pebble crusher outages.

**Instruments.** Noise, load-cell drift, stuck transmitters, data gaps, a sample-and-hold PSI analyser and a lab P80
reported three hours late.

**Controllers.** Each controller sees only the measured tags. The operator model runs a PID weight cascade with
shift-by-shift setpoint choices and an overload reflex. The rule-based controller trades feed against load,
overload signature and grind.

**Limits.** This model is for control development and teaching. It is not a design tool and is not calibrated to
any specific plant.
""")
    st.caption("Built by MineralOps · process control, plant data and AI for mineral processing.")

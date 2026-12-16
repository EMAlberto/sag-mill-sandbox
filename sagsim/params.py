"""Plant parameters for a generic SABC circuit.

Defaults are tuned to a ~2.8 MW SAG mill with a load-cell envelope of
~120-205 t and a power peak (overload onset) near 195-200 t.
Recalibrate these to match any plant you model.
"""
from dataclasses import dataclass, asdict, field
import json


@dataclass
class SAGParams:
    # --- Mill geometry / charge -------------------------------------------
    ball_charge_init_t: float = 55.0     # steel balls in mill (t)
    rho_ore: float = 2.7                 # ore SG
    rho_steel: float = 7.8
    bed_porosity: float = 0.40

    # --- Power model ---------------------------------------------------------
    p_noload_kw: float = 300.0           # no-load power (kW)
    p_net_max_kw: float = 2500.0         # net power at peak load, nominal speed
    m_peak_t: float = 196.0              # total charge mass at power peak (t)
    m_width_t: float = 110.0             # curvature of power-load parabola (t)
    speed_nom_pct: float = 75.0          # nominal speed (% critical)
    pool_power_loss: float = 0.020       # fractional net power lost per m3 slurry pool

    # --- Breakage --------------------------------------------------------------
    e_spec_ref_kwh_t: float = 7.2        # kWh per t of rock broken to fines at Axb=50
    axb_ref: float = 50.0
    axb_exponent: float = 0.85           # sensitivity of breakage energy to Axb
    eff_fill_start_t: float = 180.0      # charge mass where cushioning starts to cut efficiency
    eff_fill_slope: float = 0.0075       # efficiency lost per t above that
    eff_min: float = 0.55
    rock_half_sat_t: float = 12.0        # breakage starved when rock load is small
    density_opt_pct: float = 72.0        # discharge %solids for best breakage
    density_eff_k: float = 0.004         # efficiency lost per (%solids)^2 off-optimum

    # --- Pebbles -----------------------------------------------------------------
    k_pebble_per_h: float = 0.75         # pebble port discharge constant (1/h)
    pebble_crusher_fines_frac: float = 0.30
    pebble_return_delay_min: float = 4.0
    pebble_port_cap_tph: float = 140.0  # max pebble discharge
    m_overfill_t: float = 240.0          # feed chute backs up / spills above this charge

    # --- Feed --------------------------------------------------------------------
    feed_moisture_frac: float = 0.03
    feed_delay_min: float = 1.5          # belt scale -> mill transport delay
    feeder_tau_min: float = 0.5
    feed_max_tph: float = 520.0

    # --- Slurry discharge (grate) -----------------------------------------------
    k_discharge: float = 2.97            # m3/h per m3^1.5 of slurry hold-up
    discharge_exp: float = 1.5
    visc_phi_ref: float = 0.47           # reference solids volume fraction
    visc_k: float = 6.0                  # discharge slows as slurry thickens

    # --- Balls -------------------------------------------------------------------
    ball_wear_kg_per_t: float = 0.40
    ball_topup_hour: float = 6.0         # daily top-up time
    ball_topup_t: float = 3.4

    # --- Ball mill / cyclone (Bond-based) -------------------------------------
    bm_power_kw: float = 3300.0
    transfer_size_um_ref: float = 2000.0 # SAG product T80 at reference hardness
    p80_tau_min: float = 10.0
    cyc_density_sp_pct: float = 62.0
    cyc_density_p80_sens: float = 0.025  # fractional P80 change per %solids

    # --- Simulation --------------------------------------------------------------
    dt_s: float = 10.0
    log_every_s: float = 60.0

    def to_json(self, path):
        with open(path, "w") as f:
            json.dump(asdict(self), f, indent=2)


ORE_TYPES = {
    #        Axb   BWi   F80 mm   label
    "OX": dict(axb=75.0, bwi=11.0, f80=95.0),
    "TR": dict(axb=55.0, bwi=13.5, f80=115.0),
    "SU": dict(axb=38.0, bwi=16.0, f80=135.0),
}

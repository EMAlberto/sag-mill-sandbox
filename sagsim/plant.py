"""True (hidden) process dynamics of the SABC circuit.

State is a lumped mass balance of the SAG mill contents:
    R    coarse rock load (t)            - must be broken by impact
    S    fines / slurry solids (t)       - below grate aperture
    W    water in mill (t ~ m3)
    B    steel ball charge (t)
plus a delayed pebble-crusher return and a first-order product P80.

Key nonlinearities reproduced:
  * power vs. load is a parabola with a peak; beyond it power falls,
    breakage falls, rocks accumulate -> overload runaway
  * breakage efficiency drops with charge cushioning and off-optimum density
  * slurry pooling when slurry exceeds bed voids (power loss)
  * slurry viscosity throttles grate discharge
  * product P80 from Bond's law on the ball mill + cyclone density effect
"""
import math
from collections import deque
from .params import SAGParams


def _clip(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


class SABCPlant:
    def __init__(self, p: SAGParams, R=78.0, S=24.0, W=10.5, B=None, p80=130.0):
        self.p = p
        self.R, self.S, self.W = R, S, W
        self.B = p.ball_charge_init_t if B is None else B
        self.p80 = p80
        n_delay = max(1, int(round(p.pebble_return_delay_min * 60 / p.dt_s)))
        self.pebble_line = deque([0.0] * n_delay, maxlen=n_delay)
        self.out = {}

    # ------------------------------------------------------------------
    def step(self, feed_tph, water_m3h, speed_pct, running, crusher_on,
             axb, bwi, f80_mm, cyc_density_pct, dt_h):
        p = self.p
        R, S, W, B = self.R, self.S, self.W, self.B

        # --- charge geometry --------------------------------------------
        v_bed = (B / p.rho_steel + R / p.rho_ore) / (1.0 - p.bed_porosity)
        v_void = p.bed_porosity * v_bed
        v_sol = S / p.rho_ore
        v_sl = v_sol + W
        phi = v_sol / v_sl if v_sl > 1e-6 else 0.0
        pool = max(0.0, v_sl - v_void)
        M = R + S + W + B
        dens_pct = 100.0 * S / (S + W) if (S + W) > 1e-6 else 0.0

        # --- power ---------------------------------------------------------
        sf = speed_pct / p.speed_nom_pct if running else 0.0
        g = max(0.0, 1.0 - ((M - p.m_peak_t) / p.m_width_t) ** 2)
        p_net = p.p_net_max_kw * g * sf * max(0.0, 1.0 - p.pool_power_loss * pool)
        power = (p.p_noload_kw * sf + p_net) if running else 0.0

        # --- breakage ------------------------------------------------------
        eff_fill = _clip(1.0 - p.eff_fill_slope * max(0.0, M - p.eff_fill_start_t), p.eff_min, 1.0)
        eff_dens = max(0.6, 1.0 - p.density_eff_k * (dens_pct - p.density_opt_pct) ** 2)
        starve = R / (R + p.rock_half_sat_t)
        e_spec = p.e_spec_ref_kwh_t * (p.axb_ref / axb) ** p.axb_exponent
        if running:
            e_spec *= (p.speed_nom_pct / max(speed_pct, 1.0)) ** 0.3
        brk = p_net * eff_fill * eff_dens * starve / e_spec if running else 0.0

        # --- pebbles ----------------------------------------------------------
        peb = min(p.pebble_port_cap_tph, p.k_pebble_per_h * R * (p.axb_ref / axb) ** 0.5) if running else 0.0
        if crusher_on:
            self.pebble_line.append(peb)
            peb_ret = self.pebble_line[0]
            peb_bypass = 0.0
        else:
            self.pebble_line.append(0.0)
            peb_ret = self.pebble_line[0]
            peb_bypass = peb
        ret_rock = peb_ret * (1.0 - p.pebble_crusher_fines_frac)
        ret_fine = peb_ret * p.pebble_crusher_fines_frac

        # --- overfilled mill: feed chute backs up, fresh feed is rejected ----
        spill = feed_tph if M > p.m_overfill_t else 0.0
        feed_tph -= spill

        # --- fresh feed split by F80 -----------------------------------------
        fines_frac = _clip(0.22 * (115.0 / f80_mm) ** 1.2, 0.08, 0.40)
        feed_rock = feed_tph * (1.0 - fines_frac)
        feed_fine = feed_tph * fines_frac
        feed_water = feed_tph * p.feed_moisture_frac

        # --- grate discharge -------------------------------------------------
        if running and v_sl > 0:
            q = p.k_discharge * v_sl ** p.discharge_exp * math.exp(-p.visc_k * (phi - p.visc_phi_ref))
        else:
            q = 0.0
        sol_out = q * phi * p.rho_ore
        wat_out = q * (1.0 - phi)

        # --- balls -------------------------------------------------------------
        wear = p.ball_wear_kg_per_t * feed_tph / 1000.0 if running else 0.0

        # --- integrate --------------------------------------------------------
        self.R = max(0.0, R + dt_h * (feed_rock + ret_rock - brk - peb))
        self.S = max(0.0, S + dt_h * (feed_fine + ret_fine + brk - sol_out))
        self.W = max(0.05, W + dt_h * (water_m3h + feed_water - wat_out))
        self.B = max(0.0, B - dt_h * wear)

        # --- ball mill / cyclone product size -------------------------------
        if running and sol_out > 20.0:
            w_bm = p.bm_power_kw / sol_out
            t80 = p.transfer_size_um_ref * (p.axb_ref / axb) ** 0.4
            inv = w_bm / (10.0 * bwi) + 1.0 / math.sqrt(t80)
            p80_ss = (1.0 / inv) ** 2
            p80_ss *= 1.0 + p.cyc_density_p80_sens * (cyc_density_pct - p.cyc_density_sp_pct)
            p80_ss = _clip(p80_ss, 40.0, 400.0)
            a = dt_h * 60.0 / p.p80_tau_min
            self.p80 += a * (p80_ss - self.p80)

        self.out = dict(
            power_kw=power, power_net_kw=p_net, charge_t=M, rock_t=R, fines_t=S,
            water_t=W, balls_t=B, slurry_pool_m3=pool, disch_density_pct=dens_pct,
            breakage_tph=brk, pebble_tph=peb, pebble_return_tph=peb_ret,
            pebble_bypass_tph=peb_bypass, disch_solids_tph=sol_out,
            disch_water_m3h=wat_out, eff_fill=eff_fill, eff_density=eff_dens,
            p80_um=self.p80, fines_frac_feed=fines_frac, feed_spill_tph=spill,
            feed_accepted_tph=feed_tph,
        )
        return self.out

    def add_balls(self, t):
        self.B += t

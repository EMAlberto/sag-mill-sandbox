# SABC Circuit Simulator: synthetic plant data for APC development

**Live demo:** https://YOUR-APP-NAME.streamlit.app  ← replace after deploying (see DEPLOY.md)

![SAG Mill Control Sandbox](docs/app_screenshot.png)

A dynamic, nonlinear simulator of a SAG mill, pebble crusher, ball mill and cyclone (SABC) circuit.
It produces PI-historian-style data with realistic noise, faults and ore variability, plus the
hidden "true" states, so you can develop and validate soft sensors, hybrid ML models and
MPC/APC without plant access.

Pure Python (numpy, pandas, matplotlib). A 30-day run at a 10 s integration step takes about 10 s.

## Quick start
```bash
pip install -r requirements.txt
streamlit run app.py                         # interactive sandbox in your browser
python scripts/run_scenarios.py              # regenerates the 30-day datasets in ./output
python scripts/example_expert_controller.py  # plug-in controller example + KPI comparison
```

## What the model contains (sagsim/plant.py)
Lumped mass balance on the SAG contents: **rock load R**, **fines S**, **water W**, **balls B**.

| Phenomenon | How it is modelled |
|---|---|
| Power–load curve | parabola in total charge mass, peak ≈196 t, ≈2.8 MW gross; falls past the peak |
| Overload runaway | past the peak, power falls, so breakage falls, so rocks accumulate (positive feedback) |
| Breakage | rate = net power × efficiency / specific energy(A×b, speed) |
| Efficiency losses | charge cushioning above 180 t, discharge density off 72 % solids, rock starvation |
| Slurry pooling | slurry volume above bed voids, which cuts net power |
| Grate discharge | ∝ slurry hold-up^1.5, throttled by slurry viscosity (solids fraction) |
| Pebbles | port discharge ∝ rock load × hardness, capped; crusher return with a 4 min delay; bypass when crusher is down |
| Feed size | F80 sets the fraction of fresh feed already below the grate size |
| Balls | wear ∝ tonnes milled, daily top-up (slowly drifting hidden ball load) |
| Product P80 | Bond's law over the ball mill (BWi, transfer size from A×b) + cyclone density effect, 10 min lag |
| Overfill | above 240 t the feed chute backs up and fresh feed is rejected (logged as spill) |

Calibrated so **soft oxide is ball-mill (grind) limited** and **hard sulphide is SAG (overload) limited**.
That is the trade-off an APC has to manage. All parameters are in `sagsim/params.py` / `output/plant_params.json`.

## Disturbances (sagsim/disturbances.py)
Ore campaigns (OX / TR / SU, 4–36 h blocks, stockpile blending), A×b / BWi / F80 drift, feed trips
(long trips stop the mill), pebble crusher outages, feeder hang-ups, a 12 h planned shutdown, and
cyclone feed density variation. Scenarios with the same `seed` see identical disturbances, so
controller comparisons are fair.

## Instruments (sagsim/instruments.py)
Noise, bias drift (belt scale, load cells with weekly recalibration), stuck/flatlined transmitters,
comms gaps (NaN), PSI analyser sample-and-hold with offline periods, F80 camera noise, a mine-dispatch
ore label that is wrong about 15 % of the time, and a LIMS P80 composite every 2 h reported 3 h late.

## Output files (per scenario folder)
| File | Contents |
|---|---|
| `historian_1min.csv.gz` | 20 PI-style tags (SAG01_WEIGHT_T, SAG01_POWER_KW, CYC01_OF_P80_UM, ...), 1 min |
| `truth_1min.csv.gz` | hidden states: rock/fines/water/ball loads, A×b, BWi, true P80, breakage rate, efficiencies, spill |
| `lab_p80.csv` | sample_end, reported_at, p80_um |
| `events.csv` | ground-truth event labels (trips, crusher down, hang-ups, shutdown) |

## Scenarios and baseline KPIs (30 days, same disturbances)
| | Operator PID | Fixed 165 t | Fixed 190 t | Expert rules (template) |
|---|---|---|---|---|
| Throughput t/h | 400.3 | 401.4 | 402.7 | 393.6 |
| Specific energy kWh/t | 6.21 | 6.19 | 6.48 | 6.24 |
| % time P80 > 150 µm | 16.3 | 13.3 | 29.3 | 6.6 |
| Overload episodes | 8 | 6 | 134 | 16 |
| Feed spill t | 125 | 71 | 1159 | 171 |

Observations:
- Pushing the weight setpoint from 165 to 190 t adds only 0.3 % throughput but brings 134 overloads and +5 % kWh/t.
- On hard ore the soft-ore-tuned weight PID cycles badly, a realistic gain-scheduling problem.
- The simple rule-based controller fixes grind but loses throughput and still overloads on restarts.
  That leaves room for a predictive, ore-aware controller.

`04_step_test/` is a 4-day plant step-test campaign (feed, water ratio and speed steps) for model identification.

![Weight vs power envelope](docs/weight_power_envelope.png)

## Plugging in your controller
Write a class with `update(k, meas) -> dict` (see `RuleBasedController` in `sagsim/control.py`) and pass it to
`simulate(policy, days, seed)`. Your controller only sees measured tags, never the truth.

## Suggested development path
1. **Soft sensors**: estimate rock load and A×b (hardness) from weight, power, pebbles and bearing pressure; validate against `truth_1min`.
2. **System ID**: fit FOPDT / ARX models on `04_step_test`, then a hybrid physics + ML model across ore types.
3. **MPC**: hybrid model + MPC, compared with `01_operator_pid` on the same seed using `kpis()`.
4. **RL** (optional): the `simulate()` loop is gym-like and easy to wrap.

## Limitations
This is a lumped, single-size-class model for control development. It is not a population-balance
design tool and is not calibrated to any specific plant. Recalibrate `params.py` against real
step-test or survey data before drawing plant-specific conclusions.

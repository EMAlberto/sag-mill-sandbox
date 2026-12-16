"""Template: plug your own supervisory controller into the simulator.

This is a deliberately simple rule-based (expert-system style) controller,
included to show the interface. Replace `update()` with your MPC, hybrid
ML + MPC, or RL agent. It gets the same measured tags an APC would see in
PI (noisy, with gaps), never the hidden truth.

    python scripts/example_expert_controller.py
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pandas as pd
from sagsim import simulate, kpis, OperatorPolicy
# The controller lives in sagsim/control.py (RuleBasedController). Copy it as a template.


from sagsim.control import RuleBasedController as ExpertController  # noqa: E402


if __name__ == "__main__":
    rows = []
    for name, pol in [("01_operator_pid", OperatorPolicy(seed=1)), ("05_expert_apc", ExpertController())]:
        h, tr, lab, ev = simulate(pol, days=30, seed=11, planned_shutdown_day=15)
        rows.append(kpis(tr, label=name))
    k = pd.DataFrame(rows).set_index("scenario")
    print(k.T.to_string())

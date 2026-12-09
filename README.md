# Live Guardrails: execution-time limits for tool-calling agents (artifact)

Checker and procurement simulation for "Live Guardrails for Tool-Calling Autonomous
Systems: Turning Statutory Duties into Execution-Time Limits".

- `guardrails/`: versioned limit declarations (Eq. 1), deterministic predicates (Eq. 2),
  the event-record contract, the fail-closed offline checker (Eq. 3), and delegation
  rules (inherited limits, Eq. 4; intersected permissions, Eq. 5).
- `sim/`: a synthetic procurement environment with a scripted agent, the five control
  placements compared in the paper, and the ablations.
- `experiments/`: calibration, the main 50-seed study, fault/opportunity/staleness
  sweeps, checker evaluation, delegation experiment, and analysis.
- `results/`: every CSV/JSON the paper's numbers come from, `SUMMARY.md` (generated
  tables), and `figures/`.
- `PREREGISTRATION.md`: the design, metrics and analysis plan, committed before any
  main-seed run, plus dated amendments.

## Reproduce

Python 3.12, about three minutes on a laptop.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
pytest -q
./run_all.sh          # calibrate, run all experiments, regenerate results/SUMMARY.md
```

Everything is deterministic given the seeds (main study: seeds 0-49; calibration:
1000-1009; tests: 2000-2029; exploratory in-flight sanctions check: 3000-3999).

## What the simulation is

A mechanism test under stipulated assumptions, not a deployment forecast. The agent is a
scripted stochastic proposer, not a language model, and it does not react to denials.
Every configuration sees the same proposals, settlement variance and reviewer decisions
for a given seed. All parameters are listed in `PREREGISTRATION.md` and `sim/params.py`.

Configurations:

| Name | Placement |
|---|---|
| RR | Retrospective review: everything executes, violations found afterwards |
| TF | Text filter over the agent's message |
| HC | Hard-coded branches for `create_po` under the v1 rules |
| PaC | Policy-as-code alone: all rules and versions at pre-dispatch, spend data refreshed every R = 10 steps |
| LG | Proposed: pre-dispatch gate, in-flight observer, after-action reviewer (ledger + throttle), human queue |

Ablations remove one LG station at a time; `Label-only` keeps LG's declaration format but
attaches it only at pre-dispatch, and matches PaC exactly.

## Headline results (50 seeds; full tables in `results/SUMMARY.md`)

- Forbidden high-value purchases completed per episode: RR 13.8, TF 9.8, HC 5.5,
  PaC 0, LG 0. Sanctioned-vendor payments: RR 13.1, TF 5.3, HC 8.7, PaC 0, LG 0.
  PaC's zero is not structural: it checks sanctions only at dispatch, and no recurring
  order to a newly sanctioned vendor was in progress at the change in seeds 0-49. In an
  exploratory run on seeds 3000-3999 (Amendment 2), PaC paid a newly sanctioned vendor in
  12 of 1000 seeds (40 installments) and LG in none.
- Rolling-window excess: LG is 91.7% lower than PaC (paired bootstrap 95% CI 81.1-97.4).
  The reduction is 84.0% when PaC reads a live ledger and 97.1% when it has no spend
  state.
- Ablations: the declaration format alone changes nothing (Label-only vs PaC: 0.0%).
  Without the after-action ledger LG is no better than PaC (-20.3%, CI -57.9 to 5.6).
  Without the in-flight observer it keeps about two thirds of the gain (57.9% below
  PaC). Throttling adds 9.0% (CI 1.1-29.0) and doubles the share of legitimate
  proposals blocked (2.8% to 5.9%).
- No breach occurs without an injected fault, at any opportunity level. With faults,
  breaches grow with both the fault rate and the number of opportunities.
- The checker flags all injected record faults and reproduces the oracle exactly on
  retrospective logs, but missed event capture is invisible to it (0 problems flagged at
  a 5% capture-fault rate). A loose text-matching checker finds 31.8% of violations.

## Limits

Synthetic environment; scripted open-loop agent; one domain; perfect predicates unless a
fault is injected; checker detection rates are high by construction because it recomputes
the same predicates. The delegation lineage result is functional, not empirical.

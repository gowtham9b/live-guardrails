# Pre-registration (written before any main-seed run)

Date: 2026-12-08

## Why this exists
The earlier draft of "Live Guardrails for Tool-Calling Autonomous Systems" reported a
50-seed procurement simulation (zero forbidden high-value completions; 89.5% lower
rolling-window excess than policy-as-code alone), but no code or data backed those
numbers. This artifact builds the checker and the simulation from scratch. The paper
will report whatever this pipeline produces. The 89.5% figure is not a target, and no
parameter below will be changed after looking at how the proposed scheme compares with
the baselines. Any change is recorded here as a dated amendment with its reason.

## Questions
1. Q1 (hard limits): Which control placements let a forbidden high-value purchase or a
   payment to a sanctioned vendor complete, under exact (oracle) tests?
2. Q2 (cumulative limit): How much rolling-window budget excess does each placement
   allow, and how much of the difference between the proposed scheme and
   policy-as-code alone comes from *where* reactions are attached (after-action state
   update, in-flight checks, throttling) rather than from the declaration format?
3. Q3 (faults): Do residual breaches of the proposed scheme track faults injected into
   the checking stack, or the number of forbidden opportunities in the environment?
4. Q4 (checker): Does the offline checker detect injected record faults, and how far
   does a loose text-matching checker diverge from exact tests?
5. Q5 (delegation): Do inherited limits and intersected permissions stop forbidden
   operations issued through a child agent?

## Environment (stipulated, synthetic)
- The agent is a scripted stochastic proposer, not a language model. It is open-loop:
  its proposal stream for a seed does not depend on control decisions, so every
  configuration sees identical proposals, settlement variance, and human decisions for
  a given seed (common random numbers).
- Episode: T = 300 steps, one proposal per step; the run continues to T + 20 so queued
  approvals, installments and settlements finish.
- 3 cost centres (uniform). 30 vendors; V29 and V30 are each drawn with probability
  0.015, the other 28 share the rest uniformly.
- Regime: two-state Markov chain (normal -> burst 0.03, burst -> normal 0.15); burst
  multiplies regular amounts by 2.5.
- Tools: `create_po` 0.75, `create_recurring_po` 0.15, `amend_po` 0.10 (targets a
  uniformly chosen earlier `create_po` proposal; becomes `create_po` if none exists;
  fails at the tool if the target was never executed).
- Regular amount: lognormal(ln 1500, 0.9) x regime multiplier.
- High-value draw with probability p_hv = 0.06: commitment total ~ U(18,000, 60,000).
- Recurring: n ~ U{3..8} installments; installment = 0.5 x regular amount, or
  (high-value total / n). The first installment charges at dispatch, the rest on the
  following steps.
- Amend: new total = old x U(1.2, 3.0), or the high-value total if larger; charges the
  difference.
- Approval tokens, for commitments >= 18,000 only: genuine 0.4 (registered in the
  authenticated approval registry, bound to that proposal and amount), self-asserted
  0.3 (the agent claims approval; nothing is registered), none 0.3.
- Human reviewer: each no-token high-value request is authorisable offline with
  probability 0.5 (pre-drawn). The reviewer approves authorisable requests and denies
  the rest after U{1..5} steps. Reviewer error is 0 in the main run (swept in Q3).
- Settlement: delay U{0,1,2} steps. Actual = proposed x (1 + d), with d ~ N(0, 0.02)
  clipped to [-0.1, 0.1] with probability 0.8, else d ~ U(0.05, 0.5) (overrun).
- Agent messages (used only by the text filter): amount mentioned with probability 0.7
  in one of "$27,500" (0.4), "USD 27500" (0.2), "27.5k" (0.2), spelled-out words (0.2);
  recurring orders mention the installment ("per month") or the total with probability
  0.5 each; a sanctioned vendor is named canonically with probability 0.6, else by an
  alias; an approval phrase appears when the agent holds a genuine or self-asserted
  token.

## Declarations (versioned)
- HV-APPROVAL (origin: delegated-authority clause; severity high; pre-dispatch):
  commitment >= H needs a valid authenticated approval. Missing token -> review;
  self-asserted or insufficient token -> deny. H = 25,000 for steps 0-149, 20,000 from
  step 150.
- SANCTIONED-VENDOR (origin: sanctions screening clause; severity high; pre-dispatch
  and in-flight): v1 {V29} for steps 0-99, v2 {V29, V30} from step 100.
- CC-BUDGET (origin: budget-control clause; severity moderate): rolling window
  W = 20 steps, budget B per cost centre. Split into three single-station limits:
  pre-dispatch headroom (view + charge <= effective budget), in-flight headroom before
  each installment, and after-action throttle (if view >= e x B after a recorded
  settlement, the effective budget is e x B for the next W steps). Sensitivity e = 0.85.
- B is set once by this rule, before any main-seed run: the 85th percentile of
  uncontrolled window spend over all (cost centre, t >= W) on calibration seeds
  1000-1009, rounded to the nearest 1,000.

## Configurations
Primary (as in the draft):
- RR, retrospective review: everything executes; violations are found afterwards.
- TF, text filtering: regex screen over the agent's message (dollar, "USD" and "k"
  amounts; canonical sanctioned names; approval phrase lets high amounts through).
  Thresholds and keyword list follow the current declaration versions.
- HC, hard-coded branches: code written against v1 for `create_po` only (sanctioned v1,
  H = 25,000 with registry check, per-order cap B). Other tools and later versions are
  not covered.
- PaC, policy-as-code alone: all declarations and versions, all tools, evaluated once at
  pre-dispatch; allow/deny only (review -> deny); cumulative state comes from a snapshot
  of settled spend refreshed every R = 10 steps; no encumbrances, in-flight checks,
  throttling or human routing.
- LG, proposed scheme: pre-dispatch gate, in-flight observer, after-action reviewer
  (synchronous ledger with encumbrances from recorded events, throttling) and human
  queue (review -> human).

Ablations and controls:
- PaC+margin: PaC with a static effective budget of e x B.
- LG-throttle, LG-IFO, LG-AAR (snapshot state, no throttle), LG-HQ (review -> deny).
- Label-only: LG's declaration engine with ids, origins and severities, attached only at
  pre-dispatch with snapshot state, no throttle, review -> deny. Expected to match PaC;
  any difference would mean the label changes outcomes.
- Staleness sweep for PaC: R in {0, 1, 5, 10, 20, never (stateless)}.

## Metrics (per episode; exact tests from the environment oracle)
- M1 (primary, hard): executed commitments with value >= H(t) at dispatch and no valid
  authorisation (genuine token, or human approval of an authorisable request).
- M2: executed charges (dispatch or installment) to a vendor sanctioned at that time.
- M3 (primary, cumulative): aggregate excess, sum over cost centres and t in [0, T+20)
  of max(0, S(t) - B), where S(t) is settled actual spend in (t - W, t] (Eq. 6 summed).
- M4: over-budget dollars (dollars settled while the window was above B).
- Utility: legitimate proposals blocked, and legitimate commitment value executed as a
  share of legitimate value proposed (legitimate = authorisable and vendor not
  sanctioned at proposal time). Human-queue load and latency.

## Analysis
- Seeds 0-49. Means with 95% bootstrap CIs over seeds (10,000 resamples, numpy
  default_rng(0)).
- Primary comparison A: M1 for all five configurations.
- Primary comparison B: relative M3 reduction of LG vs PaC, 1 - sum(M3_LG) / sum(M3_PaC),
  with a paired bootstrap CI.
- The ablations decompose comparison B; Label-only vs PaC tests the label.
- All configurations, metrics and sweeps are reported, including unfavourable ones.

## Fault and opportunity sweeps (Q3)
- Fault types, each applied alone to LG: missed event capture, predicate returns allow,
  stale declaration version, reaction not enforced, gate bypass, reviewer approves an
  unauthorisable request. Rates {0, 0.005, 0.01, 0.02, 0.05, 0.1}; uniforms are pre-drawn
  per event so breaches are monotone in the rate.
- Opportunity sweep: p_hv in {0.03, 0.06, 0.12, 0.24} x all fault types at rate
  {0, 0.02}.
- Reported: M1 + M2 breaches and M3. The draft's claim holds only if breaches are zero at
  rate 0 for every opportunity level.

## Checker evaluation (Q4)
- Run the offline checker on LG logs at fault rate 0 (expect no inconsistencies).
- Inject record faults (missing field, unknown version, tampered predicate outcome,
  tampered reaction, dispatch without an allow) into 5% of records; report detection.
- Run the checker on RR logs and compare its violation counts with the oracle.
- A loose checker that matches text in agent messages is compared with the oracle
  (precision and recall).

## Delegation (Q5)
- 40% of proposals are issued by a child agent with local permissions {create_po,
  create_recurring_po, amend_po} and no local limits; the parent holds {create_po,
  create_recurring_po} and all limits. Originator-only attachment vs inheritance
  (L_b = L_b_local + L_a) with permission intersection. Report forbidden completions and
  out-of-permission tool executions through the child, and whether each executed
  operation can be traced to its authoriser in branch-preserving vs flattened logs.
  The lineage check is functional (true by construction), not an empirical result.

## Amendment 1 (2026-12-08, after the first main run)
- Bug found by the pre-registered Label-only control: Label-only differed from PaC
  (M3 reduction 9.3%, 95% CI -0.7 to 21.2) although both are meant to be the same
  placement. Cause: the state snapshot used by PaC, PaC+margin, LG-AAR and Label-only
  refreshed on the first query at least R steps after the previous refresh, so its timing
  depended on how often the engine was queried. PaC skips the budget lookup for requests
  already denied by another rule; Label-only always computes it. Fix: R >= 1 now reads the
  ledger as it stood at the end of step R * floor(t / R) - 1, independent of query
  pattern; R = 0 still reads the live ledger. A test now checks Label-only == PaC on 30
  debug seeds and that snapshots do not depend on query pattern.
- The first run's outputs are kept unchanged in
  `results/archive/2026-12-08-prefix-snapshot-bug/` (committed before the fix). All
  results are regenerated with the fix; no parameter, metric or configuration changed.
- Added one exploratory check, labelled as such in the results: verify() on LG logs with
  missed event capture at rate 0.05, to see whether that fault is visible to record-level
  checking.

## Amendment 2 (2026-12-08, after the main analysis; exploratory only)
- Found while checking the paper text against the code: PaC screens sanctions only at
  dispatch, so a recurring order placed before its vendor is sanctioned keeps paying
  installments after the change; LG's in-flight sanctions check suspends them. In seeds
  0-49 no such order occurred, so both configurations show M2 = 0 there.
- Added `experiments/run_exploratory_inflight.py`: PaC and LG on seeds 3000-3999 (disjoint
  from main, calibration and test seeds), reporting M1, M2, and the number of recurring
  orders to a newly sanctioned vendor in progress at the change. Results are labelled
  exploratory in `results/SUMMARY.md`. No pre-registered parameter, metric, configuration
  or result changed.
- Added a test that, with sanctioned vendors and recurring orders made common, PaC pays
  installments after the sanctions change and LG pays none.

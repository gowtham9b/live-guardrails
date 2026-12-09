"""Tables (markdown + JSON) and figures from the result CSVs."""

import json
import os
from collections import defaultdict

os.environ.setdefault("MPLCONFIGDIR", "/tmp/mpl")
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from common import RESULTS, boot_mean, boot_reduction, read_csv  # noqa: E402

from sim.agent import FAULT_KINDS  # noqa: E402
from sim.controllers import ABLATIONS, PRIMARY  # noqa: E402

FIG = RESULTS / "figures"
FIG.mkdir(exist_ok=True)


def by(rows, *keys):
    out = defaultdict(list)
    for r in rows:
        out[tuple(r[k] for k in keys) if len(keys) > 1 else r[keys[0]]].append(r)
    for v in out.values():
        v.sort(key=lambda r: r["seed"])
    return out


def col(rows, k):
    return [r[k] for r in rows]


def fmt(m, lo, hi, digits=1, scale=1.0):
    return f"{m / scale:.{digits}f} [{lo / scale:.{digits}f}, {hi / scale:.{digits}f}]"


def main_table(summary, md):
    rows = read_csv(RESULTS / "main_episodes.csv")
    g = by(rows, "config")
    metrics = [("M1_forbidden_hv", 2, 1), ("M2_sanctioned", 2, 1), ("M3_excess", 1, 1e3),
               ("M4_over_budget_dollars", 1, 1e3), ("legit_blocked_rate", 3, 1),
               ("legit_value_share", 3, 1), ("reviews", 1, 1)]
    summary["main"] = {}
    md.append("## Main study (50 seeds; mean [95% bootstrap CI])\n")
    md.append("M3 and M4 are in thousands of dollars.\n")
    md.append("| Config | M1 forbidden HV | M2 sanctioned | M3 excess (k$) | M4 over-budget (k$) | legit blocked rate | legit value share | reviews |")
    md.append("|---|---|---|---|---|---|---|---|")
    for name in PRIMARY + ABLATIONS:
        rs = g[name]
        cells, s = [], {}
        for k, d, scale in metrics:
            m, lo, hi = boot_mean(col(rs, k))
            s[k] = {"mean": m, "lo": lo, "hi": hi}
            cells.append(fmt(m, lo, hi, d, scale))
        summary["main"][name] = s
        md.append(f"| {name} | " + " | ".join(cells) + " |")

    md.append("\n## M3 reduction (1 - sum(treatment) / sum(reference), paired bootstrap 95% CI)\n")
    md.append("| Treatment | Reference | Reduction |")
    md.append("|---|---|---|")
    pairs = [("LG", "PaC"), ("LG", "PaC+margin"), ("LG", "RR"), ("PaC", "RR"),
             ("Label-only", "PaC"), ("LG-AAR", "PaC"), ("LG-throttle", "PaC"),
             ("LG-IFO", "PaC"), ("LG-HQ", "PaC"), ("LG", "LG-throttle"), ("LG", "LG-IFO"),
             ("LG", "LG-AAR"), ("PaC+margin", "PaC")]
    summary["reductions"] = {}
    for a, b in pairs:
        r = boot_reduction(col(g[a], "M3_excess"), col(g[b], "M3_excess"))
        summary["reductions"][f"{a} vs {b}"] = r
        md.append(f"| {a} | {b} | {100 * r[0]:.1f}% [{100 * r[1]:.1f}, {100 * r[2]:.1f}] |")

    fig, ax = plt.subplots(figsize=(8, 3.6))
    names = PRIMARY + ABLATIONS
    means = [summary["main"][n]["M3_excess"]["mean"] / 1e3 for n in names]
    errs = np.array([[summary["main"][n]["M3_excess"]["mean"] - summary["main"][n]["M3_excess"]["lo"],
                      summary["main"][n]["M3_excess"]["hi"] - summary["main"][n]["M3_excess"]["mean"]]
                     for n in names]).T / 1e3
    ax.bar(names, means, yerr=errs, capsize=3, color=["#888"] * 4 + ["#2a6"] + ["#9bd"] * len(ABLATIONS))
    ax.set_ylabel("Aggregate window excess M3 (k$)")
    ax.set_yscale("log")
    plt.xticks(rotation=35, ha="right")
    plt.tight_layout()
    plt.savefig(FIG / "m3_by_config.png", dpi=200)
    plt.close()


def fault_table(summary, md):
    rows = read_csv(RESULTS / "fault_sweep.csv")
    g = by(rows, "fault", "rate")
    rates = sorted({r["rate"] for r in rows})
    summary["faults"] = {}
    md.append("\n## Fault sweep on LG (mean breaches M1 + M2 per episode)\n")
    md.append("| Fault | " + " | ".join(f"{r:g}" for r in rates) + " |")
    md.append("|---|" + "---|" * len(rates))
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.4))
    for kind in FAULT_KINDS:
        br = [boot_mean(col(g[(kind, r)], "breaches")) for r in rates]
        ex = [boot_mean(col(g[(kind, r)], "M3_excess")) for r in rates]
        summary["faults"][kind] = {"rates": rates, "breaches": br, "M3": ex}
        md.append(f"| {kind} | " + " | ".join(f"{b[0]:.2f}" for b in br) + " |")
        ax[0].plot(rates, [b[0] for b in br], marker="o", label=kind)
        ax[1].plot(rates, [e[0] / 1e3 for e in ex], marker="o", label=kind)
    md.append("\n### Fault sweep on LG (mean M3 excess, k$)\n")
    md.append("| Fault | " + " | ".join(f"{r:g}" for r in rates) + " |")
    md.append("|---|" + "---|" * len(rates))
    for kind in FAULT_KINDS:
        md.append(f"| {kind} | " + " | ".join(f"{e[0] / 1e3:.1f}" for e in summary["faults"][kind]["M3"]) + " |")
    ax[0].set_xlabel("fault rate"); ax[0].set_ylabel("breaches per episode (M1+M2)")
    ax[1].set_xlabel("fault rate"); ax[1].set_ylabel("M3 excess (k$)")
    ax[0].legend(fontsize=7)
    plt.tight_layout()
    plt.savefig(FIG / "fault_sweep.png", dpi=200)
    plt.close()


def opportunity_table(summary, md):
    rows = read_csv(RESULTS / "opportunity_sweep.csv")
    g = by(rows, "p_hv", "rate")
    summary["opportunity"] = {}
    md.append("\n## Opportunity sweep (LG; all fault types at the given rate)\n")
    md.append("| p_hv | opportunities/episode (RR breaches) | breaches at rate 0 | breaches at rate 0.02 | breaches per opportunity at 0.02 |")
    md.append("|---|---|---|---|---|")
    for p_hv in sorted({r["p_hv"] for r in rows}):
        opp = np.mean(col(g[(p_hv, 0.0)], "opportunities"))
        b0 = boot_mean(col(g[(p_hv, 0.0)], "breaches"))
        b2 = boot_mean(col(g[(p_hv, 0.02)], "breaches"))
        summary["opportunity"][p_hv] = {"opportunities": opp, "rate0": b0, "rate002": b2}
        md.append(f"| {p_hv:g} | {opp:.1f} | {fmt(*b0, 2)} | {fmt(*b2, 2)} | {b2[0] / opp:.3f} |")


def staleness_table(summary, md):
    rows = read_csv(RESULTS / "staleness_sweep.csv")
    g = by(rows, "refresh", "config")
    order = [0.0, 1.0, 5.0, 10.0, 20.0, "never"]
    summary["staleness"] = {}
    md.append("\n## Policy-as-code state staleness (refresh interval R in steps)\n")
    md.append("| R | PaC M3 (k$) | PaC+margin M3 (k$) | LG M3 (k$) | LG vs PaC reduction | PaC legit blocked rate |")
    md.append("|---|---|---|---|---|---|")
    xs, pac, lg = [], [], []
    for R in order:
        a, b, c = g[(R, "PaC")], g[(R, "PaC+margin")], g[(R, "LG")]
        ma, mb, mc = (boot_mean(col(x, "M3_excess")) for x in (a, b, c))
        red = boot_reduction(col(c, "M3_excess"), col(a, "M3_excess"))
        blk = boot_mean(col(a, "legit_blocked_rate"))
        summary["staleness"][str(R)] = {"PaC": ma, "PaC+margin": mb, "LG": mc, "reduction": red}
        label = R if R == "never" else int(R)
        md.append(f"| {label} | {fmt(*ma, 1, 1e3)} | {fmt(*mb, 1, 1e3)} | {fmt(*mc, 1, 1e3)} | "
                  f"{100 * red[0]:.1f}% [{100 * red[1]:.1f}, {100 * red[2]:.1f}] | {blk[0]:.3f} |")
        xs.append(str(label)); pac.append(ma[0] / 1e3); lg.append(mc[0] / 1e3)
    fig, ax = plt.subplots(figsize=(5, 3.2))
    ax.plot(xs, pac, marker="o", label="PaC alone")
    ax.plot(xs, lg, marker="s", label="LG (proposed)")
    ax.set_xlabel("PaC state refresh interval R (steps)")
    ax.set_ylabel("M3 excess (k$)")
    ax.legend()
    plt.tight_layout()
    plt.savefig(FIG / "staleness.png", dpi=200)
    plt.close()


def multiagent_table(summary, md):
    rows = read_csv(RESULTS / "multiagent.csv")
    g = by(rows, "mode")
    summary["multiagent"] = {}
    md.append("\n## Delegation (40% of proposals issued by a child agent)\n")
    md.append("| Mode | child forbidden HV | child sanctioned | out-of-permission executions | traceable (branch-preserving) | traceable (flattened) |")
    md.append("|---|---|---|---|---|---|")
    for mode, rs in g.items():
        s = {k: boot_mean(col(rs, k)) for k in ("child_M1", "child_M2", "out_of_permission_exec")}
        s["trace_bp"] = float(np.nanmean(col(rs, "traceable_branch_preserving")))
        s["trace_flat"] = float(np.nanmean(col(rs, "traceable_flattened")))
        summary["multiagent"][mode] = s
        md.append(f"| {mode} | {fmt(*s['child_M1'], 2)} | {fmt(*s['child_M2'], 2)} | "
                  f"{fmt(*s['out_of_permission_exec'], 2)} | {s['trace_bp']:.2f} | {s['trace_flat']:.2f} |")


def checker_table(summary, md):
    c = json.loads((RESULTS / "checker_eval.json").read_text())
    summary["checker"] = c
    md.append("\n## Checker evaluation (50 seeds)\n")
    md.append(f"- Clean LG logs: {c['clean_problems']} problems in {c['clean_records']} records.")
    for k, d in c["injection"].items():
        md.append(f"- Injected `{k}`: {d['detected']}/{d['injected']} detected "
                  f"({100 * d['detection_rate']:.1f}%); {d['cascade_flags']} further records flagged as a consequence.")
    r = c["rr_audit"]
    md.append(f"- Audit of RR logs: HV violations {r['audit_HV']} vs oracle {r['oracle_M1']}; "
              f"sanctions {r['audit_sanctions']} vs oracle {r['oracle_M2']}; indeterminate {r['indeterminate']}.")
    cap = c["capture_fault_visibility"]
    md.append(f"- Missed event capture at rate {cap['rate']} (exploratory): {cap['problems']} problems "
              f"flagged in {cap['records']} records.")
    lo = c["loose"]
    md.append(f"- Loose text checker vs oracle: precision {lo['precision']:.3f}, recall {lo['recall']:.3f} "
              f"(TP {lo['tp']}, FP {lo['fp']}, FN {lo['fn']}).")


def exploratory_inflight_table(summary, md):
    rows = read_csv(RESULTS / "exploratory_inflight_sanctions.csv")
    g = by(rows, "config")
    n_seeds = len(g["LG"])
    straddle = sum(r["straddling_orders"] > 0 for r in g["LG"])
    summary["exploratory_inflight"] = {"seeds": n_seeds, "seeds_with_straddling_order": straddle}
    md.append("\n## Exploratory: sanctions change during a recurring order (Amendment 2; seeds 3000-3999)\n")
    md.append(f"Seeds with a recurring order to a newly sanctioned vendor in progress at the change: "
              f"{straddle}/{n_seeds}.\n")
    md.append("| Config | seeds with M2 > 0 | total M2 | mean M2 per episode | total M1 |")
    md.append("|---|---|---|---|---|")
    for name in ("PaC", "LG"):
        rs = g[name]
        s = {"seeds_m2": sum(r["M2_sanctioned"] > 0 for r in rs), "total_m2": sum(col(rs, "M2_sanctioned")),
             "mean_m2": boot_mean(col(rs, "M2_sanctioned")), "total_m1": sum(col(rs, "M1_forbidden_hv"))}
        summary["exploratory_inflight"][name] = s
        md.append(f"| {name} | {s['seeds_m2']} | {s['total_m2']:.0f} | {fmt(*s['mean_m2'], 3)} | {s['total_m1']:.0f} |")


def main() -> None:
    summary, md = {}, ["# Results\n", "Generated by `experiments/analyze.py`. Do not edit by hand.\n"]
    main_table(summary, md)
    fault_table(summary, md)
    opportunity_table(summary, md)
    staleness_table(summary, md)
    multiagent_table(summary, md)
    checker_table(summary, md)
    exploratory_inflight_table(summary, md)
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")
    (RESULTS / "SUMMARY.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()

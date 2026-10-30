"""Static figures: per-seed observations, means and population standard deviations."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter


STRATEGIES = ("fixed_glance", "evidence")
LABELS = ("Fixed glance", "Evidence")
COLORS = ("#4B6479", "#148B83")


def metric_axis(axis, group, name, title, percent=False):
    statistics = {entry["strategy"]: entry["metrics"][name] for entry in group["strategies"]}
    axis.set_title(title, loc="left", fontweight="bold", pad=15)
    axis.set_xticks([0, 1])
    axis.set_xticklabels(LABELS)
    axis.set_xlim(-0.5, 1.5)
    axis.set_axisbelow(True)
    axis.grid(axis="y", alpha=0.2)
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    if percent:
        available = [stats for stats in statistics.values() if stats["status"] == "ok"]
        lower = min((stats["mean"] - stats["stddev"] for stats in available), default=0)
        upper = max((stats["mean"] + stats["stddev"] for stats in available), default=1)
        axis.set_ylim(min(-0.06, lower - 0.05), max(1.12, upper + 0.12))
        axis.yaxis.set_major_formatter(PercentFormatter(1))
    else:
        axis.set_ylabel("Tool calls / item (before emit_evidence)")
    if group["pairing"]["status"] != "paired":
        axis.text(0.5, 0.5, "A/B comparison unavailable\nInputs are unpaired or unverified",
                  transform=axis.transAxes, ha="center", va="center", color="#9A482D")
        return
    for index, strategy in enumerate(STRATEGIES):
        values = [run["metrics"][name]["value"] for run in group["runs"]
                  if run["strategy"] == strategy and run["metrics"][name]["status"] == "ok"]
        stats = statistics.get(strategy)
        if stats is None or stats["status"] != "ok":
            axis.text(index, 0.5, "Unavailable", ha="center", transform=axis.get_xaxis_transform())
            continue
        offsets = [0] if len(values) == 1 else [-0.08 + 0.16 * i / (len(values) - 1) for i in range(len(values))]
        axis.scatter([index + offset for offset in offsets], values, color=COLORS[index], alpha=0.45, s=35)
        axis.errorbar(index, stats["mean"], yerr=stats["stddev"], fmt="D", color=COLORS[index],
                      capsize=7, markersize=7, linewidth=2)
        label = "{:.1%}".format(stats["mean"]) if percent else "{:.2f}".format(stats["mean"])
        axis.annotate(label + " (n={})".format(len(values)), (index, stats["mean"] + stats["stddev"]),
                      xytext=(0, 12), textcoords="offset points", ha="center", fontsize=10)
    if not percent:
        upper = max((stats["mean"] + stats["stddev"] for stats in statistics.values()
                     if stats["status"] == "ok"), default=1)
        axis.set_ylim(0, max(1, upper * 1.30))


def render_group(group, directory):
    directory.mkdir(parents=True, exist_ok=False)
    mode = group["mode"]
    heading = "MOCK INPUTS - NOT SIMULATION RESULTS" if mode == "mock" else mode.upper() + " (declared mode)"
    version = group["algorithm_version"]
    footer = "Dots: individual seeds | Diamonds: means | Error bars: population SD (not confidence intervals)"
    paths = []
    for name in ("confirmation_rates", "tool_calls"):
        if name == "confirmation_rates":
            figure, axes = plt.subplots(1, 2, figsize=(10, 5))
            metric_axis(axes[0], group, "inspection_coverage_rate", "L1/L2 confirmation coverage", True)
            metric_axis(axes[1], group, "over_escalation_rate", "Extra L3 on resolvable items", True)
        else:
            figure, axis = plt.subplots(figsize=(8, 5))
            metric_axis(axis, group, "avg_tool_calls", "Evidence acquisition cost")
        figure.suptitle(heading, fontsize=13, fontweight="bold", color="#9A482D" if mode == "mock" else "#243B53")
        figure.text(0.5, 0.92, version + " | group " + group["group_id"], ha="center", fontsize=9)
        figure.text(0.5, 0.02, footer, ha="center", fontsize=8)
        figure.tight_layout(rect=(0, 0.05, 1, 0.90))
        path = directory / (name + ".png")
        figure.savefig(path, dpi=180)
        plt.close(figure)
        paths.append(path)
    return paths

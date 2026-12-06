"""Draw the README charts from the saved evaluation results.

Inputs (produced by the evaluation scripts, run from Back-end/):
  docs/results/classifier_results.json   <- python -m scripts.evaluate_classifiers
  docs/results/sentiment_results.json    <- python -m scripts.evaluate_sentiment
  docs/results/rss_drift_results.json    <- python -m scripts.evaluate_rss_drift  (optional)

Outputs: PNGs in docs/images/.  Needs matplotlib (pip install matplotlib).
Run from the repo root:  python scripts/make_readme_charts.py
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "docs" / "results"
IMAGES = ROOT / "docs" / "images"

BLUE, ORANGE, GRAY = "#2a78d6", "#eb6834", "#7a7a7a"
INK, MUTED, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"
BLUES = LinearSegmentedColormap.from_list("blues", ["#f4f8fd", "#a9c8ef", BLUE, "#123f78"])

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
    "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "axes.titleweight": "bold",
    "axes.titlesize": 12, "axes.titlelocation": "left", "axes.titlepad": 12,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False,
    "figure.dpi": 150, "savefig.bbox": "tight", "savefig.facecolor": "white",
})


def _save(fig, name):
    IMAGES.mkdir(parents=True, exist_ok=True)
    fig.savefig(IMAGES / name)
    plt.close(fig)
    print("wrote", IMAGES / name)


def _heatmap(ax, matrix, row_labels, col_labels, fmt, vmax=None, blank_diagonal=False):
    m = np.asarray(matrix, dtype=float)
    shown = np.ma.masked_where(np.eye(*m.shape, dtype=bool), m) if blank_diagonal else m
    cmap = BLUES.copy()
    cmap.set_bad("#efefef")
    ax.imshow(shown, cmap=cmap, vmin=0, vmax=vmax if vmax is not None else m.max())
    ax.set_xticks(range(len(col_labels)), col_labels)
    ax.set_yticks(range(len(row_labels)), row_labels)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    hi = (vmax if vmax is not None else m.max()) * 0.55
    for i in range(m.shape[0]):
        for j in range(m.shape[1]):
            if blank_diagonal and i == j:
                continue
            ax.text(j, i, fmt(m[i, j]), ha="center", va="center", fontsize=10,
                    color="white" if m[i, j] > hi else INK)


# ------------------------------------------------------------------ classifiers
def classifier_charts():
    path = RESULTS / "classifier_results.json"
    if not path.exists():
        print("skip classifier charts (no", path.name, ")")
        return
    d = json.loads(path.read_text())
    keys = list(d["models"])
    names = [d["models"][k]["name"].replace("Support Vector Machine", "SVM (linear)") for k in keys]

    # 1. comparison: 5-fold CV macro F1 (mean ± std), as distributed vs deduplicated
    fig, ax = plt.subplots(figsize=(7, 3.2))
    y = np.arange(len(keys))
    for off, (label, src, color) in zip((-0.12, 0.12), [
        (f"As distributed ({d['n_articles']:,} articles)", d["models"], BLUE),
        (f"Duplicates removed ({d['deduplicated']['n_articles']:,})", d["deduplicated"]["models"], ORANGE),
    ]):
        mean = [src[k]["cv"]["f1_macro_mean"] for k in keys]
        std = [src[k]["cv"]["f1_macro_std"] for k in keys]
        ax.errorbar(mean, y + off, xerr=std, fmt="o", ms=8, color=color, ecolor=color, elinewidth=2,
                    capsize=0, label=label, markeredgecolor="white", markeredgewidth=1.5)
        for m, sd, yy in zip(mean, std, y + off):
            ax.text(m + sd + 0.0006, yy, f"{m:.3f}", ha="left", va="center", fontsize=8.5, color=MUTED)
    ax.set_yticks(y, names)
    ax.invert_yaxis()
    ax.set_xlim(0.95, 1.0)
    ax.set_ylim(len(keys) - 0.5, -0.5)
    ax.set_xlabel("Macro F1, 5-fold cross-validation (mean ± 1 std). Axis starts at 0.95.")
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.legend(loc="lower left", frameon=False, fontsize=9, ncol=2, bbox_to_anchor=(0, -0.42))
    ax.set_title("News category classifiers on BBC News")
    _save(fig, "classifier_comparison.png")

    # 2. confusion matrix of the model with the best hold-out macro F1
    best = max(keys, key=lambda k: d["models"][k]["holdout"]["f1_macro"])
    h = d["models"][best]["holdout"]
    fig, ax = plt.subplots(figsize=(5.2, 4.4))
    _heatmap(ax, h["confusion_matrix"], d["classes"], d["classes"], lambda v: f"{int(v)}")
    ax.set_xlabel("Predicted category")
    ax.set_ylabel("True category")
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    ax.set_title(f"{d['models'][best]['name']}: hold-out confusion matrix\n"
                 f"{d['n_test']} test articles, accuracy {h['accuracy']:.1%}, {h['errors']} errors",
                 fontsize=11)
    _save(fig, "confusion_matrix.png")


# ------------------------------------------------------------------ sentiment
def sentiment_charts():
    path = RESULTS / "sentiment_results.json"
    if not path.exists():
        print("skip sentiment charts (no", path.name, ")")
        return
    d = json.loads(path.read_text())
    models = [m for m in d["models"] if m != "Consensus"]
    labels = d["labels"]

    # 3. accuracy and macro F1 vs human labels
    shown = models + ["Consensus"]
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    x = np.arange(len(shown))
    w = 0.36
    for off, metric, label, color in [(-w / 2 - 0.01, "accuracy", "Accuracy", BLUE),
                                      (w / 2 + 0.01, "f1_macro", "Macro F1", ORANGE)]:
        vals = [d["models"][m][metric] for m in shown]
        ax.bar(x + off, vals, w, color=color, label=label)
        for xx, v in zip(x + off, vals):
            ax.text(xx, v + 0.015, f"{v:.2f}", ha="center", fontsize=9, color=MUTED)
    majority = max(d["label_counts"].values()) / d["n_sentences"]
    ax.axhline(majority, color=GRAY, lw=1, ls="--")
    ax.text(len(shown) - 0.5, majority + 0.015, f"always 'neutral' = {majority:.2f} accuracy",
            ha="right", fontsize=8.5, color=MUTED)
    ax.set_xticks(x, shown)
    ax.set_ylim(0, 1)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    ax.tick_params(axis="x", length=0)
    ax.legend(frameon=False, loc="upper left", ncol=2)
    ax.set_title(f"Sentiment vs human labels ({d['n_sentences']:,} financial news sentences)")
    _save(fig, "sentiment_accuracy.png")

    # 4. agreement matrix: models and human labels, % of sentences with the same label
    parties = models + ["Human"]
    n = len(parties)
    agree = np.eye(n)
    for key, v in d["pairwise_agreement"].items():
        a, b = key.split("|")
        i, j = parties.index(a), parties.index(b)
        agree[i, j] = agree[j, i] = v["percent"]
    for i, m in enumerate(models):
        agree[i, -1] = agree[-1, i] = d["models"][m]["accuracy"]
    fig, ax = plt.subplots(figsize=(1.4 * n + 1.6, 1.2 * n + 1.2))
    _heatmap(ax, agree, parties, parties, lambda v: f"{v:.0%}", vmax=1, blank_diagonal=True)
    ax.set_title("How often two raters give the same label", fontsize=11)
    _save(fig, "sentiment_agreement.png")

    # 5. confusion matrices vs human, one per model
    fig, axes = plt.subplots(1, len(models), figsize=(3.6 * len(models), 3.5))
    axes = np.atleast_1d(axes)
    for ax, m in zip(axes, models):
        cm = np.asarray(d["models"][m]["confusion_matrix"], dtype=float)
        rows = cm / cm.sum(axis=1, keepdims=True)
        _heatmap(ax, rows, labels, labels, lambda v: f"{v:.0%}", vmax=1)
        ax.set_title(m, fontsize=11)
        ax.set_xlabel("Model says")
    axes[0].set_ylabel("Humans say")
    for ax in axes[1:]:
        ax.set_yticklabels([])
    fig.suptitle("Where each model's labels go (row = human label, % of that row)",
                 x=0.02, ha="left", fontweight="bold", fontsize=12, y=1.04)
    _save(fig, "sentiment_confusion.png")

    # 6. neutral threshold sweep
    sw = d["threshold_sweep"]
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    for m, color in zip(sw["f1_macro"], [BLUE, ORANGE]):
        ax.plot(sw["thresholds"], sw["f1_macro"][m], color=color, lw=2, marker="o", ms=5, label=m)
    ax.axvline(d["app_threshold"], color=GRAY, lw=1, ls="--")
    ax.text(d["app_threshold"] + 0.008, ax.get_ylim()[0] + 0.01, "app default", fontsize=8.5, color=MUTED)
    ax.set_xlabel("|score| needed to call a sentence positive or negative")
    ax.set_ylabel("Macro F1")
    ax.grid(color=GRID)
    ax.set_axisbelow(True)
    ax.legend(frameon=False)
    ax.set_title("Effect of the neutral cut-off (lexicon models)")
    _save(fig, "sentiment_threshold.png")


# ------------------------------------------------------------------ live RSS drift
def rss_drift_chart():
    path = RESULTS / "rss_drift_results.json"
    if not path.exists():
        print("skip RSS drift chart (no", path.name, ")")
        return
    d = json.loads(path.read_text())
    cats = d["classes"]
    fig, ax = plt.subplots(figsize=(5.2, 4.4))
    _heatmap(ax, d["confusion_matrix"], cats, cats, lambda v: f"{int(v)}")
    ax.set_xlabel("Predicted category")
    ax.set_ylabel("BBC RSS section")
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    ax.set_title(f"{d['models'][d['best_model']]['name']} trained on 2004-05 BBC articles\n"
                 f"tested on {d['n_items']} live BBC RSS items ({d['fetched_on']})\n"
                 f"accuracy {d['accuracy']:.1%}, macro F1 {d['f1_macro']:.2f}", fontsize=11)
    _save(fig, "rss_drift_confusion.png")

    # accuracy on three test sets: full BBC articles, BBC cut to RSS length, live RSS
    keys = list(d["models"])
    names = [d["models"][k]["name"].replace("Support Vector Machine", "SVM (linear)") for k in keys]
    sets = [("bbc_full", f"BBC 2004-05, full article (~{d['mean_words']['bbc_full']:.0f} words)", BLUE),
            ("bbc_short", f"BBC 2004-05, headline + 1st sentence (~{d['mean_words']['bbc_short']:.0f})", ORANGE),
            ("live_rss", f"Live BBC RSS, {d['fetched_on']} (~{d['mean_words']['live_rss']:.0f})", GRAY)]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    x = np.arange(len(keys))
    w = 0.26
    for i, (k, label, color) in enumerate(sets):
        vals = [d["models"][m][k]["accuracy"] for m in keys]
        xs = x + (i - 1) * (w + 0.02)
        ax.bar(xs, vals, w, color=color, label=label)
        for xx, v in zip(xs, vals):
            ax.text(xx, v + 0.015, f"{v:.0%}", ha="center", fontsize=8.5, color=MUTED)
    ax.set_xticks(x, names)
    ax.set_ylim(0, 1.08)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0], ["0%", "25%", "50%", "75%", "100%"])
    ax.set_ylabel("Accuracy")
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    ax.tick_params(axis="x", length=0)
    ax.legend(frameon=False, fontsize=8.5, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=1)
    ax.set_title("Short text costs a little; live 2026 headlines cost much more")
    _save(fig, "rss_drift_accuracy.png")


if __name__ == "__main__":
    classifier_charts()
    sentiment_charts()
    rss_drift_chart()

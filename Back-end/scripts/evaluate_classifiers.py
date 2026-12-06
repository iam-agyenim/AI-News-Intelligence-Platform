"""Evaluate the three news classifiers on the BBC News dataset and save the results.

Uses exactly the models the app trains (Pipelines.classification_pipeline.build_model):
  1. the same 80/20 stratified hold-out split as the app (seed 42), with confusion matrices
  2. 5-fold stratified cross-validation, to show how stable the scores are
Both are run twice: on the dataset as distributed, and with its 98 exact duplicate
articles removed (duplicates can land in both train and test and inflate scores).

Run from Back-end/ (after `python -m scripts.download_bbc`):
  python -m scripts.evaluate_classifiers
Writes ../docs/results/classifier_results.json, which scripts/make_readme_charts.py plots.
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score  # noqa: E402
from sklearn.model_selection import StratifiedKFold, train_test_split  # noqa: E402

import config  # noqa: E402
from Pipelines.classification_pipeline import MODEL_NAMES, build_model  # noqa: E402
from utils.dataset_loader import load_bbc_folder  # noqa: E402

OUT = config.PROJECT_ROOT / "docs" / "results" / "classifier_results.json"
SEED = 42


def evaluate(texts: list[str], labels: list[str], classes: list[str], folds: int):
    x_tr, x_te, y_tr, y_te = train_test_split(texts, labels, test_size=0.2, random_state=SEED, stratify=labels)
    skf = StratifiedKFold(n_splits=folds, shuffle=True, random_state=SEED)
    y_all = np.array(labels)
    x_all = np.array(texts, dtype=object)

    results = {}
    for name, display in MODEL_NAMES.items():
        t0 = time.perf_counter()
        model = build_model(name).fit(x_tr, y_tr)
        train_s = time.perf_counter() - t0
        pred = model.predict(x_te)
        per_class = f1_score(y_te, pred, labels=classes, average=None)

        cv_acc, cv_f1 = [], []
        for tr, te in skf.split(x_all, y_all):
            m = build_model(name).fit(list(x_all[tr]), y_all[tr])
            pr = m.predict(list(x_all[te]))
            cv_acc.append(accuracy_score(y_all[te], pr))
            cv_f1.append(f1_score(y_all[te], pr, average="macro"))

        results[name] = {
            "name": display,
            "holdout": {
                "accuracy": round(accuracy_score(y_te, pred), 4),
                "f1_macro": round(f1_score(y_te, pred, average="macro"), 4),
                "errors": int(sum(a != b for a, b in zip(y_te, pred))),
                "f1_per_class": {c: round(float(f), 4) for c, f in zip(classes, per_class)},
                "confusion_matrix": confusion_matrix(y_te, pred, labels=classes).tolist(),
                "train_seconds": round(train_s, 2),
            },
            "cv": {
                "folds": folds,
                "accuracy_mean": round(float(np.mean(cv_acc)), 4),
                "accuracy_std": round(float(np.std(cv_acc)), 4),
                "f1_macro_mean": round(float(np.mean(cv_f1)), 4),
                "f1_macro_std": round(float(np.std(cv_f1)), 4),
            },
        }
        h, c = results[name]["holdout"], results[name]["cv"]
        print(f"{display:<24} hold-out acc {h['accuracy']:.3f}  F1 {h['f1_macro']:.3f}  "
              f"({h['errors']} errors) | {folds}-fold acc {c['accuracy_mean']:.3f} ± {c['accuracy_std']:.3f}")

    return results, len(x_tr), len(x_te)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bbc", type=Path, default=config.DATASETS_DIR / "bbc")
    p.add_argument("--folds", type=int, default=5)
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args()

    records = load_bbc_folder(args.bbc)
    texts = [f"{r['title']}. {r['content']}" for r in records]
    labels = [r["category"] for r in records]
    classes = sorted(set(labels))
    print(f"BBC News: {len(texts)} articles, {len(classes)} classes")

    print("\n== As distributed")
    results, n_tr, n_te = evaluate(texts, labels, classes, args.folds)

    seen, dd_texts, dd_labels = set(), [], []
    for t, y in zip(texts, labels):
        if t not in seen:
            seen.add(t)
            dd_texts.append(t)
            dd_labels.append(y)
    print(f"\n== Deduplicated ({len(texts) - len(dd_texts)} exact duplicates removed)")
    dd_results, dd_tr, dd_te = evaluate(dd_texts, dd_labels, classes, args.folds)

    out = {
        "dataset": "BBC News (Greene & Cunningham, 2006)",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_articles": len(texts),
        "n_train": n_tr,
        "n_test": n_te,
        "classes": classes,
        "class_counts": {c: labels.count(c) for c in classes},
        "seed": SEED,
        "models": results,
        "deduplicated": {
            "n_articles": len(dd_texts),
            "duplicates_removed": len(texts) - len(dd_texts),
            "n_train": dd_tr,
            "n_test": dd_te,
            "class_counts": {c: dd_labels.count(c) for c in classes},
            "models": dd_results,
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2))
    print(f"Saved {args.out}")


if __name__ == "__main__":
    main()

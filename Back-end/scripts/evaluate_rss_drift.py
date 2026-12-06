"""Do classifiers trained on 2004-05 BBC articles still work on today's BBC headlines?

1. Train the three app classifiers on the BBC News training split (same split as the app).
2. Fetch the live BBC section RSS feeds and use each feed's section as the label
   (stories that appear in more than one section feed are dropped as ambiguous).
3. Score each model on three test sets:
     - BBC hold-out, full articles (the usual test)
     - BBC hold-out cut to RSS length (headline + first sentence), to separate the
       effect of short text from the effect of time
     - live RSS items (headline + one-line description)

Run from Back-end/ (needs datasets/bbc and network access):
  python -m scripts.evaluate_rss_drift
Writes ../docs/results/rss_drift_results.json. Only counts and scores are saved, not
the BBC's headlines, so the result file is a dated snapshot.
"""
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

import config  # noqa: E402
from Pipelines.classification_pipeline import MODEL_NAMES, build_model  # noqa: E402
from utils.dataset_loader import load_bbc_folder  # noqa: E402
from utils.rss import BBC_SECTION_FEEDS, fetch_feed, parse_feed  # noqa: E402

OUT = config.PROJECT_ROOT / "docs" / "results" / "rss_drift_results.json"
SEED = 42


def first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0]


def fetch_labelled_items() -> tuple[list[str], list[str], dict]:
    by_url: dict[str, set[str]] = {}
    text_by_url: dict[str, str] = {}
    for section, url in BBC_SECTION_FEEDS.items():
        for item in parse_feed(fetch_feed(url)):
            key = item["url"] or item["title"]
            by_url.setdefault(key, set()).add(section)
            text_by_url[key] = f"{item['title']}. {item['content']}"
    texts, labels = [], []
    for key, sections in by_url.items():
        if len(sections) == 1:
            texts.append(text_by_url[key])
            labels.append(next(iter(sections)))
    stats = {"unique_items": len(by_url), "dropped_multi_section": len(by_url) - len(texts)}
    return texts, labels, stats


def scores(y_true, y_pred, classes) -> dict:
    return {
        "accuracy": round(accuracy_score(y_true, y_pred), 4),
        "f1_macro": round(f1_score(y_true, y_pred, labels=classes, average="macro", zero_division=0), 4),
    }


def main():
    records = load_bbc_folder(config.DATASETS_DIR / "bbc")
    texts = [f"{r['title']}. {r['content']}" for r in records]
    short = [f"{r['title']}. {first_sentence(r['content'])}" for r in records]
    labels = [r["category"] for r in records]
    classes = sorted(set(labels))
    idx_tr, idx_te = train_test_split(np.arange(len(texts)), test_size=0.2, random_state=SEED, stratify=labels)
    y_te = [labels[i] for i in idx_te]

    rss_texts, rss_labels, stats = fetch_labelled_items()
    print(f"Live RSS: {len(rss_texts)} single-section items ({stats['dropped_multi_section']} multi-section dropped)")

    results = {}
    for name, display in MODEL_NAMES.items():
        model = build_model(name).fit([texts[i] for i in idx_tr], [labels[i] for i in idx_tr])
        rss_pred = list(model.predict(rss_texts))
        results[name] = {
            "name": display,
            "bbc_full": scores(y_te, model.predict([texts[i] for i in idx_te]), classes),
            "bbc_short": scores(y_te, model.predict([short[i] for i in idx_te]), classes),
            "live_rss": scores(rss_labels, rss_pred, classes),
            "live_rss_f1_per_class": {c: round(float(f), 4) for c, f in zip(
                classes, f1_score(rss_labels, rss_pred, labels=classes, average=None, zero_division=0))},
            "live_rss_confusion": confusion_matrix(rss_labels, rss_pred, labels=classes).tolist(),
        }
        r = results[name]
        print(f"{display:<24} BBC full {r['bbc_full']['accuracy']:.3f} | BBC short {r['bbc_short']['accuracy']:.3f}"
              f" | live RSS {r['live_rss']['accuracy']:.3f} (F1 {r['live_rss']['f1_macro']:.3f})")

    best = max(results, key=lambda n: results[n]["live_rss"]["f1_macro"])
    words = lambda xs: round(float(np.mean([len(x.split()) for x in xs])), 1)  # noqa: E731
    out = {
        "fetched_on": datetime.now(timezone.utc).date().isoformat(),
        "feeds": BBC_SECTION_FEEDS,
        "classes": classes,
        "n_items": len(rss_texts),
        "items_per_section": dict(sorted(Counter(rss_labels).items())),
        **stats,
        "mean_words": {"bbc_full": words([texts[i] for i in idx_te]), "bbc_short": words([short[i] for i in idx_te]),
                       "live_rss": words(rss_texts)},
        "best_model": best,
        "accuracy": results[best]["live_rss"]["accuracy"],
        "f1_macro": results[best]["live_rss"]["f1_macro"],
        "confusion_matrix": results[best]["live_rss_confusion"],
        "models": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2))
    print(f"Mean words per text: {out['mean_words']}")
    print(f"Saved {OUT}")


if __name__ == "__main__":
    main()

"""How often do the sentiment models agree, and which best matches human labels?

Dataset: Financial PhraseBank v1.0 (Malo et al., 2014), sentences from English financial
news labelled positive / negative / neutral by 16 annotators. Licence CC BY-NC-SA 3.0, so
it is downloaded on demand into datasets/ and not committed. By default we use the
"AllAgree" subset (2,264 sentences where every annotator agreed).

Models: TextBlob and VADER (always), plus the DistilBERT SST-2 transformer when
`transformers` and `torch` are installed (pip install -r requirements-transformers.txt).
Scores are turned into labels exactly as the app does (Pipelines/sentiment_pipeline.py).

Run from Back-end/:   python -m scripts.evaluate_sentiment
Writes ../docs/results/sentiment_results.json, which scripts/make_readme_charts.py plots.
"""
import argparse
import io
import json
import sys
import urllib.request
import zipfile
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, f1_score  # noqa: E402

import config  # noqa: E402
from Pipelines import sentiment_pipeline as sp  # noqa: E402

URL = "https://huggingface.co/datasets/takala/financial_phrasebank/resolve/main/data/FinancialPhraseBank-v1.0.zip"
DATA_DIR = config.DATASETS_DIR / "financial_phrasebank"
OUT = config.PROJECT_ROOT / "docs" / "results" / "sentiment_results.json"
LABELS = ["negative", "neutral", "positive"]
THRESHOLDS = [round(t, 2) for t in np.arange(0.0, 0.55, 0.05)]


def load_phrasebank(agreement: str = "AllAgree") -> tuple[list[str], list[str]]:
    path = DATA_DIR / "FinancialPhraseBank-v1.0" / f"Sentences_{agreement}.txt"
    if not path.exists():
        print(f"Downloading Financial PhraseBank from {URL} …")
        data = urllib.request.urlopen(URL, timeout=60).read()
        zipfile.ZipFile(io.BytesIO(data)).extractall(DATA_DIR)
    texts, labels = [], []
    for line in path.read_text(encoding="latin-1").splitlines():
        sent, sep, label = line.strip().rpartition("@")
        if sep and label in LABELS:
            texts.append(sent.strip())
            labels.append(label)
    return texts, labels


def label_at(score: float, threshold: float) -> str:
    if score >= threshold and score > 0:
        return "positive"
    if score <= -threshold and score < 0:
        return "negative"
    return "neutral"


def distilbert_scores(texts: list[str], batch_size: int = 32) -> list[dict]:
    """Batch DistilBERT SST-2 with plain torch (avoids the numpy bridge, which breaks on
    some torch/numpy combinations), then label with the app's own rule."""
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    name = config.TRANSFORMER_SENTIMENT_MODEL
    tok = AutoTokenizer.from_pretrained(name)
    model = AutoModelForSequenceClassification.from_pretrained(name).eval()
    id2label = model.config.id2label
    results = []
    with torch.no_grad():
        for i in range(0, len(texts), batch_size):
            enc = tok(texts[i:i + batch_size], truncation=True, max_length=256, padding=True, return_tensors="pt")
            probs = torch.softmax(model(**enc).logits, dim=-1)
            conf, idx = probs.max(dim=-1)
            results += [sp.transformer_result(id2label[int(k)], float(c)) for c, k in zip(conf, idx)]
    return results


def score_models(texts: list[str]) -> dict[str, dict]:
    """Return {model: {"scores": [...], "labels": [...]}} using the app's own functions."""
    out = {
        "TextBlob": [sp.textblob_sentiment(t) for t in texts],
        "VADER": [sp.vader_sentiment(t) for t in texts],
    }
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except ImportError:
        print("transformers/torch not installed: skipping DistilBERT")
    else:
        print(f"Scoring with DistilBERT ({config.TRANSFORMER_SENTIMENT_MODEL}) on CPU…")
        out["DistilBERT"] = distilbert_scores(texts)
    return {m: {"scores": [r["score"] for r in rs], "labels": [r["label"] for r in rs]} for m, rs in out.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--agreement", default="AllAgree", choices=["AllAgree", "75Agree", "66Agree", "50Agree"])
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args()

    texts, human = load_phrasebank(args.agreement)
    print(f"Financial PhraseBank ({args.agreement}): {len(texts)} sentences, "
          + ", ".join(f"{lbl} {human.count(lbl)}" for lbl in LABELS))

    preds = score_models(texts)
    models = list(preds)

    # consensus = the app's majority vote over whichever models ran
    consensus = []
    for i in range(len(texts)):
        votes = [preds[m]["labels"][i] for m in models]
        top = max(votes.count(v) for v in set(votes))
        winners = sorted({v for v in votes if votes.count(v) == top})
        avg = sum(preds[m]["scores"][i] for m in models) / len(models)
        consensus.append(winners[0] if len(winners) == 1 else sp._label(avg))

    per_model = {}
    for m, lbls in [*[(m, preds[m]["labels"]) for m in models], ("Consensus", consensus)]:
        per_model[m] = {
            "accuracy": round(accuracy_score(human, lbls), 4),
            "f1_macro": round(f1_score(human, lbls, labels=LABELS, average="macro"), 4),
            "f1_per_class": {c: round(float(f), 4) for c, f in
                             zip(LABELS, f1_score(human, lbls, labels=LABELS, average=None, zero_division=0))},
            "predicted_counts": {c: lbls.count(c) for c in LABELS},
            "confusion_matrix": confusion_matrix(human, lbls, labels=LABELS).tolist(),
        }
        r = per_model[m]
        print(f"{m:<12} accuracy {r['accuracy']:.3f}  macro F1 {r['f1_macro']:.3f}  predicted {r['predicted_counts']}")

    # Fairer to binary models (SST-2 has no neutral class): on sentences humans called
    # positive or negative, does the sign of the model's score match?
    polar = [i for i, y in enumerate(human) if y != "neutral"]
    for m in models:
        hits = [(preds[m]["scores"][i] > 0) == (human[i] == "positive") for i in polar if preds[m]["scores"][i] != 0]
        per_model[m]["polar_sign_accuracy"] = round(float(np.mean(hits)), 4)
        per_model[m]["polar_zero_scores"] = sum(preds[m]["scores"][i] == 0 for i in polar)
        print(f"{m:<12} sign accuracy on {len(polar)} positive/negative sentences: "
              f"{per_model[m]['polar_sign_accuracy']:.3f} ({per_model[m]['polar_zero_scores']} scored exactly 0, skipped)")

    agreement = {}
    for a, b in combinations(models, 2):
        la, lb = preds[a]["labels"], preds[b]["labels"]
        agreement[f"{a}|{b}"] = {
            "percent": round(float(np.mean([x == y for x, y in zip(la, lb)])), 4),
            "cohen_kappa": round(cohen_kappa_score(la, lb), 4),
        }
        print(f"{a} vs {b}: agree {agreement[f'{a}|{b}']['percent']:.1%}, kappa {agreement[f'{a}|{b}']['cohen_kappa']:.3f}")

    all_agree = [i for i in range(len(texts)) if len({preds[m]["labels"][i] for m in models}) == 1]
    all_agree_acc = float(np.mean([preds[models[0]]["labels"][i] == human[i] for i in all_agree])) if all_agree else None
    print(f"All models agree on {len(all_agree) / len(texts):.1%} of sentences; "
          f"accuracy on those: {all_agree_acc:.3f}")

    # Diagnostic: how the neutral cut-off changes macro F1 for the lexicon models (DistilBERT uses a
    # confidence rule instead). Tuned on the same data, so not a fair test score.
    sweep = {
        m: [round(f1_score(human, [label_at(s, t) for s in preds[m]["scores"]], labels=LABELS, average="macro"), 4)
            for t in THRESHOLDS]
        for m in models if m != "DistilBERT"
    }

    out = {
        "dataset": f"Financial PhraseBank v1.0, Sentences_{args.agreement} (Malo et al., 2014)",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_sentences": len(texts),
        "label_counts": {c: human.count(c) for c in LABELS},
        "labels": LABELS,
        "app_threshold": sp.POS_THRESHOLD,
        "n_polar": len(polar),
        "models": per_model,
        "pairwise_agreement": agreement,
        "all_models_agree": {"share": round(len(all_agree) / len(texts), 4),
                             "accuracy_when_agree": round(all_agree_acc, 4) if all_agree_acc is not None else None},
        "threshold_sweep": {"thresholds": THRESHOLDS, "f1_macro": sweep},
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2))
    print(f"Saved {args.out}")


if __name__ == "__main__":
    main()

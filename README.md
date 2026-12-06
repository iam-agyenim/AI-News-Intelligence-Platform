# AI News Intelligence 

A full-stack NLP app for news articles. You give it articles (a CSV file, the BBC News dataset, or live RSS feeds) and it cleans the text, finds people, places and organisations, scores sentiment, sorts each article into a category, groups articles into topics, writes a short summary and makes everything searchable. The results are shown in a React dashboard backed by a FastAPI server.

On top of the app, I measured how well the models actually work:

- **News categories:** three classic classifiers reach **98–99% accuracy** on the BBC News dataset.
- **Sentiment:** TextBlob, VADER and DistilBERT agree with each other on only 26–46% of financial news sentences, and none of them beats the trivial "always neutral" baseline.
- **Live news:** the same classifiers drop to **73–77%** on today's BBC headlines. Short text explains only a small part of that drop.

![Dashboard](docs/images/screenshot_dashboard.png)

| Analyzer: every pipeline step on one article | Models: classifier comparison and confusion matrix |
|---|---|
| ![Analyzer](docs/images/screenshot_analyzer.png) | ![Models page](docs/images/screenshot_models.png) |

---

## Results

All numbers below come from the scripts in `Back-end/scripts/evaluate_*.py`. The raw outputs are saved in [`docs/results/`](docs/results/) and the charts are drawn by [`scripts/make_readme_charts.py`](scripts/make_readme_charts.py). See [Reproduce the results](#reproduce-the-results).

### 1. News category classification (BBC News)

**Data:** the BBC News dataset (Greene & Cunningham, 2006): 2,225 articles from 2004–05 in five categories (business 510, entertainment 386, politics 417, sport 511, tech 401).
**Models:** TF-IDF features (1–2 word n-grams) with Logistic Regression, Multinomial Naive Bayes or a linear SVM. These are the same models the app trains.
**Method:** a stratified 80/20 hold-out split (1,780 train / 445 test, seed 42), plus 5-fold cross-validation to see how stable the scores are.

| Model | Hold-out accuracy | Hold-out macro F1 | Errors (of 445) | 5-fold accuracy (mean ± std) |
|---|---|---|---|---|
| Logistic Regression | 98.9% | 0.989 | 5 | 98.0% ± 0.6 |
| **Naive Bayes** | **99.1%** | **0.991** | **4** | 97.8% ± 0.4 |
| Linear SVM | 98.7% | 0.987 | 6 | 98.1% ± 0.5 |

The dataset contains **98 exact duplicate articles**, and a duplicate can land in both the training and the test set. I re-ran everything with the duplicates removed (2,127 articles). The scores barely move: 5-fold accuracy is 97.9% (LR), 97.5% (NB) and 97.9% (SVM). So the high scores are not caused by leakage, but Naive Bayes' first place on the hold-out split is within noise.

<p>
  <img src="docs/images/classifier_comparison.png" width="58%" alt="Cross-validated macro F1 for the three classifiers, with and without duplicates">
  <img src="docs/images/confusion_matrix.png" width="40%" alt="Naive Bayes confusion matrix on the 445 test articles">
</p>

Three of Naive Bayes' four mistakes involve politics: one business and one entertainment article predicted as politics, and one politics article predicted as tech.

### 2. Do the sentiment models agree, and which one matches people?

The app shows sentiment from TextBlob and VADER, and optionally DistilBERT, then combines them with a majority vote. I wanted to know whether those scores mean anything on news text.

**Data:** [Financial PhraseBank v1.0](https://huggingface.co/datasets/takala/financial_phrasebank) (Malo et al., 2014): sentences from English financial news, each labelled positive, negative or neutral by 16 annotators. I used the 2,264 sentences where **all annotators agreed** (303 negative, 1,391 neutral, 570 positive). The licence is CC BY-NC-SA 3.0, so the script downloads it on demand instead of storing it in this repo.
**Models:** TextBlob, VADER and `distilbert-base-uncased-finetuned-sst-2-english`. Scores are turned into labels exactly as the app does it: |score| ≥ 0.05 counts as positive or negative for the lexicon models, and DistilBERT predictions with confidence below 0.75 count as neutral.

| Model | Accuracy | Macro F1 | Sign accuracy on positive/negative sentences only |
|---|---|---|---|
| Always "neutral" (baseline) | 61.4% | 0.25 | – |
| TextBlob | 53.7% | 0.46 | 78.7% (but 413 of 873 got a score of exactly 0) |
| **VADER** | **57.1%** | **0.49** | 71.5% |
| DistilBERT (SST-2) | 32.1% | 0.33 | 67.0% |
| Majority vote of all three | 51.9% | **0.50** | – |

<p>
  <img src="docs/images/sentiment_accuracy.png" width="55%" alt="Accuracy and macro F1 per sentiment model">
  <img src="docs/images/sentiment_agreement.png" width="40%" alt="Pairwise agreement between models and human labels">
</p>

![Where each model's labels go](docs/images/sentiment_confusion.png)

What I found:

- **The models rarely agree.** TextBlob and VADER give the same label to 46% of sentences (Cohen's κ = 0.10). DistilBERT agrees with either lexicon model only 26–30% of the time (κ ≈ 0.03–0.05). All three agree on just 12% of sentences, and even then they are right only 60% of the time.
- **No single model beats "always neutral" on accuracy.** VADER has the best accuracy. The majority vote has the best macro F1, probably because the models' biases point in different directions and partly cancel out.
- **Each model fails in its own way.** TextBlob calls most sentences neutral, including 57% of the positive ones. VADER labels half of the *negative* sentences as positive. DistilBERT, trained on movie reviews, almost never says neutral. It catches 98% of negative sentences but also calls 44% of positive ones negative. For example, *"Operating profit rose to EUR 13.1 mn from EUR 8.7 mn …"* is labelled negative.
- **Tuning the cut-off doesn't fix it.** For cut-offs between 0 and 0.4, VADER's macro F1 stays between 0.48 and 0.49. Higher cut-offs make it worse, and any increase makes TextBlob worse ([chart](docs/images/sentiment_threshold.png)). This sweep was tuned on the test data, so treat it as a diagnostic, not a score.

**Takeaway:** general-purpose sentiment models do not transfer well to financial news. A model fine-tuned on in-domain data (for example FinBERT) would be the right next step. The dashboard's sentiment charts should be read as rough signals.

### 3. Live news: RSS ingestion and a drift test

The app can now pull live stories from any RSS or Atom feed (`POST /api/ingest/rss`, `make rss`, or the *Pull live news* card on the Add data page). Stories that are already stored are skipped by URL. By default it reads the BBC business, entertainment, politics, sport and technology feeds.

Because each BBC feed is a section, its stories come with a rough label. That made it possible to test this question: **do classifiers trained on 2004–05 BBC articles still work on today's BBC headlines?**

On 2026-12-06 the five feeds gave 188 stories that appear in only one section (I dropped 18 stories that appear in more than one). I scored each model on three test sets:

| Model | BBC 2004–05, full article (~396 words) | BBC 2004–05, headline + first sentence (~26 words) | Live BBC RSS, headline + description (~30 words) |
|---|---|---|---|
| Logistic Regression | 98.9% | 94.2% | 75.5% (macro F1 0.68) |
| Naive Bayes | 99.1% | 96.9% | **76.6%** (macro F1 0.70) |
| Linear SVM | 98.7% | 95.3% | 72.9% (macro F1 0.66) |

<p>
  <img src="docs/images/rss_drift_accuracy.png" width="55%" alt="Accuracy on full BBC articles, shortened BBC articles and live RSS">
  <img src="docs/images/rss_drift_confusion.png" width="40%" alt="Confusion matrix on live RSS stories">
</p>

Cutting old articles down to RSS length costs only 2–5 points. The live headlines cost another 20. So most of the drop comes from the 20-year gap (new names, topics and vocabulary) and from the feeds' rough labels, not from the shorter text. Sport stays easy (63 of 67 correct). Business is the weakest: of 41 stories, only 20 are correct, 10 are predicted as politics and 9 as tech. The feed results are a dated snapshot (only counts and scores are saved, not the BBC's text). Re-running the script on another day will give slightly different numbers.

---

## What the app does

| Step | How |
|---|---|
| Preprocessing | Remove HTML, URLs and punctuation, lowercase, remove stopwords (NLTK), WordNet lemmatisation, optional Porter stemming |
| POS tagging and named entities | spaCy `en_core_web_sm` |
| Sentiment | TextBlob, VADER and optionally DistilBERT, plus a majority-vote label |
| Category | Logistic Regression, Naive Bayes or linear SVM on TF-IDF, retrainable from the UI |
| Topics | NMF (default) or LDA, 2–20 topics, with representative articles |
| Keywords | Corpus TF-IDF over 1–2 word phrases |
| Summary | TextRank with a lead bias, or DistilBART when transformers are enabled |
| Search | Latent Semantic Analysis blended with keyword similarity, or sentence embeddings |
| Data in | CSV upload, single-article form, BBC folder loader, **RSS/Atom feeds** |

Dashboard pages: Dashboard, Articles (filter by keyword, category, sentiment, topic), Analyzer (paste any text and see every step), Semantic search, Topics, Models (comparison, confusion matrix, retrain), Add data. Light, dark and system themes.

![Add data page with the RSS card](docs/images/screenshot_add_data.png)

---

## Run it

You need **Python 3.10+** and **Node 18+**. On first start, the API fills the database with 60 short **fictional** sample articles so every page works straight away. To use the real dataset, run `make bbc`.

### macOS / Linux

```bash
git clone https://github.com/iam-agyenim/AI-News-Intelligence-Platform.git
cd AI-News-Intelligence-Platform
make setup     # venv, Python packages, spaCy/NLTK data, npm install
make api       # terminal 1: API on http://localhost:8000 (docs at /docs)
make web       # terminal 2: dashboard on http://localhost:5173
make bbc       # optional: download BBC News (2,225 articles) and retrain
make rss       # optional: pull live BBC stories
```

`make serve` builds the frontend and serves everything from one process on http://localhost:8000. `make test` runs the backend tests and the frontend type-check and lint.

### Windows (PowerShell)

`make` is not installed on Windows by default, so run the steps directly:

```powershell
git clone https://github.com/iam-agyenim/AI-News-Intelligence-Platform.git
cd AI-News-Intelligence-Platform\Back-end
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts\setup_nltk.py
uvicorn main:app --reload --port 8000
```

In a second terminal:

```powershell
cd AI-News-Intelligence-Platform\frontend
npm install
npm run dev
```

For the BBC data on Windows: `python -m scripts.download_bbc`, then `python -m scripts.ingest --bbc datasets\bbc --reset` (run both from `Back-end\` with the venv active).

### Optional: transformer models

DistilBERT sentiment, DistilBART summaries and sentence-embedding search need PyTorch (about 1–2 GB):

```bash
make setup-transformers
ENABLE_TRANSFORMERS=1 make api
```

Settings are environment variables: `DATABASE_URL` (SQLite by default, or a `postgresql://` URL), `ENABLE_TRANSFORMERS`, `SPACY_MODEL`, `CORS_ORIGINS`, `MODELS_DIR`.

## Reproduce the results

```bash
make bbc        # BBC News dataset into Back-end/datasets/bbc
make evaluate   # classifiers (about 3 min), sentiment, live RSS drift test (needs internet)
pip install matplotlib   # into the same venv
make charts     # redraw docs/images/*.png from docs/results/*.json
```

The sentiment script includes DistilBERT only when `torch` and `transformers` are installed. Without them it scores TextBlob and VADER only.

---

## API

All endpoints are under `/api`. Interactive docs are at http://localhost:8000/docs.

| Method | Endpoint | What it does |
|---|---|---|
| GET | `/health` | Status, article count, which backends are active |
| GET | `/articles`, `/articles/{id}` | Paginated, filterable article list, or one article with its analysis |
| POST | `/articles` | Add and analyse one article |
| POST | `/upload` | Import a CSV (`retrain=true` retrains the classifiers) |
| POST | `/ingest/rss` | Fetch RSS/Atom feeds (`urls`, `limit_per_feed`) and analyse new stories |
| POST | `/analyze` | The full pipeline on any text, with timings per step |
| POST | `/preprocess`, `/tokenize`, `/pos`, `/ner`, `/sentiment`, `/keywords`, `/classify`, `/summarize` | Individual steps |
| POST | `/search` | Semantic search (`query`, `top_k`) |
| GET | `/topics`, `/trends`, `/models` | Topic discovery, dashboard data, training metrics |
| POST | `/models/train` | Retrain on all labelled articles |

```bash
curl -X POST localhost:8000/api/classify -H 'Content-Type: application/json' \
  -d '{"text": "The striker scored twice as the team won the league match."}'
```

## Project layout

```
AI-News-Intelligence-Platform/
├── Back-end/
│   ├── main.py              FastAPI app (seeds the DB on first run, serves frontend/dist)
│   ├── config.py            settings from environment variables
│   ├── api/                 routes and request/response schemas
│   ├── preprocessing/       cleaning, tokenising, stopwords, lemmatiser, stemmer
│   ├── Pipelines/           POS, NER, sentiment, classification, topics, keywords, summary, search
│   ├── database/            SQLAlchemy engine and Article model
│   ├── utils/               dataset loaders, ingestion, rss.py (live feeds)
│   ├── scripts/             ingest, ingest_rss, train, download_bbc, evaluate_* (results)
│   ├── tests/               pytest suite (preprocessing, pipelines, API, RSS)
│   └── datasets/            sample_news.csv (fictional); bbc/ and financial_phrasebank/ after download
├── frontend/src/            React + TypeScript pages, components, typed API client
├── scripts/make_readme_charts.py
├── docs/results/            evaluation outputs (JSON)
├── docs/images/             charts and screenshots
├── Makefile
└── LICENSE
```

**Tech:** FastAPI, SQLAlchemy, SQLite/PostgreSQL, spaCy, NLTK, TextBlob, VADER, scikit-learn, optional Hugging Face Transformers, React 19, TypeScript, Vite, Tailwind CSS, Chart.js.

---

## What I learned, and limitations

**What I learned**

- A high score on a benchmark isn't the full story. The BBC classifiers reach 99% on their own test split, but drop to about 75% on live headlines from the same publisher. Testing on data from a different time and source told me more than tuning the models would have.
- Check the data before trusting a score. The duplicate articles in BBC News turned out not to matter much here, but I only knew that after measuring it with and without them.
- Off-the-shelf sentiment models are not interchangeable. They disagree on most financial sentences, and a model that looks strong (DistilBERT) can be the worst choice when its training data (movie reviews) doesn't match the task.
- How to separate two explanations for one drop in performance: testing shortened old articles next to live headlines showed that short text costs only 2–5 points, and the rest comes from drift and the rough feed labels.

**Limitations**

- The 60 sample articles that load on first start are fictional. They were written to demo the app, not to measure it.
- The BBC dataset has no publication dates, so the dates in the dashboard's timeline are synthetic (spread over the last 30 days). The trend charts show how the app works, not real news trends.
- The BBC dataset is from 2004–05 and has only five broad categories. The drift test shows the classifiers need retraining on recent labelled news before real use.
- The live RSS labels come from the feed section, which is a rough label: a business story about a government budget is arguably politics.
- The sentiment evaluation uses financial news only. Results on general news may differ, and only sentences with full annotator agreement were used, which makes the task easier than real text.
- The RSS endpoint fetches any http(s) URL it is given. That is fine for a local tool, but a public deployment would need an allow-list of feed hosts.
- Folder names are inconsistent (`Back-end`, `Pipelines`, `Lemmatizer.py`). I left them alone for now because renaming them touches every import.

How each step works, and why the thresholds are what they are, is in [LEARNING.md](LEARNING.md).

Built with help from AI coding assistants.

## License

[MIT](LICENSE)

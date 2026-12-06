# LEARNING.md

Notes on the parts of this project that are not obvious from reading the code
once. Each section says what the code does, where it lives, and why the
numbers are what they are. Where the reason is a choice only I can explain,
there is a `TODO(you):` to fill in.

## 1. Text cleaning (`Back-end/preprocessing/clean_text.py`)

`clean_text` removes HTML and URLs, lowercases, strips punctuation and
collapses whitespace. The same function is passed as `preprocessor=` to every
`TfidfVectorizer` in the project (classification, topics, search), so training
text and user text are cleaned the same way. If they were cleaned differently,
the model would see words at prediction time that it never saw in training.

Stopwords (`preprocessing/stopwords.py`) are NLTK's English list, with
scikit-learn's list as a fallback if the NLTK data is missing, plus common
news filler: "said", "also", "would", "could", "one", "two", "new", "mr",
"mrs", "ms", "s". Without these, "said" would be a top keyword in almost every
article. Single-character tokens are dropped too. Note that "not" is removed
as a stopword here, which is fine for topics and keywords but would hurt
sentiment; the sentiment models are given the original text, not the cleaned
one.

## 2. Category classifiers (`Back-end/Pipelines/classification_pipeline.py`)

All three models share one TF-IDF setup:

| Setting | Value | What it means |
|---|---|---|
| `ngram_range` | (1, 2) | single words and two-word phrases ("prime minister", "interest rates") |
| `max_df` | 0.9 | drop terms that appear in more than 90% of articles; they carry no signal |
| `min_df` | 1 | keep rare terms; the BBC set is small (2,225 articles) |
| `sublinear_tf` | True | use 1 + log(count) so a word repeated 20 times does not dominate |

Model settings:

- **Logistic Regression, `C=10`:** `C` is the inverse of regularisation
  strength, so 10 means weak regularisation. TF-IDF vectors are long and
  sparse, and weak regularisation lets the model use more of them.
- **Multinomial Naive Bayes, `alpha=0.1`:** additive smoothing. With the
  default `alpha=1.0`, rare but telling words get washed out; 0.1 keeps more
  of their weight.
- **Linear SVM wrapped in `CalibratedClassifierCV(cv=3)`:** a plain
  `LinearSVC` has no `predict_proba`. Calibration fits a mapping from SVM
  scores to probabilities on 3 internal folds, so the UI can show a
  probability bar for every model.

`TODO(you):` were `C=10` and `alpha=0.1` picked by a search, or by hand? If
by a search, say which values you tried.

Why the scores are so high (98–99%): the five BBC categories use very
different vocabulary (sport vs. tech vs. politics), so even linear models on
word counts separate them well. The README shows this drops to 73–77% on live
headlines, which is the more honest number for real use.

## 3. Sentiment (`Back-end/Pipelines/sentiment_pipeline.py`)

- **TextBlob** returns a polarity in [-1, 1] from a word lexicon.
- **VADER** returns a `compound` score in [-1, 1]; it was built for social
  media and handles intensifiers ("very good") and negation.
- **DistilBERT SST-2** (optional) returns POSITIVE or NEGATIVE with a
  confidence. It has no neutral class.

Thresholds:

- `POS_THRESHOLD = 0.05`: a lexicon score of at least +0.05 is positive, at
  most -0.05 is negative, anything between is neutral. 0.05 is the cut-off
  VADER's authors recommend for the compound score; the code uses the same
  value for TextBlob to keep the two comparable.
- `TRANSFORMER_NEUTRAL_BELOW = 0.75`: because DistilBERT is forced to choose
  positive or negative, low-confidence answers are treated as neutral.

The final label is a majority vote; on a tie (for example one of each), the
average score decides. The evaluation in the README shows none of the models
beats "always neutral" on financial news, and DistilBERT is the worst, which
fits the fact that it was trained on movie reviews (SST-2), not news.

## 4. Topics (`Back-end/Pipelines/topic_pipeline.py`)

Default is **NMF** on TF-IDF; **LDA** on raw counts is the alternative. The
module docstring gives the reason for NMF as the default: it gives cleaner
topics on short news texts. LDA is a probabilistic model and wants raw counts,
which is why it gets a `CountVectorizer` instead of TF-IDF.

Corpus-size rules:

- `max_df = 0.7` once there are at least 20 texts (ignore words in more than
  70% of articles), otherwise 1.0, because with very few texts almost every
  word would be cut.
- `min_df = 2` once there are at least 50 texts (a topic word must appear in
  two articles), otherwise 1.
- NMF uses `init="nndsvda"`, a deterministic SVD-based start, plus
  `random_state=42`, so the same data gives the same topics every time.

## 5. Keywords (`Back-end/Pipelines/keyword_pipeline.py`)

Keywords are the terms with the highest TF-IDF weight in one article,
measured against the whole corpus. Two rules clean the list:

- a two-word phrase only counts if it appears at least twice in the article
  (one-off bigrams are mostly noise);
- a single word is skipped if it is already part of a chosen phrase.

Without a fitted vectorizer it falls back to plain word frequency.

## 6. Summary: TextRank (`Back-end/Pipelines/summarization_pipeline.py`)

1. Split the article into sentences and turn each one into a TF-IDF vector.
2. Build a sentence-similarity matrix (dot products), with the diagonal set to
   0 so a sentence does not vote for itself.
3. Normalise each row into a transition matrix and run PageRank: up to 100
   iterations, stop when the scores change by less than `1e-6`.
4. `damping = 0.85` is the standard PageRank value: with probability 0.15 the
   "random reader" jumps to any sentence instead of following similarity.
5. **Lead bias:** scores are multiplied by `1 + 0.3 / (1 + position)`. The
   first sentence gets ×1.3, the second ×1.15, the tenth ×1.03. News puts the
   key facts first, so this nudges early sentences up without forcing them.
6. Keep the top 3 and print them in their original order.

`TODO(you):` how did you settle on 0.3 for the lead bias?

With transformers enabled, DistilBART (`sshleifer/distilbart-cnn-12-6`) writes
an abstractive summary instead, on the first 4,000 characters.

## 7. Search (`Back-end/Pipelines/search_pipeline.py`)

Without transformers, search is **Latent Semantic Analysis (LSA)**:

1. TF-IDF on stemmed words.
2. `TruncatedSVD` compresses it to at most 150 dimensions, so words that
   appear in similar articles end up close together ("striker" near "goal").
   The dimension is also capped by the number of articles and terms.
3. Score = `0.7 × latent similarity + 0.3 × plain TF-IDF similarity`. The
   lexical part keeps exact matches on names and rare words, which SVD tends
   to blur.
4. Results under 0.05 are dropped.

With transformers enabled, it uses `all-MiniLM-L6-v2` sentence embeddings
instead. Vectors are normalised, so a dot product is the cosine similarity.

`TODO(you):` why 0.7 / 0.3 and not another split?

## 8. Named entities (`Back-end/Pipelines/ner_pipeline.py`)

spaCy `en_core_web_sm` finds entities. The code then:

- drops number-like labels (`CARDINAL`, `ORDINAL`, `QUANTITY`, `LANGUAGE`),
  which clutter the entity view;
- strips a leading "the" and a trailing "'s", so "the BBC's" and "BBC" count
  as one entity.

## 9. Evaluation choices (`Back-end/scripts/evaluate_*.py`)

- **Stratified 80/20 split, seed 42:** each category keeps its share in train
  and test, and the split is repeatable.
- **5-fold cross-validation** next to the single split shows how much the
  score moves between splits (±0.4 to 0.6 points here), which is why Naive
  Bayes "winning" the hold-out split by one article is within noise.
- **Duplicate check:** 98 articles appear twice; the scores were re-run
  without them to rule out leakage between train and test.
- **Financial PhraseBank "all agree" subset:** only sentences all 16
  annotators labelled the same, so the gold labels are trustworthy. This also
  makes the task easier than real text (README, Limitations).

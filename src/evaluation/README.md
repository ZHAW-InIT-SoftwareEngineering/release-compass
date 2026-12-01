# Chatbot Evaluation

This document describes how the Release Compass chatbot is evaluated: how test cases are defined, how answers are generated, how they are scored, and how to run everything with Docker.

The evaluation has two independent stages:

| Stage | What it does | Needs the chatbot / LLM | Code |
|---|---|---|---|
| 1. Generate | Asks every test case in its own chat session and stores the answers | yes | `src/eval_worker.py`, `src/evaluation/generate.py`, `src/evaluation/conversation_asker.py` |
| 2. Score | Compares answers with the gold answers and writes the scores into the same file | no | `src/evaluation/score.py` |

Both stages read and write **one JSON file** (default: `answers/eval_answers.json`).

---

## 1. Directory layout

```
release-compass/
├── answers/                      # evaluation output (mounted into the container)
│   └── eval_answers.json
├── docker/
│   ├── Dockerfile
│   └── compose.yaml
├── .cache/huggingface/           # downloaded scoring models (mounted, git-ignored)
├── pyproject.toml
├── uv.lock
└── src/
    ├── main.py                   # CLI entry point
    ├── eval_worker.py            # runs every scenario
    └── evaluation/
        ├── conversation_asker.py # asks one question in a fresh chat thread
        ├── generate.py           # stage 1: answers file handling
        ├── score.py              # stage 2: metrics and summary
        └── data/
            ├── _example/         # folders starting with "_" or "." are ignored
            └── TS1/              # one folder = one scenario
                ├── config.yaml
                └── cases.jsonl
```

---

## 2. Defining test scenarios

A **scenario** is a folder in `src/evaluation/data/`. It contains:

- `config.yaml`: the application config for this scenario (same schema as `configs/application/local.yaml`): which store to use, which reports to import, which ingestion mappings to use.
- `cases.jsonl`: the test cases, one JSON object per line.

For every scenario the worker builds a fresh chat session from its `config.yaml`, imports the reports into a **temporary store** (deleted afterwards), asks all pending cases, and moves on to the next scenario. Scenarios therefore never influence each other, and the "current report" is always the newest report of that scenario.

### `config.yaml`

```yaml
system:
  store: knowledge_base          # or sqlite
  kb_dir: data/kb                # replaced by a temp dir during evaluation
  db_path: data/database/release_compass.sqlite3

ingestion:
  mappings:
    locust: configs/ingestion/locust.yaml

data:
  reports:
    - path: src/evaluation/data/Locust_TeaStore_Report_Original.html
      source: locust
    - path: src/evaluation/data/Locust_TeaStore_Report_Original_Noise_1.html
      source: locust
```

Paths inside the config are relative to the repository root (`/app` in the container). The storage paths (`kb_dir`, `db_path`) are overwritten by the worker, so evaluation never touches your real data.

### `cases.jsonl`

One test case per line:

```json
{"case_id": "TC-001", "question": "Is the current throughput of the system sufficient for staging?", "gold_answer": "Yes, the current throughput ...", "tags": ["staging_advice", "throughput"]}
```

| Field | Required | Description |
|---|---|---|
| `case_id` | yes | Unique within the scenario. Used for resuming. |
| `question` | yes | The prompt sent to the chatbot. |
| `gold_answer` | yes | The reference answer. A gold answer starting with `TODO` aborts the run before any LLM call. |
| `tags` | no | List of labels, copied to the output. |
| `requirement_id` | no | Copied to the output. |

Validation happens up front for all scenarios: duplicate `case_id`s inside one file and `TODO` gold answers stop the run before any LLM call is made.

---

## 3. Running the evaluation

### Prerequisites

- `.env` in the repository root (LLM credentials), mounted into the container.
- Docker with Compose.

### Commands

Run these from the repository root.

**Generate answers only** (normal image, no scoring libraries needed):

```powershell
docker compose -f docker/compose.yaml run --rm agent --eval
```

**Generate and score** (uses the eval image with the scoring libraries):

```powershell
docker compose -f docker/compose.yaml run --rm --build agent-eval --eval --score
```

**Score an existing answers file only** (no chatbot, no LLM calls):

```powershell
docker compose -f docker/compose.yaml run --rm --entrypoint python agent-eval -m src.evaluation.score --answers answers/eval_answers.json
```

Add `--scorer stub` for a quick offline smoke test without the models (token overlap instead of real embeddings and NLI; the numbers are not meaningful), or `--force` to re-score cases that already have scores.

### CLI arguments (`src/main.py`)

| Argument | Default | Description |
|---|---|---|
| `--eval` | off | Run the evaluation instead of the interactive chat. |
| `--score` | off | After generating, score the answers file. Needs the `eval` extra (use `agent-eval`). |
| `--eval-data` | `src/evaluation/data` | Directory with the scenario folders. |
| `--output` | `answers/eval_answers.json` | The answers file. Created, with parent folders, if it does not exist. |
| `--approve` | off | Automatically approve CI/CD approval interrupts. Without it, every approval is denied, so evaluation never triggers a real action. |
| `--config` | `configs/application/local.yaml` | Config for the interactive chat only. Not used by the evaluation. |

Relative paths such as `answers/...` are relative to the container's working directory `/app`. The folder `answers/` is mounted from the host, so the file appears in your project folder.

---

## 4. The answers file

Everything is stored in one JSON document:

```json
{
  "summary": {
    "n_cases": 3,
    "n_scored": 3,
    "scored_at": "2026-12-01T10:15:00+00:00",
    "metrics": {
      "rouge1_f1": 0.41, "rouge2_f1": 0.22, "rougeL_f1": 0.35,
      "cosine": 0.77,
      "nli_entailment": 0.62, "nli_contradiction": 0.08, "nli_neutral": 0.30,
      "numeric_recall": 0.5
    },
    "mean_latency_ms": 37600.0
  },
  "cases": [
    {
      "timestamp": "2026-12-01T10:12:31+00:00",
      "scenario": "TS1",
      "case_id": "TC-001",
      "question": "Is the current throughput of the system sufficient for staging?",
      "answer": "...",
      "gold_answer": "...",
      "tags": ["staging_advice", "throughput"],
      "requirement_id": null,
      "latency_ms": 71099.0,
      "scoring": {
        "rouge1_f1": 0.5, "rouge2_f1": 0.3, "rougeL_f1": 0.4,
        "cosine": 0.8,
        "nli_entailment": 0.9, "nli_contradiction": 0.01, "nli_neutral": 0.09,
        "numeric_recall": 1.0
      }
    }
  ]
}
```

- `summary` is `null` until the file has been scored. It is reset to `null` whenever a new case is added, so you can always tell if the aggregate is outdated.
- `scoring` is added to each case by stage 2.
- Writes are atomic (temporary file, then rename), so a crash cannot leave a half-written file.

### Resuming and re-running

- **Generation** is resumable. A case is identified by `(scenario, case_id)`. Cases already in the file are skipped. A case whose call fails, or whose answer is empty, is **not** written and is retried on the next run.
- A scenario whose cases are all answered is skipped entirely (no session is built).
- **One answers file = one chatbot version.** After changing the chatbot, use a new file, otherwise every case is skipped:

  ```powershell
  docker compose -f docker/compose.yaml run --rm agent --eval --output answers/release_1.5.0.json
  ```

- **Scoring** is resumable too. Cases that already have a `scoring` block are skipped. If everything is scored, the models are not loaded and only the summary is recalculated. Use `--force` to re-score everything, for example after changing the metrics.
- An old `.jsonl` answers file is not compatible with this format. Delete it or choose a new `--output`.

---

## 5. Metrics

For each case, the chatbot `answer` is compared with the `gold_answer`.

| Metric | Range | Meaning |
|---|---|---|
| `rouge1_f1`, `rouge2_f1`, `rougeL_f1` | 0 to 1 | Word overlap (unigrams, bigrams, longest common subsequence) between gold and answer. |
| `cosine` | -1 to 1 | Semantic similarity of both texts, using `sentence-transformers/all-MiniLM-L6-v2` embeddings. |
| `nli_entailment`, `nli_contradiction`, `nli_neutral` | 0 to 1 each, sum to 1 | Probabilities from `cross-encoder/nli-deberta-v3-base`, with the gold answer as premise and the chatbot answer as hypothesis. High entailment means the answer is supported by the gold answer; high contradiction is a red flag. |
| `numeric_recall` | 0 to 1 or `null` | Share of the numbers in the gold answer that also appear in the answer. Catches wrong numbers that the other metrics can miss. `null` if the gold answer has no numbers. |

The summary is the **plain mean over all scored cases of all scenarios**. `null` values (such as `numeric_recall` for cases without numbers) are ignored. `mean_latency_ms` is the mean answer time.

NLI input is truncated to 512 tokens. Very long answers are only partially checked.

---

## 6. Installing the scoring dependencies

The scoring libraries (`rouge-score`, `sentence-transformers`, `transformers`, `torch`) are large and only needed for scoring. They are an **optional extra** called `eval` and are not part of the normal chat image.

### `pyproject.toml`

```toml
[project.optional-dependencies]
eval = ["rouge-score", "sentence-transformers", "transformers", "torch"]

# Optional but recommended: CPU-only torch (much smaller than the default CUDA build)
[[tool.uv.index]]
name = "pytorch-cpu"
url = "https://download.pytorch.org/whl/cpu"
explicit = true

[tool.uv.sources]
torch = { index = "pytorch-cpu" }
```

Add or update the extra with `uv add --optional eval rouge-score sentence-transformers transformers torch`, then run `uv lock` so `uv.lock` is up to date. The Dockerfile uses `--frozen`, so the lock file must contain the extra.

### `docker/Dockerfile`

```dockerfile
ARG INSTALL_EVAL=false

COPY pyproject.toml uv.lock .python-version ./
RUN if [ "$INSTALL_EVAL" = "true" ]; then \
      uv sync --frozen --no-install-project --extra eval; \
    else \
      uv sync --frozen --no-install-project; \
    fi
```

### `docker/compose.yaml`

```yaml
services:
  agent:
    build:
      context: ..
      dockerfile: docker/Dockerfile
    stdin_open: true
    tty: true
    depends_on:
      - phoenix
    volumes:
      - ../.env:/app/.env:ro
      - ../data:/app/data
      - ../answers:/app/answers                 # evaluation output
      - ./trace.yaml:/app/configs/trace/trace.yaml:ro

  agent-eval:
    extends: agent
    build:
      context: ..
      dockerfile: docker/Dockerfile
      args:
        INSTALL_EVAL: "true"
    depends_on:
      - phoenix
    environment:
      - HF_HOME=/app/.cache/huggingface
    volumes:
      - ../.cache/huggingface:/app/.cache/huggingface   # model cache

  phoenix:
    image: arizephoenix/phoenix:version-20.23.0
    ports:
      - "6006:6006"
```

- `agent` is the normal chat image without the scoring libraries.
- `agent-eval` builds the same image with the `eval` extra and caches the downloaded models.
- The first scoring run downloads the two models (a few hundred MB) into `.cache/huggingface`. Later runs reuse them, even with `--rm`. Add `.cache/` to `.gitignore`.
- The first scoring run needs internet access in the container.

---

## 7. How it works internally

1. `main.py --eval` calls `run_eval_worker`, which discovers the scenarios and validates all case files.
2. The worker creates the answers file (`{"summary": null, "cases": []}`) if it does not exist.
3. For each scenario with pending cases, `scenario_session` copies the scenario config, redirects storage to a temporary folder, builds the chat session (imports and assesses the reports) and discards everything afterwards.
4. `generate_answers` asks each pending case through `ConversationAsker`. Each case runs in its own graph thread (`eval-<case_id>-<random>`). CI/CD approval interrupts are answered automatically with the `--approve` setting, and each answer is appended to the file immediately.
5. With `--score`, `score_file` loads the file, scores every case without a `scoring` block, and writes the aggregate `summary`. Progress is saved after each case.

`ConversationAsker` also records which tool outputs the answer was based on (`context`) and which approvals were requested (`approvals`). These are available in its return value but are **not** written to the answers file by `generate_answers`. Add them to the `record` in `generate.py` if you want them stored.

---
# release-compass

release-compass is a conversational agent harness for DevOps release decisions.
It imports test reports of a system under test (Locust load-test and
Mochawesome/Cypress functional-test HTML reports), stores them in an
ontology-based knowledge base (or SQLite), and checks each report
deterministically against configured performance and functionality gates and
the last accepted baseline. In a terminal chat, an LLM agent explains these
results (gate outcomes, metric deltas, report history) and can trigger a CI/CD
action, but only after explicit human approval. Agent runs are traced in
Phoenix.

## Quick start

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh  # 1. install uv (once)
uv sync                                          # 2. install Python 3.14 and the locked dependencies
cp .env.example .env                             # 3. then set OPENROUTER_API_KEY and GITHUB_DISPATCH_TOKEN
uv run python -m src.main                        # 4. import reports and start the chat
```

See [uv installation](https://docs.astral.sh/uv/getting-started/installation/)
for other install methods, and [Environment](#environment) for the `.env` file.

## Documentation

Detailed guides live in the [wiki](docs/wiki/README.md); design decisions in
the [ADRs](docs/adrs/).

| Page | Covers |
| --- | --- |
| [Configuration](docs/wiki/configuration.md) | Config files, how they relate, what a change does |
| [Report sources](docs/wiki/report_sources.md) | Supported report types, ingestion, adding a source |
| [Gates and metrics](docs/wiki/gates_and_metrics.md) | Supported gates and metrics, scoring, adding a metric |
| [Adding a gate type](docs/wiki/add_gate.md) | Step-by-step guide for a new quality gate |

## Architecture

```mermaid
flowchart TB
    user(["User<br/>(terminal chat)"])
    main["<b>CLI entrypoint</b> · src/main.py<br/>terminal chat loop and approval prompts"]
    session["<b>Chat session</b> · src/chat_session.py<br/>loads configs/*.yaml, opens the configured store, wires all parts"]

    subgraph harness["<b>Agent harness</b> · src/harness (LangGraph)"]
        llm["<b>LLM node</b><br/>answers using the current report"]
        approval["<b>Human approval</b><br/>pauses before cicd_tool runs"]
        tools["<b>Tool node</b><br/>describe_report · get_previous_report · get_baseline<br/>compare_gate · explain_outcome · cicd_tool"]
        llm -- "cicd_tool call" --> approval
        approval -- "approved" --> tools
        llm <-- "other tool calls / results" --> tools
    end

    openrouter[("<b>LLM API</b> (system.llm)<br/>OpenRouter (default) · SGLang")]
    phoenix[("<b>Phoenix</b><br/>trace viewer")]
    github[("<b>GitHub Actions</b><br/>repository_dispatch")]

    subgraph app["<b>Application</b> · src/application"]
        importuc["<b>Import reports</b><br/>(startup)"]
        assess["<b>Assessment service</b><br/>(startup) scores gates per assessment version"]
        questions["<b>Report questions</b><br/>competency questions"]
        ports{{"<b>Ports</b><br/>ReportRepository · ReportQuestions"}}
    end

    domain["<b>Domain</b> · src/domain<br/>reports · gates · targets · scoring · comparison"]

    subgraph adapters["<b>Outbound adapters</b> · src/adapters/outbound"]
        html["<b>HTMLReport</b><br/>parses report files"]
        targetsrc["<b>YamlTargetSource</b><br/>gate targets"]
        subgraph store["store (system.store)"]
            kb["<b>TurtleKB</b> (default)<br/>RDFLib triples · SPARQL queries<br/>SPARQL rules: previous report,<br/>report outcome, baselines"]
            sqlite["<b>SQLiteDB</b><br/>alternative adapter"]
        end
    end

    rawdata[("<b>HTML reports</b><br/>data/raw/reports")]
    gatecfg[("<b>Gate config</b><br/>configs/gates")]
    kbfiles[("<b>Knowledge base</b> · data/kb<br/>facts.ttl · assessment-{version}.ttl")]
    db[("<b>SQLite</b><br/>data/database")]

    user <-- "chat · yes/no approval" --> main
    main -- "builds" --> session
    session -- "1 · import" --> importuc
    session -- "2 · assess" --> assess
    main -- "3 · chat turns" --> llm
    llm -- "prompts" --> openrouter
    tools -. "spans" .-> phoenix
    tools -- "asks" --> questions
    tools -- "cicd_tool dispatch" --> github
    app -- "uses" --> domain
    importuc --> html
    assess --> targetsrc
    importuc & assess & questions --> ports
    ports -. "implemented by" .-> kb
    ports -. "implemented by" .-> sqlite
    html -- "reads" --> rawdata
    targetsrc -- "reads" --> gatecfg
    kb -- "reads / writes" --> kbfiles
    sqlite -- "reads / writes" --> db
```

Startup imports unseen report content, assesses unassessed reports for the
current assessment version, and uses the latest stored report as chat context.
Repeat imports reuse stored UUIDs; later backdated additions are rejected. The
agent explains deterministic results through its report tools (`describe_report`,
`get_previous_report`, `get_baseline`, `compare_gate`, `explain_outcome`).

## Action trigger

Besides explaining results, the agent can trigger a CI/CD action through
`cicd_tool`. It currently starts the GitHub Actions workflow of
[ZHAW-InIT-SoftwareEngineering/TeaStore_internal](https://github.com/ZHAW-InIT-SoftwareEngineering/TeaStore_internal)
by sending a
[`repository_dispatch`](https://docs.github.com/en/rest/repos/repos#create-a-repository-dispatch-event)
event. The harness, not the LLM, decides whether the call runs:

- The current report's outcome must be `pass`; otherwise the call is refused
  without asking.
- The chat pauses and asks for approval; only an explicit `yes` runs it.
- It runs at most once per chat session and only as the sole tool call of a
  model turn.

The application builds the `client_payload` (`report_id`, `outcome`); the
model cannot set it. The agent only confirms that GitHub accepted the request
(HTTP 204); the workflow run's result is not tracked.

### Target repository

The target is set in `configs/cicd/github_dispatch.yaml`:

```yaml
owner: "ZHAW-InIT-SoftwareEngineering"
repo: "TeaStore_internal"
event_type: "dummy-trigger"        # must match the target workflow
token_env: "GITHUB_DISPATCH_TOKEN" # name of the token key in .env
timeout_seconds: 10
```

The target repository needs a workflow on its default branch that listens for
the configured `event_type`, e.g.:

```yaml
on:
  repository_dispatch:
    types: [dummy-trigger]
```

The payload is available there as `github.event.client_payload.report_id` and
`github.event.client_payload.outcome`.

### GitHub dispatch token

The dispatch is authorized with a fine-grained personal access token, read
from `.env` under the name set by `token_env`. Without it, only `cicd_tool`
fails; report questions still work. To create the token
([GitHub docs](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens#creating-a-fine-grained-personal-access-token)):

1. On GitHub, open **Settings → Developer settings → Personal access tokens →
   Fine-grained tokens → Generate new token**.
2. Set **Resource owner** to the repository owner (e.g.
   `ZHAW-InIT-SoftwareEngineering`); an organization may need to approve the
   token first.
3. Under **Repository access**, choose **Only select repositories** and select
   the target repository (e.g. `TeaStore_internal`).
4. Under **Repository permissions**, set **Contents** to **Read and write**
   (**Metadata: Read-only** is added automatically); this is
   [required for `repository_dispatch`](https://docs.github.com/en/rest/repos/repos#create-a-repository-dispatch-event).
5. Generate the token and set it as `GITHUB_DISPATCH_TOKEN` in `.env`
   (see [Environment](#environment)).

## Docker

The `docker/` folder runs the agent together with a Phoenix trace server. All
commands are run from the repository root.

| File | Purpose |
| --- | --- |
| `docker/Dockerfile` | Agent image: installs locked dependencies with `uv`, copies `configs/` and `src/` |
| `docker/Dockerfile.dockerignore` | Restricts the build context to what the Dockerfile copies |
| `docker/compose.yaml` | Services `agent` (interactive chat) and `phoenix` (traces on port 6006) |
| `docker/trace.yaml` | Replaces `configs/trace/trace.yaml` in the container so traces go to the `phoenix` service instead of a self-started server |

```bash
cp .env.example .env                                 # then set your API key and GitHub token
docker compose -f docker/compose.yaml build
docker compose -f docker/compose.yaml run --rm agent # interactive chat
docker compose -f docker/compose.yaml down           # stop Phoenix afterwards
```

For the `.env` file, see [Environment](#environment).

Traces are available at [localhost:6006](http://localhost:6006) while Phoenix
is running.

`.env` and `data/` are mounted at runtime and never baked into the image:

- `.env` is mounted read-only to `/app/.env`; it must exist before `run`
  (see [Environment](#environment)).
- `data/` is mounted read-write to `/app/data`, so report inputs are read from
  the host and the knowledge base (or SQLite database) persists across runs.

`configs/` is copied into the image, so rebuild after changing
`configs/application/local.yaml` or any other config file.

## Data and configuration

### Configuration files

| File | Configures |
| --- | --- |
| `configs/application/local.yaml` | Report inputs, storage backend, fallback timestamps (see [below](#application-config)) |
| `configs/gates/<gate>/<gate>_gate.yaml` | Metric acceptance thresholds per gate type (performance, functionality) |
| `configs/ingestion/*.yaml` | How values are extracted from each tool's HTML report |
| `configs/llm/openrouter.yaml`, `configs/llm/sglang.yaml` | LLM endpoint settings, selected by `system.llm`; the named API key is read from `.env` (see [Environment](#environment), [Self-hosted LLM](#self-hosted-llm)) |
| `configs/cicd/github_dispatch.yaml` | GitHub repository and `repository_dispatch` event type triggered by `cicd_tool`; its named token is read from `.env` |
| `configs/trace/trace.yaml` | Tracing (see [Trace](#trace)) |

### Adding a report

A report is one evaluated system state; each of its gates is filled by one
HTML file (ADR 0018): a Locust report for `performance`, a Mochawesome
report (e.g. from Cypress) for `functionality`.

1. Export each tool's report as HTML.
2. Place the files under `data/raw/reports/` (e.g. `data/raw/reports/<project>/<name>.html`).
3. Add one entry to `data.reports` in `configs/application/local.yaml` that
   lists, per gate type, the file's `path` and `source`; keep entries in
   chronological order.
4. Run the agent; startup imports reports not yet stored. In Docker, rebuild
   the image first, since `configs/` is baked in.

A report from another tool needs its own mapping file under
`configs/ingestion/` registered in `ingestion.mappings`
([Report sources](docs/wiki/report_sources.md)). A new gate type is
described step by step in [Adding a gate type](docs/wiki/add_gate.md).

### Application config

`configs/application/local.yaml` tells the import which reports to load and
where to store them. Paths are relative to the repository root (`/app` in
Docker), so reports must live under `data/` to be visible in the container.

```yaml
system:
  store: knowledge_base   # or sqlite
  kb_dir: data/kb         # required when store is knowledge_base
  db_path: data/database/release_compass.sqlite3  # required when store is sqlite
  llm: configs/llm/openrouter.yaml  # or configs/llm/sglang.yaml

ingestion:
  mappings:                                       # source name -> HTML mapping
    locust: configs/ingestion/locust.yaml
    mochawesome: configs/ingestion/mochawesome.yaml

gates:                                            # required gate type -> targets
  performance: configs/gates/performance/performance_gate.yaml
  functionality: configs/gates/functionality/functionality_gate.yaml

data:
  reports:
    - gates:                                      # gate type -> its source file
        performance:
          path: data/raw/reports/<...>/Locust_TeaStore_Report_Original.html
          source: locust
        functionality:
          path: data/raw/reports/<...>/Cypress_TeaStore_Report_Original.html
          source: mochawesome
      # Optional fallback, only used if no file has a timestamp itself;
      # both fields must be given together.
      # generated_at_date: "2026-09-02"
      # generated_at_time: "10:00:00"
```

- `system.store` selects the repository adapter; only the matching path
  (`kb_dir` or `db_path`) is required. Both are generated and git-ignored.
- `system.llm` selects the LLM endpoint config; it defaults to OpenRouter (see
  [Self-hosted LLM](#self-hosted-llm)).
- `ingestion.mappings` maps each source name to a mapping file that describes
  how values are extracted from that tool's HTML report into exactly one gate
  (e.g. `configs/ingestion/locust.yaml` for Locust).
- `gates` lists the required gate types and their targets. A report passes
  only if every one of them is present and passes (ADR 0005); a report
  without a configured gate stays `unknown` unless another gate fails.
- `data.reports` lists the reports to import, each with one file per gate.
  Each gate type must be a key in `gates`, each `source` a key in
  `ingestion.mappings`. A report's timestamp is the latest one among its
  files, or the fallback fields if no file states one.
- A report's identity is the set of its files' contents: changing, adding or
  removing a file makes a new report. After upgrading from single-file
  reports, delete `data/kb` (or the SQLite file) and import again.
- Reports are expected under `data/raw/reports/`; the TeaStore examples in
  `data/raw/reports/example_reports/` are configured by default.
- Imports are ordered by timestamp; adding a report older than the latest
  stored one is rejected.

## Self-hosted LLM

OpenRouter is the default and needs no GPU. On a machine with an NVIDIA GPU,
the agent can instead use a model served by SGLang in Docker
([ADR 0016](docs/adrs/0016_self_host_the_llm_with_sglang.md)). This needs the
NVIDIA driver and the NVIDIA Container Toolkit (Linux or Windows with WSL2).

1. Generate `SGLANG_API_KEY` and add it to `.env`. It is not issued by any
   provider: it is a secret you create yourself, and it only has to match on
   both sides. The `sglang` service starts the server with it (`--api-key`),
   and the agent sends the same value from `.env`, so one entry covers both.
   Any random string works, e.g.:

   ```bash
   echo "SGLANG_API_KEY=\"$(openssl rand -hex 32)\"" >> .env
   ```

   The server rejects requests without the matching key. Set `HF_TOKEN`
   as well for gated models.
2. Set `system.llm: configs/llm/sglang.yaml` in
   `configs/application/local.yaml`.
3. Build, start the server and run the agent:

```bash
docker compose -f docker/compose.yaml build
docker compose -f docker/compose.yaml --profile sglang up -d sglang
docker compose -f docker/compose.yaml --profile sglang run --rm agent
```

The first start downloads the model. The `sglang` service in
`docker/compose.yaml` sets the model (`--model-path`, which must match
`model_name` in `configs/llm/sglang.yaml`) and its
[tool-call parser](https://docs.sglang.io/advanced_features/tool_parser.html),
which turns the model's tool-call text into OpenAI `tool_calls`; change both
together. The default, Qwen2.5-7B-Instruct-AWQ with a 16k context, fits a
10 GB GPU. When the agent runs on the host instead of in Docker, use
`base_url: http://localhost:30000/v1`.

## Trace

Agent runs are traced to a local Phoenix server, which starts automatically
with the agent (log: `data/harness/phoenix.log`).

To view traces, open [localhost:6006](http://localhost:6006) and select the
**release-compass** project.

Tracing is configured in `configs/trace/trace.yaml`:

- `enabled: false` turns tracing off.
- `auto_start: false` skips launching Phoenix, so you run it yourself.

## Environment

API keys are read only from the `.env` file in the project root (values set in the shell are ignored). The keys needed depend on the `api_key_env` field of the LLM config and the `token_env` field of the CI/CD config:

| Key | Used by | Description |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | `configs/llm/openrouter.yaml` | API key for OpenRouter |
| `GITHUB_DISPATCH_TOKEN` | `configs/cicd/github_dispatch.yaml` | Fine-grained GitHub PAT for the target repository with *Contents: Read and write*; without it, only `cicd_tool` fails (see [GitHub dispatch token](#github-dispatch-token)) |

Create `.env` from the template [`.env.example`](.env.example):

```bash
cp .env.example .env
```

```dotenv
OPENROUTER_API_KEY="sk-or-..."
GITHUB_DISPATCH_TOKEN="github_pat_..."
```

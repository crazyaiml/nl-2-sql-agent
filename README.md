# NL-2-SQL Reasoning Agent
This repository contains a natural language agent that connects to a SQL database, learns schema + domain context, and answers questions using a ReAct SQL loop.

<a href="https://superml.dev/tools/nl-2-sql-agent" target="_blank" rel="noopener noreferrer">
  <img src="https://superml.dev/api/badge/nl-2-sql-agent.svg" alt="NL-2-SQL-Agent listed on SuperML" width="210" height="44" />
</a>

It can:
- Connect to any SQL database supported by SQLAlchemy
- Introspect table/column schema automatically
- Bootstrap a domain YAML from natural language description
- Route tables/metrics and reason iteratively with grounded SQL evidence
- Enforce read-only SQL validation before query execution

| File | Role |
|------|------|
| src/nl2sql/agent.py | CLI entry point — interactive + single-question modes |
| src/nl2sql/db.py | DB connection, schema introspection, safe query execution |
| src/nl2sql/router.py | Two-stage routing — tables then metrics |
| src/nl2sql/react_engine.py | ReAct loop — hypothesis → SQL → observe → repeat |
| src/nl2sql/domain_bootstrap.py | Auto-generate domain YAML for unknown domains |
| domains/trading.yaml | Domain config for your trading DB |

## Setup

1. Install dependencies

```bash
uv pip install --python .venv/bin/python -r requirements.txt
```

2. Configure environment (`.env`)

```bash
# LLM
GEMINI_API_KEY=your_key

# Preferred: one URL works for any SQLAlchemy-supported database
DATABASE_URL=postgresql+psycopg2://user:password@localhost:5432/dbname

# Backward-compatible PostgreSQL vars (used if DATABASE_URL is missing)
DATABASE_HOST=localhost
DATABASE_PORT=5432
DATABASE_NAME=dbName
DATABASE_USER=dbUser
DATABASE_PASSWORD=dbPassword
```

Examples for `DATABASE_URL`:
- PostgreSQL: `postgresql+psycopg2://dbUser:dbPassword@host:5432/dbName`
- MySQL: `mysql+pymysql://dbUser:dbPassword@host:3306/dbName`
- SQLite: `sqlite:///local.db`
- SQL Server: `mssql+pyodbc://dbUser:dbPassword@host/dbName?driver=ODBC+Driver+18+for+SQL+Server`

## Run

### Interactive mode
```bash
PYTHONPATH=src python -m nl2sql.agent
```

### Single question
```bash
PYTHONPATH=src python -m nl2sql.agent -q "Why is my portfolio down?" --trace
```

### Unknown domain (auto-bootstrap + save YAML)
```bash
PYTHONPATH=src python -m nl2sql.agent --bootstrap "This is a hospital patient records database" --save-domain domains/generated.yaml
```

### API server
```bash
PYTHONPATH=src .venv/bin/python -m uvicorn nl2sql.api:app --host 0.0.0.0 --port 8000 --reload
```

Health check:

```bash
curl http://127.0.0.1:8000/healthz
```

Query endpoint:

```bash
curl -X POST http://127.0.0.1:8000/v1/query \
   -H "Content-Type: application/json" \
   -d '{
      "question": "Why is my portfolio down?",
      "domain_path": "domains/trading.yaml",
      "include_trace": true
   }'
```

Bootstrap endpoint:

```bash
curl -X POST http://127.0.0.1:8000/v1/bootstrap \
   -H "Content-Type: application/json" \
   -d '{
      "description": "This is a stock portfolio monitoring database",
      "save_path": "domains/generated.yaml"
   }'
```

## Architecture

Flow:
1. User asks a natural language question.
2. Router chooses relevant tables and domain metrics.
3. ReAct engine generates one SQL step at a time.
4. SQL safety layer validates query as read-only.
5. Database executes query and returns evidence.
6. ReAct engine synthesizes grounded answer.

```text
User Question
   |
   v
router.py (table + metric routing)
   |
   v
react_engine.py (ReAct loop)
   |
   v
db.py SQL guard (single-statement read-only)
   |
   v
Database via SQLAlchemy
   |
   v
Grounded Answer + Trace
```

## Recommended prep workflow (for new DBs)
1. Set `DATABASE_URL` and verify connectivity with interactive mode.
2. Bootstrap domain config and save it:
   `PYTHONPATH=src python -m nl2sql.agent --bootstrap "<your business domain>" --save-domain domains/generated.yaml`
3. Start asking questions with trace mode enabled for verification.
4. Promote/refine generated domain YAML into a curated domain file for your use case.

## Demo script (for GitHub showcase)

One-command live demo:

```bash
bash scripts/demo_recording.sh
```

Default domain description can come from `.env`:

```bash
DATABASE_DOMAIN_DESC=Stock Portfolio Monitoring
```

Optional domain override:

```bash
bash scripts/demo_recording.sh "This is a healthcare operations database"
```

Precedence for demo domain description:
1. First CLI argument to `scripts/demo_recording.sh`
2. `DATABASE_DOMAIN_DESC` from environment or `.env`
3. Built-in fallback (`This is a logistics operations database`)

Optional interactive handoff at the end:

```bash
DEMO_INTERACTIVE=true bash scripts/demo_recording.sh
```

1. Bootstrap a domain for an unfamiliar database:
   `PYTHONPATH=src python -m nl2sql.agent --bootstrap "This is a logistics operations database" --save-domain domains/generated.yaml`
2. Ask a root-cause question with trace:
   `PYTHONPATH=src python -m nl2sql.agent -q "Why did fulfillment delays spike this week?" --trace --domain domains/generated.yaml`
3. Run interactive mode:
   `PYTHONPATH=src python -m nl2sql.agent --domain domains/generated.yaml`
4. Ask broad + specific prompts:
   - `What changed in the last 7 days?`
   - `Which segment contributes most to the decline?`
   - `What is the strongest hypothesis and supporting evidence?`

## Testing

Install dev dependencies:

```bash
uv pip install --python .venv/bin/python -e .[dev]
```

Run tests:

```bash
.venv/bin/python -m pytest -q
```

## Safety notes
- Only single-statement read-only SQL is executed.
- DDL/DML statements (INSERT/UPDATE/DELETE/DROP/ALTER...) are blocked.
- Result rows are capped per query for stable CLI outputs.
# NL-2-SQL Reasoning Agent

A grounded NL-to-SQL agent that inspects your database schema, builds a lightweight domain model, and answers analytical questions using iterative, read-only SQL.

This project is built for cases where users want to ask business questions in natural language — including drill-down and root-cause style questions such as:

- Why is my portfolio down?
- What changed in the last 7 days?
- Which segment contributes most to the decline?
- What evidence supports that conclusion?

Rather than relying on one-shot text-to-SQL generation, this agent uses a routing + reasoning loop:
- understand the question
- identify likely tables and metrics
- generate one SQL step at a time
- validate the query as read-only
- inspect results
- continue until it has enough evidence to answer

## What this project is

This repository is a reasoning-based analytics agent for SQL databases. It combines:

- **schema introspection** to understand tables and columns
- **domain bootstrapping** to generate an initial semantic/domain YAML from a business description
- **table and metric routing** to narrow the search space
- **iterative SQL reasoning** to investigate questions step by step
- **read-only SQL enforcement** before execution

It is designed to help bridge the gap between raw database structure and business-facing analytical questions.

## What this project is not

This project does **not** claim to create a full enterprise ontology or a complete knowledge graph automatically.

What it generates is better described as a **lightweight semantic domain model** — useful for grounding NL-to-SQL and reasoning, but still meant to be reviewed and refined for production use.

For serious enterprise usage, you should expect to add:
- curated metric definitions
- business-approved relationships and entity mappings
- role-aware access controls
- validation and observability around generated query plans
- governance over domain YAML evolution

## Core capabilities

- Connect to any SQL database supported by SQLAlchemy
- Introspect table and column schema automatically
- Bootstrap a domain YAML from a natural language description
- Route relevant tables and metrics for a given question
- Run a ReAct-style SQL loop with grounded evidence
- Enforce read-only SQL validation before execution
- Return a final answer with optional reasoning trace

## Repository structure

| File | Responsibility |
|------|----------------|
| `src/nl2sql/agent.py` | CLI entry point for interactive and single-question execution |
| `src/nl2sql/db.py` | Database connection, schema introspection, and safe query execution |
| `src/nl2sql/router.py` | Two-stage routing for tables and metrics |
| `src/nl2sql/react_engine.py` | Iterative reasoning loop: hypothesis → SQL → observe → repeat |
| `src/nl2sql/domain_bootstrap.py` | Bootstraps a domain YAML for unfamiliar databases |
| `src/nl2sql/api.py` | FastAPI server exposing health, query, and bootstrap endpoints |
| `domains/trading.yaml` | Example domain config for a trading/portfolio database |

## How it works

### 1. Inspect the database
The agent reads schema metadata from the target SQL database using SQLAlchemy.

### 2. Build or load domain context
For known use cases, it can use a curated domain YAML. For unknown databases, it can bootstrap an initial domain YAML from a business description and schema structure.

### 3. Route the question
The router narrows the search space by selecting likely tables and relevant metrics before SQL generation starts.

### 4. Reason iteratively
Instead of generating one large SQL query immediately, the agent works step by step:
- form a hypothesis
- run a read-only SQL query
- inspect returned evidence
- refine the next step
- synthesize an answer when confidence is sufficient

### 5. Enforce safety
Every SQL statement is validated before execution. Only single-statement read-only SQL is allowed.

## Architecture

```text
User Question
   |
   v
router.py (table + metric routing)
   |
   v
react_engine.py (iterative reasoning loop)
   |
   v
db.py SQL guard (single-statement read-only validation)
   |
   v
Database via SQLAlchemy
   |
   v
Grounded Answer + Optional Trace
```

## Setup

### 1. Install dependencies

```bash
uv pip install --python .venv/bin/python -r requirements.txt
```

### 2. Configure environment
Create a `.env` file:

```bash
# LLM
GEMINI_API_KEY=your_key

# Preferred: one URL works for any SQLAlchemy-supported database
DATABASE_URL=postgresql+psycopg2://user:password@localhost:5432/dbname

# Backward-compatible PostgreSQL vars (used if DATABASE_URL is missing)
DATABASE_HOST=localhost
DATABASE_PORT=5432
DATABASE_NAME=dbName
DATABASE_USER=dbUser
DATABASE_PASSWORD=dbPassword
```

Examples for `DATABASE_URL`:
- PostgreSQL: `postgresql+psycopg2://dbUser:dbPassword@host:5432/dbName`
- MySQL: `mysql+pymysql://dbUser:dbPassword@host:3306/dbName`
- SQLite: `sqlite:///local.db`
- SQL Server: `mssql+pyodbc://dbUser:dbPassword@host/dbName?driver=ODBC+Driver+18+for+SQL+Server`

## Usage

### Interactive mode

```bash
PYTHONPATH=src python -m nl2sql.agent
```

### Ask a single question

```bash
PYTHONPATH=src python -m nl2sql.agent -q "Why is my portfolio down?" --trace
```

### Bootstrap a domain for an unfamiliar database

```bash
PYTHONPATH=src python -m nl2sql.agent --bootstrap "This is a hospital patient records database" --save-domain domains/generated.yaml
```

### Run the API server

```bash
PYTHONPATH=src .venv/bin/python -m uvicorn nl2sql.api:app --host 0.0.0.0 --port 8000 --reload
```

## API examples

### Health check

```bash
curl http://127.0.0.1:8000/healthz
```

### Query endpoint

```bash
curl -X POST http://127.0.0.1:8000/v1/query \
  -H "Content-Type: application/json" \
  -d '{
    "question": "Why is my portfolio down?",
    "domain_path": "domains/trading.yaml",
    "include_trace": true
  }'
```

### Bootstrap endpoint

```bash
curl -X POST http://127.0.0.1:8000/v1/bootstrap \
  -H "Content-Type: application/json" \
  -d '{
    "description": "This is a stock portfolio monitoring database",
    "save_path": "domains/generated.yaml"
  }'
```

## Recommended workflow for a new database

1. Set `DATABASE_URL` and verify connectivity in interactive mode.
2. Bootstrap an initial domain YAML:
   ```bash
   PYTHONPATH=src python -m nl2sql.agent --bootstrap "<your business domain>" --save-domain domains/generated.yaml
   ```
3. Ask questions with `--trace` enabled to inspect reasoning and evidence.
4. Refine the generated YAML into a curated domain file for your real use case.
5. Reuse the curated domain file for more consistent routing and answers.

## Example demo flow

1. Bootstrap a domain for an unfamiliar database:
   ```bash
   PYTHONPATH=src python -m nl2sql.agent --bootstrap "This is a logistics operations database" --save-domain domains/generated.yaml
   ```
2. Ask a root-cause question:
   ```bash
   PYTHONPATH=src python -m nl2sql.agent -q "Why did fulfillment delays spike this week?" --trace --domain domains/generated.yaml
   ```
3. Continue in interactive mode:
   ```bash
   PYTHONPATH=src python -m nl2sql.agent --domain domains/generated.yaml
   ```
4. Try follow-up prompts such as:
   - `What changed in the last 7 days?`
   - `Which segment contributes most to the decline?`
   - `What is the strongest hypothesis and supporting evidence?`

## Demo script

One-command live demo:

```bash
bash scripts/demo_recording.sh
```

Default domain description can come from `.env`:

```bash
DATABASE_DOMAIN_DESC=Stock Portfolio Monitoring
```

Optional override:

```bash
bash scripts/demo_recording.sh "This is a healthcare operations database"
```

Precedence for the demo domain description:
1. First CLI argument to `scripts/demo_recording.sh`
2. `DATABASE_DOMAIN_DESC` from environment or `.env`
3. Built-in fallback: `This is a logistics operations database`

Optional interactive handoff at the end:

```bash
DEMO_INTERACTIVE=true bash scripts/demo_recording.sh
```

## Testing

Install dev dependencies:

```bash
uv pip install --python .venv/bin/python -e .[dev]
```

Run tests:

```bash
.venv/bin/python -m pytest -q
```

## Safety

- Only single-statement read-only SQL is executed
- DDL/DML statements such as `INSERT`, `UPDATE`, `DELETE`, `DROP`, and `ALTER` are blocked
- Result rows are capped per query for stable outputs and safer inspection

## Why this repo matters

Most NL-to-SQL demos stop at query generation. Real analytical questioning needs more than that.

Users do not just ask:
- “Show me table X”

They ask:
- “Why did this metric move?”
- “What changed recently?”
- “Which factor contributed most?”
- “What evidence supports this answer?”

That requires iterative investigation, not just SQL autocomplete.

This repo is an attempt to move from **text-to-query** toward **grounded analytical reasoning over structured data**.

## Positioning

A practical way to describe this repo:

> A guarded NL-to-SQL reasoning agent that learns schema and domain context, then answers analytical questions using iterative, evidence-backed SQL.

A blunter version:

> Not magic database intelligence — a controlled analytics agent that turns business questions into grounded SQL investigation steps.

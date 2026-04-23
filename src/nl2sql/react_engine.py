"""
ReAct reasoning engine.

Each iteration:
  THOUGHT  — LLM states its hypothesis and what data it needs
  SQL      — LLM writes a SQL query (or null if it has enough)
  OBSERVE  — agent executes SQL, feeds results back
  ANSWER   — LLM produces final grounded answer
"""

import json
import re
from google import genai
from google.genai import types

from .db import Database

MAX_ITERATIONS = 6
MAX_RESULT_ROWS = 60

_SYSTEM_PROMPT = """You are a diagnostic reasoning agent for a {domain} database.

Your job is to answer the user's question by querying the database step by step, like a domain expert analyst.

## Available Tables & Schema
{schema}

## Domain Metrics & Causal Chains
{metrics}

## Causal Hints
{causal_hints}

## How to reason
1. Break the question into hypotheses — what could explain the situation?
2. For each hypothesis, write a SQL query that CONFIRMS or DENIES it
3. After each result, update your understanding
4. Only conclude when data supports your answer — never guess

## Output format (STRICT — one JSON object per response)
While investigating:
{{
  "thought": "<your current hypothesis and reasoning>",
  "sql": "<single valid SQL query>",
  "done": false
}}

When you have enough evidence:
{{
  "thought": "<final synthesis>",
  "sql": null,
  "done": true,
  "answer": "<full human-readable answer citing specific data points from your queries>"
}}

Rules:
- Write only ONE SQL query per response
- SQL must only use tables listed in the schema above
- Never hallucinate data — every claim in your answer must cite a query result
- If a query returns no rows, state that as evidence too
- The answer must be in plain English, written like a domain expert explaining to a business user
"""

_OBSERVATION_TEMPLATE = """Query executed successfully.

SQL: {sql}

Result ({row_count} rows):
{result}

Continue your analysis. If you have enough evidence, set done=true and write your final answer.
If you need more data, write your next SQL query."""

_ERROR_TEMPLATE = """Query failed with error: {error}

SQL attempted: {sql}

Try a corrected query or proceed with available evidence."""

_FORCE_ANSWER_PROMPT = """You've reached the maximum number of queries. Based on all evidence collected so far, write your final answer now.

Evidence collected:
{evidence_summary}

Output JSON with done=true and your answer."""


class ReActEngine:
    def __init__(self, client: genai.Client, model: str, db: Database, context: dict):
        self.client = client
        self.model = model
        self.db = db
        self.context = context

    def run(self, question: str) -> tuple[str, list[dict]]:
        """
        Run the ReAct loop for a question.
        Returns (final_answer, trace).
        """
        system = self._build_system_prompt()
        history = []
        trace = []
        evidence = []

        current_message = (
            f"System context:\n{system}\n\n"
            f"User question: {question}\n\n"
            "Begin your diagnostic analysis. Output JSON only."
        )

        for iteration in range(MAX_ITERATIONS):
            history.append({"role": "user", "parts": [{"text": current_message}]})

            response = self.client.models.generate_content(
                model=self.model,
                contents=history,
            )
            reply_text = response.text
            history.append({"role": "model", "parts": [{"text": reply_text}]})

            parsed = _parse_response(reply_text)
            if parsed is None:
                parsed = {"thought": reply_text, "sql": None, "done": True, "answer": reply_text}

            step = {
                "iteration": iteration + 1,
                "thought": parsed.get("thought", ""),
                "sql": parsed.get("sql"),
                "done": parsed.get("done", False),
            }

            if parsed.get("done"):
                step["answer"] = parsed.get("answer", "")
                trace.append(step)
                return parsed.get("answer", "No answer generated."), trace

            sql = (parsed.get("sql") or "").strip()
            if not sql:
                step["done"] = True
                step["answer"] = parsed.get("answer", "Insufficient data to answer.")
                trace.append(step)
                return step["answer"], trace

            rows, error = self.db.execute_safe(sql)

            if error:
                step["error"] = error
                trace.append(step)
                current_message = _ERROR_TEMPLATE.format(sql=sql, error=error)
            else:
                result_text = _format_rows(rows)
                step["result_preview"] = result_text[:400]
                evidence.append({"sql": sql, "rows": rows, "summary": result_text[:300]})
                trace.append(step)
                current_message = _OBSERVATION_TEMPLATE.format(
                    sql=sql,
                    row_count=len(rows),
                    result=result_text,
                )

        # Force final answer after max iterations
        evidence_summary = "\n\n".join(
            f"Query {i+1}: {e['sql']}\nResult: {e['summary']}"
            for i, e in enumerate(evidence)
        )
        history.append({"role": "user", "parts": [{"text": _FORCE_ANSWER_PROMPT.format(evidence_summary=evidence_summary)}]})
        response = self.client.models.generate_content(model=self.model, contents=history)
        parsed = _parse_response(response.text)
        answer = parsed.get("answer", response.text) if parsed else response.text
        trace.append({"iteration": MAX_ITERATIONS + 1, "thought": "forced final answer", "done": True, "answer": answer})
        return answer, trace

    def _build_system_prompt(self) -> str:
        schema_lines = []
        for tbl, info in self.context.get("tables", {}).items():
            cols = ", ".join(
                f"{c['name']} ({c['type']})"
                for c in info.get("columns", [])
            )
            schema_lines.append(f"Table: {tbl}\nColumns: {cols}")
            samples = info.get("sample", [])
            if samples:
                schema_lines.append(f"Sample: {json.dumps(samples[0], default=str)[:300]}")
            schema_lines.append("")

        metrics_lines = []
        for name, meta in self.context.get("metrics", {}).items():
            metrics_lines.append(
                f"- {name}: table={meta.get('table','?')}, "
                f"key_columns={meta.get('key_columns', [])}, "
                f"description={meta.get('description','')}"
            )
            causal = meta.get("causal_chain", [])
            if causal:
                metrics_lines.append(f"  causal chain: {' -> '.join(causal)}")

        causal_hints = "\n".join(
            f"- {h}" for h in self.context.get("causal_hints", [])
        ) or "None"

        return _SYSTEM_PROMPT.format(
            domain=self.context.get("domain", "business"),
            schema="\n".join(schema_lines) or "No schema loaded.",
            metrics="\n".join(metrics_lines) or "No domain metrics defined.",
            causal_hints=causal_hints,
        )


def _parse_response(text: str) -> dict | None:
    """Extract JSON object from LLM response."""
    try:
        match = re.search(r"\{[\s\S]*\}", text)
        if match:
            return json.loads(match.group())
    except Exception:
        pass
    return None


def _format_rows(rows: list[dict]) -> str:
    if not rows:
        return "No rows returned."
    limited = rows[:MAX_RESULT_ROWS]
    lines = []
    for i, row in enumerate(limited):
        line = " | ".join(f"{k}: {str(v)[:60]}" for k, v in row.items())
        lines.append(f"  {i+1}. {line}")
    if len(rows) > MAX_RESULT_ROWS:
        lines.append(f"  ... ({len(rows) - MAX_RESULT_ROWS} more rows truncated)")
    return "\n".join(lines)

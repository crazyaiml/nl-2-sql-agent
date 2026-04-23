"""
Two-stage routing:
  Stage 1 — pick relevant tables from full schema index
  Stage 2 — pick relevant domain metrics from domain config
"""

import json
import re
from google import genai


_TABLE_ROUTER_PROMPT = """You are a database query router.

Given a user question and a list of database tables with their columns, select the {max_tables} most relevant tables needed to answer the question.

Tables available:
{table_index}

User question: {question}

Return ONLY a valid JSON array of table names, nothing else.
Example: ["table_a", "table_b", "table_c"]
"""

_METRIC_ROUTER_PROMPT = """You are a domain metrics router.

Given a user question and domain metrics, select the most relevant metrics needed to diagnose or answer the question.

Domain: {domain}
Metrics available:
{metric_index}

User question: {question}

Return ONLY a valid JSON array of metric names, nothing else.
Example: ["metric_a", "metric_b"]
"""


def route_tables(
    question: str,
    schema_index: dict,
    client: genai.Client,
    model: str,
    max_tables: int = 5,
) -> list[str]:
    """Stage 1: pick relevant tables for the question."""
    table_lines = []
    for tbl, info in schema_index.items():
        cols = ", ".join(c["name"] for c in info["columns"][:12])
        table_lines.append(f"- {tbl}: [{cols}]")

    prompt = _TABLE_ROUTER_PROMPT.format(
        max_tables=max_tables,
        table_index="\n".join(table_lines),
        question=question,
    )
    response = client.models.generate_content(model=model, contents=prompt)
    return _parse_json_list(response.text, list(schema_index.keys())[:max_tables])


def route_metrics(
    question: str,
    domain_config: dict,
    client: genai.Client,
    model: str,
) -> list[str]:
    """Stage 2: pick relevant domain metrics for the question."""
    metrics = domain_config.get("metrics", {})
    if not metrics:
        return []

    metric_lines = [
        f"- {name}: {meta.get('description', '')}"
        for name, meta in metrics.items()
    ]

    prompt = _METRIC_ROUTER_PROMPT.format(
        domain=domain_config.get("domain", "unknown"),
        metric_index="\n".join(metric_lines),
        question=question,
    )
    response = client.models.generate_content(model=model, contents=prompt)
    return _parse_json_list(response.text, list(metrics.keys())[:4])


def build_context(
    selected_tables: list[str],
    selected_metrics: list[str],
    full_schema: dict,
    domain_config: dict,
) -> dict:
    """Assemble focused context from selected tables + metrics."""
    metrics = domain_config.get("metrics", {})
    selected_metric_configs = {
        m: metrics[m] for m in selected_metrics if m in metrics
    }

    extra_tables = [
        metrics[m]["table"]
        for m in selected_metrics
        if m in metrics and metrics[m].get("table") not in selected_tables
    ]
    all_tables = list(dict.fromkeys(selected_tables + extra_tables))

    return {
        "tables": {t: full_schema[t] for t in all_tables if t in full_schema},
        "metrics": selected_metric_configs,
        "domain": domain_config.get("domain", ""),
        "causal_hints": domain_config.get("causal_hints", []),
    }


def _parse_json_list(text: str, fallback: list[str]) -> list[str]:
    """Extract JSON array from LLM response, return fallback on failure."""
    try:
        match = re.search(r"\[.*?\]", text, re.DOTALL)
        if match:
            return json.loads(match.group())
    except Exception:
        pass
    return fallback

"""
Domain bootstrap — auto-generate domain config YAML when none exists.
"""

import os
import yaml
from google import genai

from .db import Database

_BOOTSTRAP_PROMPT = """You are a domain expert analyst.

Given a database schema and a brief domain description, generate a domain configuration that will help a diagnostic reasoning agent answer business questions.

Domain description: {description}

Database tables and columns:
{schema_summary}

Generate a YAML domain config in this exact structure:
```yaml
domain: <domain name>

metrics:
  <metric_name>:
    table: <table_name>
    key_columns: [col1, col2, col3]
    description: <what this metric measures>
    causal_chain: [driver1, driver2, driver3]

causal_hints:
  - <business rule or diagnostic hint>
  - <another hint>
```

Rules:
- Choose 4-8 meaningful metrics that represent core business KPIs
- key_columns: only real columns from the table
- causal_chain: business drivers that affect this metric (not column names)
- causal_hints: domain knowledge rules that help diagnose problems
- Return ONLY the YAML, no explanation
"""


def load_domain(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        try:
            return yaml.safe_load(f) or {}
        except yaml.YAMLError:
            return {}


def bootstrap_domain(
    db: Database,
    client: genai.Client,
    model: str,
    description: str,
    save_path: str | None = None,
) -> dict:
    schema_index = db.get_schema_index()

    schema_lines = []
    for tbl, info in schema_index.items():
        cols = ", ".join(c["name"] for c in info["columns"][:15])
        schema_lines.append(f"- {tbl}: [{cols}]")

    prompt = _BOOTSTRAP_PROMPT.format(
        description=description,
        schema_summary="\n".join(schema_lines),
    )

    response = client.models.generate_content(model=model, contents=prompt)
    yaml_text = _extract_yaml(response.text)
    try:
        config = yaml.safe_load(yaml_text) or {}
    except yaml.YAMLError:
        config = {"domain": "Unknown", "metrics": {}, "causal_hints": []}

    if save_path and config:
        dir_name = os.path.dirname(save_path)
        if dir_name:
            os.makedirs(dir_name, exist_ok=True)
        with open(save_path, "w") as f:
            yaml.dump(config, f, default_flow_style=False, allow_unicode=True, sort_keys=False)

    return config


def _extract_yaml(text: str) -> str:
    if "```yaml" in text:
        start = text.index("```yaml") + 7
        end = text.index("```", start)
        return text[start:end].strip()
    if "```" in text:
        start = text.index("```") + 3
        end = text.index("```", start)
        return text[start:end].strip()
    return text.strip()

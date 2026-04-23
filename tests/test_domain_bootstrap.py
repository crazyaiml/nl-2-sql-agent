from pathlib import Path

import yaml

from nl2sql.domain_bootstrap import bootstrap_domain, load_domain


class _FakeDB:
    def get_schema_index(self):
        return {
            "orders": {
                "columns": [
                    {"name": "order_id", "type": "integer", "nullable": False},
                    {"name": "amount", "type": "numeric", "nullable": False},
                ]
            }
        }


class _FakeResponse:
    def __init__(self, text: str):
        self.text = text


class _FakeModels:
    def __init__(self, output: str):
        self.output = output

    def generate_content(self, model: str, contents: str):
        return _FakeResponse(self.output)


class _FakeClient:
    def __init__(self, output: str):
        self.models = _FakeModels(output)


def test_load_domain_returns_empty_for_invalid_yaml(tmp_path: Path):
    bad_file = tmp_path / "bad.yaml"
    bad_file.write_text("domain: [unclosed", encoding="utf-8")
    assert load_domain(str(bad_file)) == {}


def test_bootstrap_domain_saves_generated_yaml(tmp_path: Path):
    output = """```yaml
domain: ecommerce
metrics:
  revenue:
    table: orders
    key_columns: [amount]
    description: total order amount
    causal_chain: [traffic, conversion]
causal_hints:
  - Discounts can reduce margin
```"""
    save_path = tmp_path / "generated.yaml"

    config = bootstrap_domain(
        db=_FakeDB(),
        client=_FakeClient(output),
        model="gemini-2.5-flash",
        description="This is an ecommerce database",
        save_path=str(save_path),
    )

    assert config.get("domain") == "ecommerce"
    assert save_path.exists()

    loaded = yaml.safe_load(save_path.read_text(encoding="utf-8"))
    assert loaded.get("metrics", {}).get("revenue", {}).get("table") == "orders"


def test_bootstrap_domain_falls_back_on_bad_yaml(tmp_path: Path):
    save_path = tmp_path / "generated.yaml"

    config = bootstrap_domain(
        db=_FakeDB(),
        client=_FakeClient("domain: [broken"),
        model="gemini-2.5-flash",
        description="This is a finance database",
        save_path=str(save_path),
    )

    assert config == {"domain": "Unknown", "metrics": {}, "causal_hints": []}
    assert save_path.exists()

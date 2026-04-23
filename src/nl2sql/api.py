from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from typing import Any

try:
    from dotenv import load_dotenv
except ModuleNotFoundError:
    def load_dotenv(*args, **kwargs):
        return False
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from google import genai

from .db import Database
from .domain_bootstrap import bootstrap_domain, load_domain
from .react_engine import ReActEngine
from .router import build_context, route_metrics, route_tables

DEFAULT_MODEL = "gemini-2.5-flash"
DEFAULT_DOMAIN_PATH = "domains/trading.yaml"


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1)
    domain_path: str = DEFAULT_DOMAIN_PATH
    domain_config: dict[str, Any] | None = None
    bootstrap_description: str | None = None
    save_domain_path: str | None = None
    include_trace: bool = False


class QueryResponse(BaseModel):
    answer: str
    domain: str
    model: str
    selected_tables: list[str]
    selected_metrics: list[str]
    trace: list[dict[str, Any]] | None = None
    elapsed_ms: int


class BootstrapRequest(BaseModel):
    description: str = Field(..., min_length=1)
    save_path: str | None = None


class BootstrapResponse(BaseModel):
    domain: dict[str, Any]
    saved_to: str | None = None


class HealthResponse(BaseModel):
    status: str
    model: str
    db_dialect: str
    tables_indexed: int


def _resolve_domain_config(
    payload: QueryRequest,
    db: Database,
    client: genai.Client,
    model: str,
) -> dict[str, Any]:
    if payload.domain_config:
        return payload.domain_config

    if payload.bootstrap_description:
        return bootstrap_domain(
            db=db,
            client=client,
            model=model,
            description=payload.bootstrap_description,
            save_path=payload.save_domain_path,
        )

    config = load_domain(payload.domain_path)
    if not config:
        return {"domain": "Unknown", "metrics": {}, "causal_hints": []}
    return config


@asynccontextmanager
async def _lifespan(app: FastAPI):
    load_dotenv()

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set in environment.")

    db = Database()
    schema_index = db.get_schema_index()

    app.state.db = db
    app.state.schema_index = schema_index
    app.state.client = genai.Client(api_key=api_key)
    app.state.model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL)

    try:
        yield
    finally:
        db.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="NL2SQL Agent API",
        version="0.1.0",
        lifespan=_lifespan,
    )

    @app.get("/healthz", response_model=HealthResponse)
    def healthz() -> HealthResponse:
        db: Database = app.state.db
        schema_index: dict[str, Any] = app.state.schema_index
        model: str = app.state.model
        return HealthResponse(
            status="ok",
            model=model,
            db_dialect=db.dialect_name(),
            tables_indexed=len(schema_index),
        )

    @app.post("/v1/bootstrap", response_model=BootstrapResponse)
    def bootstrap(payload: BootstrapRequest) -> BootstrapResponse:
        db: Database = app.state.db
        client: genai.Client = app.state.client
        model: str = app.state.model

        config = bootstrap_domain(
            db=db,
            client=client,
            model=model,
            description=payload.description,
            save_path=payload.save_path,
        )
        return BootstrapResponse(domain=config, saved_to=payload.save_path)

    @app.post("/v1/query", response_model=QueryResponse)
    def query(payload: QueryRequest) -> QueryResponse:
        db: Database = app.state.db
        client: genai.Client = app.state.client
        schema_index: dict[str, Any] = app.state.schema_index
        model: str = app.state.model

        try:
            domain_config = _resolve_domain_config(payload, db, client, model)

            start = time.perf_counter()
            tables = route_tables(payload.question, schema_index, client, model)
            metrics = route_metrics(payload.question, domain_config, client, model)
            full_schema = db.get_full_schema(tables)
            context = build_context(tables, metrics, full_schema, domain_config)
            engine = ReActEngine(client, model, db, context)
            answer, trace = engine.run(payload.question)
            elapsed_ms = int((time.perf_counter() - start) * 1000)

            return QueryResponse(
                answer=answer,
                domain=domain_config.get("domain", "Unknown"),
                model=model,
                selected_tables=tables,
                selected_metrics=metrics,
                trace=trace if payload.include_trace else None,
                elapsed_ms=elapsed_ms,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Query failed: {exc}") from exc

    return app


app = create_app()

#!/usr/bin/env python3
"""
NL Reasoning Agent — Natural Language -> Diagnostic SQL -> Grounded Answer

Usage:
    PYTHONPATH=src python -m nl2sql.agent                          # interactive mode
    PYTHONPATH=src python -m nl2sql.agent --domain domains/awm.yaml
    PYTHONPATH=src python -m nl2sql.agent --bootstrap "This is an IT ticketing database"
    PYTHONPATH=src python -m nl2sql.agent --question "Why is Health sector down?"
    PYTHONPATH=src python -m nl2sql.agent --question "..." --trace
"""

import argparse
import os
import sys

from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from google import genai

from .db import Database
from .router import route_tables, route_metrics, build_context
from .react_engine import ReActEngine
from .domain_bootstrap import load_domain, bootstrap_domain

load_dotenv()
console = Console()

GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_DOMAIN = "domains/trading.yaml"
DEFAULT_BOOTSTRAP_SAVE_PATH = "domains/generated.yaml"


def init_gemini() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        console.print("[red]ERROR: GEMINI_API_KEY not set in .env[/red]")
        sys.exit(1)
    return genai.Client(api_key=api_key)


def answer_question(
    question: str,
    db: Database,
    client: genai.Client,
    domain_config: dict,
    schema_index: dict,
    verbose: bool = False,
) -> str:
    with console.status("[cyan]Routing to relevant tables...[/cyan]"):
        tables = route_tables(question, schema_index, client, GEMINI_MODEL)

    with console.status("[cyan]Selecting domain metrics...[/cyan]"):
        metrics = route_metrics(question, domain_config, client, GEMINI_MODEL)

    if verbose:
        console.print(f"[dim]Tables selected: {tables}[/dim]")
        console.print(f"[dim]Metrics selected: {metrics}[/dim]")

    with console.status("[cyan]Loading schema context...[/cyan]"):
        full_schema = db.get_full_schema(tables)

    context = build_context(tables, metrics, full_schema, domain_config)

    engine = ReActEngine(client, GEMINI_MODEL, db, context)

    console.print()
    with console.status("[bold green]Reasoning...[/bold green]", spinner="dots"):
        answer, trace = engine.run(question)

    if verbose:
        _print_trace(trace)

    return answer


def _print_trace(trace: list[dict]):
    console.print("\n[bold yellow]── Reasoning Trace ──[/bold yellow]")
    for step in trace:
        i = step["iteration"]
        console.print(f"\n[bold cyan]Step {i}[/bold cyan]")
        console.print(f"[dim]Thought:[/dim] {step.get('thought', '')[:300]}")
        if step.get("sql"):
            console.print(f"[dim]SQL:[/dim] [green]{step['sql'][:300]}[/green]")
        if step.get("error"):
            console.print(f"[red]Error: {step['error']}[/red]")
        if step.get("result_preview"):
            console.print(f"[dim]Result preview:[/dim] {step['result_preview'][:300]}")
    console.print("[bold yellow]─────────────────────[/bold yellow]\n")


def interactive_loop(db, client, domain_config, schema_index, save_domain_path: str):
    domain_name = domain_config.get("domain", "Unknown Domain")
    console.print(Panel(
        f"[bold green]NL Reasoning Agent[/bold green]\n"
        f"Domain: [cyan]{domain_name}[/cyan]\n"
        f"Model:  [cyan]{GEMINI_MODEL}[/cyan]\n\n"
        "[dim]Commands:\n"
        "  quit              — exit\n"
        "  trace             — toggle reasoning trace\n"
        "  bootstrap <desc>  — switch domain by description[/dim]",
        title="Agent Ready",
        border_style="green",
    ))

    show_trace = False

    while True:
        try:
            question = console.input("\n[bold white]You:[/bold white] ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]Goodbye.[/dim]")
            break

        if not question:
            continue

        if question.lower() == "quit":
            console.print("[dim]Goodbye.[/dim]")
            break

        if question.lower() == "trace":
            show_trace = not show_trace
            console.print(f"[dim]Reasoning trace: {'ON' if show_trace else 'OFF'}[/dim]")
            continue

        if question.lower().startswith("bootstrap "):
            description = question[10:].strip()
            console.print(f"[cyan]Bootstrapping domain: {description}[/cyan]")
            with console.status("Generating domain config..."):
                domain_config = bootstrap_domain(
                    db,
                    client,
                    GEMINI_MODEL,
                    description,
                    save_path=save_domain_path,
                )
            console.print(f"[green]Domain: {domain_config.get('domain', 'Unknown')}[/green]")
            console.print(f"[dim]Saved to {save_domain_path}[/dim]")
            continue

        try:
            answer = answer_question(
                question, db, client, domain_config, schema_index, verbose=show_trace
            )
            console.print("\n[bold green]Agent:[/bold green]")
            console.print(Panel(Markdown(answer), border_style="green", padding=(1, 2)))
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            raise


def main():
    parser = argparse.ArgumentParser(description="NL Reasoning Agent")
    parser.add_argument("--domain", default=DEFAULT_DOMAIN, help="Path to domain YAML config")
    parser.add_argument("--question", "-q", help="Single question (non-interactive)")
    parser.add_argument("--bootstrap", help="Auto-generate domain from description")
    parser.add_argument(
        "--save-domain",
        default=DEFAULT_BOOTSTRAP_SAVE_PATH,
        help="Path to save generated bootstrap domain YAML",
    )
    parser.add_argument("--trace", action="store_true", help="Show reasoning trace")
    args = parser.parse_args()

    client = init_gemini()

    with console.status("Connecting to database..."):
        db = Database()

    with console.status("Loading schema index..."):
        schema_index = db.get_schema_index()

    console.print(
        f"[dim]Connected to {db.dialect_name()} database. "
        f"{len(schema_index)} tables indexed.[/dim]"
    )

    if args.bootstrap:
        with console.status("Bootstrapping domain config..."):
            domain_config = bootstrap_domain(
                db,
                client,
                GEMINI_MODEL,
                args.bootstrap,
                save_path=args.save_domain,
            )
        console.print(f"[dim]Saved generated domain config to {args.save_domain}[/dim]")
    else:
        domain_config = load_domain(args.domain)
        if not domain_config:
            console.print(f"[yellow]No domain config at {args.domain}. Running without domain context.[/yellow]")
            domain_config = {"domain": "Unknown", "metrics": {}, "causal_hints": []}

    if args.question:
        answer = answer_question(
            args.question, db, client, domain_config, schema_index, verbose=args.trace
        )
        console.print(Panel(Markdown(answer), title="Answer", border_style="green"))
    else:
        interactive_loop(db, client, domain_config, schema_index, args.save_domain)

    db.close()


if __name__ == "__main__":
    main()

from __future__ import annotations

from pathlib import Path

import typer
from dotenv import load_dotenv

from route_iq_eval.cache.store import ResponseCache
from route_iq_eval.catalog.loader import load_eval_config, load_models
from route_iq_eval.exporters.routing_table import dump_table
from route_iq_eval.observability import configure_logging
from route_iq_eval.persistence.store import SqliteStore
from route_iq_eval.providers.openrouter import OpenRouterProvider
from route_iq_eval.runner.engine import BakeOffEngine

app = typer.Typer(no_args_is_help=True, add_completion=False)


def _root() -> Path:
    return Path.cwd()


@app.command("bake-off")
def bake_off(
    config: Path = typer.Option(Path("configs/eval.yaml"), exists=True),
    models: Path = typer.Option(Path("configs/models.yaml"), exists=True),
    db: Path = typer.Option(Path("experiments/bakeoff.db")),
    cache_dir: Path = typer.Option(Path(".cache/responses")),
    out_dir: Path = typer.Option(Path("results")),
    verbose: bool = typer.Option(False, "--verbose"),
) -> None:
    load_dotenv()
    configure_logging(verbose=verbose)
    root = _root()
    run_config = load_eval_config(config)
    catalog = load_models(models)
    engine = BakeOffEngine(
        config=run_config,
        models=catalog,
        provider=OpenRouterProvider(),
        store=SqliteStore(db),
        cache=ResponseCache(cache_dir, enabled=run_config.cache_enabled),
        project_root=root,
    )
    table = engine.run()
    target = out_dir / table.eval_run_id
    dump_table(table, target)
    dump_table(table, out_dir)
    typer.echo(f"Wrote routing table to {target / 'routing_table.json'}")
    typer.echo(f"Actual cost ${table.actual_cost_usd:.6f} / budget ${table.budget_usd:.2f}")


@app.command("estimate")
def estimate(
    config: Path = typer.Option(Path("configs/eval.yaml"), exists=True),
    models: Path = typer.Option(Path("configs/models.yaml"), exists=True),
) -> None:
    load_dotenv()
    configure_logging()
    run_config = load_eval_config(config)
    catalog = load_models(models)
    engine = BakeOffEngine(
        config=run_config,
        models=catalog,
        provider=OpenRouterProvider(),
        store=SqliteStore(Path("experiments/estimate.db")),
        cache=ResponseCache(Path(".cache/responses"), enabled=False),
        project_root=_root(),
    )
    typer.echo(f"Estimated bake-off cost: ${engine._estimate_cost():.4f}")
    typer.echo(f"Configured budget: ${run_config.budget_usd:.2f}")


if __name__ == "__main__":
    app()

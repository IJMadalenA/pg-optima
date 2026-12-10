import typer

app = typer.Typer(no_args_is_help=True)


@app.callback()
def main() -> None:
    """pg-optima CLI."""


@app.command()
def version() -> None:
    """Print the CLI version."""
    typer.echo("pg-optima 0.1.0")

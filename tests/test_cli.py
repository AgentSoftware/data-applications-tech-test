import subprocess
import sys

import pytest

from psc_pipeline.cli import DEFAULT_INPUT, build_parser


def test_help_runs_as_module():
    result = subprocess.run(
        [sys.executable, "-m", "psc_pipeline", "--help"], capture_output=True, text=True
    )
    assert result.returncode == 0
    assert "--input" in result.stdout


def test_defaults(monkeypatch):
    for var in ("INPUT_PATH", "OUTPUT_DIR", "DATABASE_URL", "PSC_DRY_RUN", "LOG_LEVEL"):
        monkeypatch.delenv(var, raising=False)
    args = build_parser().parse_args([])
    assert args.input == DEFAULT_INPUT
    assert args.database_url is None
    assert args.dry_run is False
    assert args.log_level == "INFO"


@pytest.mark.parametrize("value,expected", [("true", True), ("1", True), ("false", False)])
def test_env_vars_feed_defaults(monkeypatch, value, expected):
    # The Helm chart configures the job through env vars, so these must work.
    monkeypatch.setenv("INPUT_PATH", "/data/in.txt.gz")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/psc")
    monkeypatch.setenv("PSC_DRY_RUN", value)
    args = build_parser().parse_args([])
    assert args.input == "/data/in.txt.gz"
    assert args.database_url == "postgresql://u:p@db:5432/psc"
    assert args.dry_run is expected


def test_cli_flags_override_env(monkeypatch):
    monkeypatch.setenv("INPUT_PATH", "/from/env")
    args = build_parser().parse_args(["--input", "/from/flag"])
    assert args.input == "/from/flag"


import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
VALIDATOR_SOURCE = ROOT / "validate_config.py"
CONFIG_SOURCE = ROOT / "config" / "strategy.yaml"


@pytest.fixture
def base_config():
    """Load the real configuration without modifying it."""
    with CONFIG_SOURCE.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file)


def create_test_project(tmp_path, config_text=None):
    """Create an isolated temporary project for one test."""
    project = tmp_path / "ngx_test_project"
    config_dir = project / "config"
    config_dir.mkdir(parents=True)

    shutil.copy2(VALIDATOR_SOURCE, project / "validate_config.py")

    if config_text is not None:
        (config_dir / "strategy.yaml").write_text(
            config_text,
            encoding="utf-8",
        )

    return project


def run_validator(project):
    """Run the validator inside the isolated project."""
    return subprocess.run(
        [sys.executable, "validate_config.py"],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def write_config(project, data):
    """Write a test configuration, never the production configuration."""
    config_file = project / "config" / "strategy.yaml"
    config_file.write_text(
        yaml.safe_dump(
            data,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )


def test_valid_configuration_passes(tmp_path, base_config):
    project = create_test_project(
        tmp_path,
        yaml.safe_dump(base_config, sort_keys=False),
    )

    result = run_validator(project)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "NGX CONFIGURATION VALIDATION PASSED" in result.stdout


def test_missing_configuration_is_rejected(tmp_path):
    project = create_test_project(tmp_path)

    result = run_validator(project)

    assert result.returncode != 0
    assert "File not found" in result.stdout


def test_invalid_yaml_is_rejected(tmp_path):
    project = create_test_project(
        tmp_path,
        "project:\n  market: NGX\n  invalid: [\n",
    )

    result = run_validator(project)

    assert result.returncode != 0
    assert "Invalid YAML" in result.stdout


def test_duplicate_yaml_key_is_rejected(tmp_path, base_config):
    config_text = yaml.safe_dump(base_config, sort_keys=False)
    config_text += "\nproject:\n  market: NGX\n"

    project = create_test_project(tmp_path, config_text)

    result = run_validator(project)

    assert result.returncode != 0
    assert "duplicate key" in result.stdout.lower()


def test_invalid_market_is_rejected(tmp_path, base_config):
    base_config["project"]["market"] = "NASDAQ"

    project = create_test_project(
        tmp_path,
        yaml.safe_dump(base_config, sort_keys=False),
    )

    result = run_validator(project)

    assert result.returncode != 0
    assert "NGX market" in result.stdout


def test_automatic_trading_is_rejected(tmp_path, base_config):
    base_config["project"]["automated_trading"] = True

    project = create_test_project(
        tmp_path,
        yaml.safe_dump(base_config, sort_keys=False),
    )

    result = run_validator(project)

    assert result.returncode != 0
    assert "Automated trading" in result.stdout


def test_invalid_holding_period_is_rejected(tmp_path, base_config):
    base_config["holding_period"]["maximum_sessions"] = 90

    project = create_test_project(
        tmp_path,
        yaml.safe_dump(base_config, sort_keys=False),
    )

    result = run_validator(project)

    assert result.returncode != 0
    assert "Holding period" in result.stdout


def test_missing_engine_is_rejected(tmp_path, base_config):
    base_config["engines"]["selected"] = ["qlib", "kronos"]

    project = create_test_project(
        tmp_path,
        yaml.safe_dump(base_config, sort_keys=False),
    )

    result = run_validator(project)

    assert result.returncode != 0
    assert "approved engines" in result.stdout


def test_missing_category_is_rejected(tmp_path, base_config):
    base_config["categories"] = [
        category
        for category in base_config["categories"]
        if category["id"] != "high_risk"
    ]

    project = create_test_project(
        tmp_path,
        yaml.safe_dump(base_config, sort_keys=False),
    )

    result = run_validator(project)

    assert result.returncode != 0
    assert "approved NGX categories" in result.stdout


def test_incomplete_sorting_columns_are_rejected(tmp_path, base_config):
    base_config["sorting_columns"].pop()

    project = create_test_project(
        tmp_path,
        yaml.safe_dump(base_config, sort_keys=False),
    )

    result = run_validator(project)

    assert result.returncode != 0
    assert "sorting columns" in result.stdout


def test_invalid_engine_type_is_rejected(tmp_path, base_config):
    base_config["engines"]["selected"] = ["qlib", 123]

    project = create_test_project(
        tmp_path,
        yaml.safe_dump(base_config, sort_keys=False),
    )

    result = run_validator(project)

    assert result.returncode != 0
    assert "Engine names must be strings" in result.stdout


def test_empty_configuration_is_rejected(tmp_path):
    project = create_test_project(tmp_path, "")

    result = run_validator(project)

    assert result.returncode != 0
    assert "root must be a YAML mapping" in result.stdout

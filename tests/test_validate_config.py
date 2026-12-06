
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
VALIDATOR_SOURCE = ROOT / "validate_config.py"
CONFIG_SOURCE = ROOT / "config" / "strategy.yaml"

VALIDATION_SUCCESS = "CONFIGURATION VALIDATION: PASSED"

EXPECTED_ENGINES = {
    "qlib",
    "kronos",
    "timesfm",
    "tradingagents",
    "finrl",
}

EXPECTED_CATEGORIES = {
    "blue_chips",
    "growth",
    "dividend",
    "small_mid_caps",
    "high_risk",
}

EXPECTED_COLUMNS = {
    "category",
    "liquidity",
    "volume_and_activity",
    "momentum",
    "estimated_net_return",
    "probability_of_positive_return",
    "risk",
    "holding_period_sessions",
}


@pytest.fixture
def base_config():
    """Load the real project configuration without modifying it."""
    with CONFIG_SOURCE.open("r", encoding="utf-8") as file:
        config = yaml.safe_load(file)

    assert isinstance(config, dict)
    return config


def create_test_project(tmp_path, config_text=None):
    """Create an isolated project for each validator execution."""
    project = tmp_path / "ngx_test_project"
    config_dir = project / "config"
    config_dir.mkdir(parents=True)

    if not VALIDATOR_SOURCE.is_file():
        pytest.fail("validate_config.py does not exist.")

    shutil.copy2(
        VALIDATOR_SOURCE,
        project / "validate_config.py",
    )

    if config_text is not None:
        (config_dir / "strategy.yaml").write_text(
            config_text,
            encoding="utf-8",
        )

    return project


def write_config(project, data):
    """Write test data only inside the temporary project."""
    config_file = project / "config" / "strategy.yaml"

    config_file.write_text(
        yaml.safe_dump(
            data,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )


def run_validator(project):
    """Execute the validator and capture its output."""
    return subprocess.run(
        [sys.executable, "validate_config.py"],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def execute_config(tmp_path, config):
    """Create an isolated project and run the validator."""
    project = create_test_project(tmp_path)
    write_config(project, config)
    return run_validator(project)


def assert_rejected(result):
    """Assert that invalid configuration never passes."""
    assert result.returncode != 0, (
        "Invalid configuration was unexpectedly accepted.\n"
        + result.stdout
        + result.stderr
    )


def assert_accepted(result):
    """Assert that valid configuration passes."""
    assert result.returncode == 0, (
        result.stdout + result.stderr
    )
    assert VALIDATION_SUCCESS in result.stdout


# ---------------------------------------------------------
# BASE CONFIGURATION
# ---------------------------------------------------------

def test_valid_configuration_passes(tmp_path, base_config):
    result = execute_config(tmp_path, base_config)

    assert_accepted(result)
    assert "SIGNALS ONLY" in result.stdout
    assert "Automatic trading: DISABLED" in result.stdout


def test_real_configuration_is_not_modified(base_config):
    """The fixture must load a valid project configuration."""
    assert base_config["project"]["market"] == "NGX"
    assert base_config["project"]["automated_trading"] is False


# ---------------------------------------------------------
# FILE AND YAML SECURITY
# ---------------------------------------------------------

def test_missing_configuration_is_rejected(tmp_path):
    project = create_test_project(tmp_path)

    result = run_validator(project)

    assert_rejected(result)
    assert "Configuration file not found" in result.stdout


def test_empty_configuration_is_rejected(tmp_path):
    project = create_test_project(tmp_path, "")

    result = run_validator(project)

    assert_rejected(result)


def test_invalid_yaml_is_rejected(tmp_path):
    project = create_test_project(
        tmp_path,
        "project:\n  market: NGX\n  invalid: [\n",
    )

    result = run_validator(project)

    assert_rejected(result)
    assert "Invalid YAML" in result.stdout


def test_duplicate_yaml_key_is_rejected(tmp_path, base_config):
    text = yaml.safe_dump(base_config, sort_keys=False)
    text += "\nproject:\n  market: NASDAQ\n"

    project = create_test_project(tmp_path, text)
    result = run_validator(project)

    assert_rejected(result)
    assert "duplicate key" in result.stdout.lower()


def test_yaml_list_at_root_is_rejected(tmp_path):
    project = create_test_project(
        tmp_path,
        "- invalid\n- configuration\n",
    )

    result = run_validator(project)

    assert_rejected(result)


def test_yaml_scalar_at_root_is_rejected(tmp_path):
    project = create_test_project(
        tmp_path,
        "invalid_configuration\n",
    )

    result = run_validator(project)

    assert_rejected(result)


# ---------------------------------------------------------
# ROOT STRUCTURE
# ---------------------------------------------------------

def test_missing_root_section_is_rejected(tmp_path, base_config):
    del base_config["risk"]

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)
    assert "missing required keys" in result.stdout.lower()


def test_unknown_root_section_is_rejected(tmp_path, base_config):
    base_config["unexpected_section"] = {"enabled": True}

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)
    assert "unknown keys" in result.stdout.lower()


def test_null_root_section_is_rejected(tmp_path, base_config):
    base_config["risk"] = None

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_section_with_wrong_type_is_rejected(tmp_path, base_config):
    base_config["project"] = ["NGX"]

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


# ---------------------------------------------------------
# PROJECT AND TRADING SAFETY
# ---------------------------------------------------------

@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("market", "NASDAQ"),
        ("market", "NYSE"),
        ("currency", "USD"),
        ("mode", "automatic_trading"),
    ],
)
def test_invalid_project_settings_are_rejected(
    tmp_path,
    base_config,
    key,
    value,
):
    base_config["project"][key] = value

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


@pytest.mark.parametrize(
    "value",
    [True, 1, "true", None],
)
def test_automated_trading_activation_is_rejected(
    tmp_path,
    base_config,
    value,
):
    base_config["project"]["automated_trading"] = value

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_automatic_orders_cannot_be_enabled(tmp_path, base_config):
    base_config["risk"]["no_automatic_orders"] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


# ---------------------------------------------------------
# HOLDING PERIOD
# ---------------------------------------------------------

@pytest.mark.parametrize(
    ("minimum", "default", "maximum"),
    [
        (0, 8, 60),
        (1, 0, 60),
        (1, 8, 61),
        (10, 8, 20),
        (1, 61, 60),
        (-1, 8, 60),
    ],
)
def test_invalid_holding_period_ranges_are_rejected(
    tmp_path,
    base_config,
    minimum,
    default,
    maximum,
):
    base_config["holding_period"]["minimum_sessions"] = minimum
    base_config["holding_period"]["default_sessions"] = default
    base_config["holding_period"]["maximum_sessions"] = maximum

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


@pytest.mark.parametrize(
    "value",
    [True, 8.5, "8", None],
)
def test_non_integer_holding_period_is_rejected(
    tmp_path,
    base_config,
    value,
):
    base_config["holding_period"]["default_sessions"] = value

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_duplicate_holding_presets_are_rejected(
    tmp_path,
    base_config,
):
    base_config["holding_period"]["allowed_presets"] = [
        3, 5, 8, 8, 10, 15, 20
    ]

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_unsorted_holding_presets_are_rejected(
    tmp_path,
    base_config,
):
    base_config["holding_period"]["allowed_presets"] = [
        3, 8, 5, 10, 15, 20
    ]

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_default_horizon_must_be_a_preset(
    tmp_path,
    base_config,
):
    base_config["holding_period"]["default_sessions"] = 7

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_custom_horizon_must_be_enabled(
    tmp_path,
    base_config,
):
    base_config["holding_period"]["allow_custom"] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_official_calendar_must_be_enabled(
    tmp_path,
    base_config,
):
    base_config["holding_period"][
        "use_official_trading_calendar"
    ] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


# ---------------------------------------------------------
# CATEGORIES AND HIGH RISK
# ---------------------------------------------------------

def test_missing_category_is_rejected(tmp_path, base_config):
    base_config["categories"] = [
        item
        for item in base_config["categories"]
        if item["id"] != "high_risk"
    ]

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_duplicate_category_is_rejected(tmp_path, base_config):
    base_config["categories"].append(
        dict(base_config["categories"][0])
    )

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


@pytest.mark.parametrize(
    "key",
    [
        "warning_required",
        "separate_risk_label",
        "included_in_general_ranking",
    ],
)
def test_high_risk_protection_cannot_be_disabled(
    tmp_path,
    base_config,
    key,
):
    high_risk = next(
        item
        for item in base_config["categories"]
        if item["id"] == "high_risk"
    )

    high_risk[key] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_high_risk_guaranteed_return_is_rejected(
    tmp_path,
    base_config,
):
    high_risk = next(
        item
        for item in base_config["categories"]
        if item["id"] == "high_risk"
    )

    high_risk["guaranteed_return"] = True

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_unknown_category_is_rejected(tmp_path, base_config):
    base_config["categories"][0]["unexpected"] = True

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


# ---------------------------------------------------------
# LIQUIDITY
# ---------------------------------------------------------

def test_missing_liquidity_level_is_rejected(
    tmp_path,
    base_config,
):
    base_config["liquidity"]["classification"].remove("low")

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_duplicate_liquidity_level_is_rejected(
    tmp_path,
    base_config,
):
    base_config["liquidity"]["classification"].append("high")

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_missing_liquidity_metric_is_rejected(
    tmp_path,
    base_config,
):
    base_config["liquidity"]["metrics"].pop()

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_low_liquidity_warning_is_mandatory(
    tmp_path,
    base_config,
):
    base_config["liquidity"]["low_liquidity_warning"] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_unexecutable_signals_must_be_rejected(
    tmp_path,
    base_config,
):
    base_config["liquidity"]["reject_unexecutable_signals"] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


# ---------------------------------------------------------
# RANKING AND SORTING
# ---------------------------------------------------------

def test_incomplete_sorting_columns_are_rejected(
    tmp_path,
    base_config,
):
    base_config["sorting_columns"].pop()

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_duplicate_sorting_column_is_rejected(
    tmp_path,
    base_config,
):
    base_config["sorting_columns"].append("risk")

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_unknown_sorting_column_is_rejected(
    tmp_path,
    base_config,
):
    base_config["sorting_columns"].append("random_metric")

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_wrong_primary_ranking_metric_is_rejected(
    tmp_path,
    base_config,
):
    base_config["ranking"]["primary_metric"] = "gross_return"

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_top_ten_limit_is_mandatory(tmp_path, base_config):
    base_config["ranking"]["maximum_results"] = 20

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_boolean_is_not_valid_top_ten_limit(
    tmp_path,
    base_config,
):
    base_config["ranking"]["maximum_results"] = True

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


# ---------------------------------------------------------
# PREDICTION AND RISK
# ---------------------------------------------------------

@pytest.mark.parametrize(
    "key",
    [
        "forecast_entry_price",
        "forecast_exit_price",
        "forecast_net_return",
        "forecast_probability",
        "forecast_downside_risk",
        "include_fees_and_slippage",
        "calibrate_probability_on_historical_results",
    ],
)
def test_required_prediction_controls_cannot_be_disabled(
    tmp_path,
    base_config,
    key,
):
    base_config["prediction"][key] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


@pytest.mark.parametrize(
    "key",
    [
        "capital_preservation_priority",
        "high_risk_category_warning",
        "no_automatic_orders",
        "no_guaranteed_profit_claims",
        "reject_incomplete_data",
        "reject_unexecutable_signals",
        "require_out_of_sample_validation",
    ],
)
def test_required_risk_controls_cannot_be_disabled(
    tmp_path,
    base_config,
    key,
):
    base_config["risk"][key] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


# ---------------------------------------------------------
# ENGINES
# ---------------------------------------------------------

def test_all_five_engines_are_required(tmp_path, base_config):
    base_config["engines"]["selected"] = [
        "qlib",
        "kronos",
    ]

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_duplicate_engine_is_rejected(tmp_path, base_config):
    base_config["engines"]["selected"].append("qlib")

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_invalid_engine_type_is_rejected(tmp_path, base_config):
    base_config["engines"]["selected"] = [
        "qlib",
        "kronos",
        123,
        "timesfm",
        "tradingagents",
        "finrl",
    ]

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_unverified_engines_cannot_be_claimed_operational(
    tmp_path,
    base_config,
):
    base_config["engines"][
        "never_claim_uninstalled_engine_is_running"
    ] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


# ---------------------------------------------------------
# DATA INTEGRITY
# ---------------------------------------------------------

def test_paid_or_unverified_data_policy_is_rejected(
    tmp_path,
    base_config,
):
    base_config["data"]["source_policy"] = "paid_data"

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


def test_wrong_currency_is_rejected(tmp_path, base_config):
    base_config["data"]["currency"] = "USD"

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


@pytest.mark.parametrize(
    "key",
    [
        "never_invent_missing_prices",
        "record_source_and_timestamp",
        "document_data_gaps",
    ],
)
def test_data_integrity_controls_are_mandatory(
    tmp_path,
    base_config,
    key,
):
    base_config["data"][key] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


# ---------------------------------------------------------
# INTERFACE
# ---------------------------------------------------------

@pytest.mark.parametrize(
    "key",
    [
        "show_eight_sorting_columns",
        "show_seven_company_details",
        "customizable_holding_period",
        "show_liquidity_classification",
        "show_high_risk_warning",
    ],
)
def test_required_interface_features_cannot_be_disabled(
    tmp_path,
    base_config,
    key,
):
    base_config["interface"][key] = False

    result = execute_config(tmp_path, base_config)

    assert_rejected(result)


# ---------------------------------------------------------
# EXECUTION SAFETY
# ---------------------------------------------------------

def test_validator_does_not_modify_production_configuration(
    tmp_path,
    base_config,
):
    original = CONFIG_SOURCE.read_bytes()

    result = execute_config(tmp_path, base_config)

    assert_accepted(result)
    assert CONFIG_SOURCE.read_bytes() == original


def test_validator_exits_with_zero_for_valid_config(
    tmp_path,
    base_config,
):
    result = execute_config(tmp_path, base_config)

    assert result.returncode == 0


def test_validator_returns_nonzero_for_invalid_config(
    tmp_path,
    base_config,
):
    base_config["project"]["market"] = "INVALID"

    result = execute_config(tmp_path, base_config)

    assert result.returncode != 0
    

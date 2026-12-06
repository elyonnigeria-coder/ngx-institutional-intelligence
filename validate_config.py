
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml
from yaml.constructor import ConstructorError


ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config" / "strategy.yaml"


EXPECTED_ROOT_KEYS = {
    "project",
    "universe",
    "holding_period",
    "categories",
    "liquidity",
    "sorting_columns",
    "ranking",
    "prediction",
    "risk",
    "engines",
    "data",
    "interface",
}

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

EXPECTED_LIQUIDITY = {
    "high",
    "intermediate",
    "low",
}

EXPECTED_LIQUIDITY_METRICS = {
    "average_daily_volume",
    "average_daily_traded_value",
    "trading_frequency",
    "bid_ask_spread_when_available",
    "execution_feasibility",
}


class ValidationError(Exception):
    """Raised when the NGX configuration is invalid."""


class StrictLoader(yaml.SafeLoader):
    """YAML loader that rejects duplicate mapping keys."""


def construct_strict_mapping(
    loader: StrictLoader,
    node: yaml.MappingNode,
    deep: bool = False,
) -> dict:
    mapping = {}

    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)

        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                "unhashable YAML key",
                key_node.start_mark,
            ) from exc

        if duplicate:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"duplicate key: {key!r}",
                key_node.start_mark,
            )

        mapping[key] = loader.construct_object(
            value_node,
            deep=deep,
        )

    return mapping


StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    construct_strict_mapping,
)


def fail(message: str) -> None:
    raise ValidationError(message)


def require_mapping(value: Any, name: str) -> dict:
    if not isinstance(value, dict):
        fail(f"{name} must be a YAML mapping.")
    return value


def require_list(value: Any, name: str) -> list:
    if not isinstance(value, list):
        fail(f"{name} must be a YAML list.")
    return value


def require_string(
    data: dict,
    key: str,
    section: str,
    expected: str | None = None,
) -> str:
    value = data.get(key)

    if not isinstance(value, str) or not value.strip():
        fail(f"{section}.{key} must be a non-empty string.")

    if expected is not None and value != expected:
        fail(
            f"{section}.{key} must equal {expected!r}; "
            f"received {value!r}."
        )

    return value


def require_boolean(data: dict, key: str, section: str) -> bool:
    value = data.get(key)

    if not isinstance(value, bool):
        fail(f"{section}.{key} must be true or false.")

    return value


def require_integer(
    data: dict,
    key: str,
    section: str,
) -> int:
    value = data.get(key)

    if isinstance(value, bool) or not isinstance(value, int):
        fail(f"{section}.{key} must be an integer.")

    return value


def require_exact_keys(
    data: dict,
    expected: set[str],
    section: str,
) -> None:
    actual = set(data.keys())

    missing = expected - actual
    unknown = actual - expected

    if missing:
        fail(
            f"{section} is missing required keys: "
            f"{sorted(missing)}"
        )

    if unknown:
        fail(
            f"{section} contains unknown keys: "
            f"{sorted(unknown)}"
        )


def require_exact_string_set(
    values: list,
    expected: set[str],
    name: str,
) -> None:
    if any(not isinstance(value, str) for value in values):
        fail(f"{name} must contain strings only.")

    if len(values) != len(set(values)):
        fail(f"{name} contains duplicate values.")

    if set(values) != expected:
        fail(
            f"{name} does not match the approved values. "
            f"Expected {sorted(expected)}, "
            f"received {sorted(values)}."
        )


def validate_project(config: dict) -> None:
    section = require_mapping(config["project"], "project")

    require_exact_keys(
        section,
        {
            "name",
            "market",
            "currency",
            "mode",
            "automated_trading",
        },
        "project",
    )

    require_string(
        section,
        "name",
        "project",
        "NGX Institutional Intelligence Premium",
    )
    require_string(section, "market", "project", "NGX")
    require_string(section, "currency", "project", "NGN")
    require_string(section, "mode", "project", "signals_only")

    if require_boolean(
        section,
        "automated_trading",
        "project",
    ):
        fail("Automated trading must remain disabled.")


def validate_universe(config: dict) -> None:
    section = require_mapping(config["universe"], "universe")

    require_exact_keys(
        section,
        {
            "scope",
            "include_illiquid_stocks",
            "exclude_suspended_stocks_from_executable_signals",
        },
        "universe",
    )

    require_string(
        section,
        "scope",
        "universe",
        "all_listed_equities",
    )

    require_boolean(
        section,
        "include_illiquid_stocks",
        "universe",
    )

    require_boolean(
        section,
        "exclude_suspended_stocks_from_executable_signals",
        "universe",
    )

    if not section["include_illiquid_stocks"]:
        fail("The research universe must include illiquid stocks.")

    if not section[
        "exclude_suspended_stocks_from_executable_signals"
    ]:
        fail("Suspended stocks must be excluded from executable signals.")


def validate_holding_period(config: dict) -> tuple[int, int, int]:
    section = require_mapping(
        config["holding_period"],
        "holding_period",
    )

    require_exact_keys(
        section,
        {
            "unit",
            "default_sessions",
            "allowed_presets",
            "allow_custom",
            "minimum_sessions",
            "maximum_sessions",
            "start_counting",
            "exit_target",
            "use_official_trading_calendar",
        },
        "holding_period",
    )

    require_string(
        section,
        "unit",
        "holding_period",
        "NGX_trading_sessions",
    )

    require_string(
        section,
        "start_counting",
        "holding_period",
        "actual_entry_execution",
    )

    require_string(
        section,
        "exit_target",
        "holding_period",
        "selected_session_maturity",
    )

    minimum = require_integer(
        section,
        "minimum_sessions",
        "holding_period",
    )
    maximum = require_integer(
        section,
        "maximum_sessions",
        "holding_period",
    )
    default = require_integer(
        section,
        "default_sessions",
        "holding_period",
    )

    if not (1 <= minimum <= default <= maximum <= 60):
        fail(
            "Holding period must satisfy "
            "1 <= minimum <= default <= maximum <= 60."
        )

    presets = require_list(
        section["allowed_presets"],
        "holding_period.allowed_presets",
    )

    if not presets:
        fail("At least one holding-period preset is required.")

    if any(
        isinstance(value, bool) or not isinstance(value, int)
        for value in presets
    ):
        fail("Holding-period presets must contain integers only.")

    if len(presets) != len(set(presets)):
        fail("Holding-period presets must not contain duplicates.")

    if any(value < minimum or value > maximum for value in presets):
        fail("A holding-period preset is outside the permitted range.")

    if default not in presets:
        fail("The default holding period must be an approved preset.")

    if presets != sorted(presets):
        fail("Holding-period presets must be in ascending order.")

    if not require_boolean(
        section,
        "allow_custom",
        "holding_period",
    ):
        fail("Custom holding periods must be enabled.")

    if not require_boolean(
        section,
        "use_official_trading_calendar",
        "holding_period",
    ):
        fail("The official NGX trading calendar must be enabled.")

    return minimum, maximum, default


def validate_categories(config: dict) -> None:
    categories = require_list(
        config["categories"],
        "categories",
    )

    ids = []

    for index, item in enumerate(categories):
        item = require_mapping(
            item,
            f"categories[{index}]",
        )

        if "id" not in item:
            fail(f"categories[{index}] is missing its id.")

        category_id = item["id"]

        if not isinstance(category_id, str):
            fail(f"categories[{index}].id must be a string.")

        ids.append(category_id)

        require_string(item, "name", f"categories[{index}]")
        require_string(item, "description", f"categories[{index}]")

        if category_id == "high_risk":
            require_exact_keys(
                item,
                {
                    "id",
                    "name",
                    "description",
                    "warning_required",
                    "separate_risk_label",
                    "included_in_general_ranking",
                    "guaranteed_return",
                },
                "categories.high_risk",
            )

            if not require_boolean(
                item,
                "warning_required",
                "categories.high_risk",
            ):
                fail("High-risk warning must be mandatory.")

            if not require_boolean(
                item,
                "separate_risk_label",
                "categories.high_risk",
            ):
                fail("High-risk stocks need a separate risk label.")

            if not require_boolean(
                item,
                "included_in_general_ranking",
                "categories.high_risk",
            ):
                fail("High-risk stocks must remain in the general ranking.")

            if require_boolean(
                item,
                "guaranteed_return",
                "categories.high_risk",
            ):
                fail("Guaranteed returns must never be claimed.")

        else:
            require_exact_keys(
                item,
                {"id", "name", "description"},
                f"categories[{index}]",
            )

    if len(ids) != len(set(ids)):
        fail("Duplicate category IDs detected.")

    if set(ids) != EXPECTED_CATEGORIES:
        fail("The five approved NGX categories are not correctly configured.")


def validate_liquidity(config: dict) -> None:
    section = require_mapping(config["liquidity"], "liquidity")

    require_exact_keys(
        section,
        {
            "classification",
            "classification_method",
            "metrics",
            "thresholds",
            "low_liquidity_warning",
            "reject_unexecutable_signals",
        },
        "liquidity",
    )

    classification = require_list(
        section["classification"],
        "liquidity.classification",
    )

    require_exact_string_set(
        classification,
        EXPECTED_LIQUIDITY,
        "liquidity.classification",
    )

    require_string(
        section,
        "classification_method",
        "liquidity",
        "relative_market_metrics",
    )

    metrics = require_list(
        section["metrics"],
        "liquidity.metrics",
    )

    require_exact_string_set(
        metrics,
        EXPECTED_LIQUIDITY_METRICS,
        "liquidity.metrics",
    )

    require_string(
        section,
        "thresholds",
        "liquidity",
        "require_historical_calibration",
    )

    if not require_boolean(
        section,
        "low_liquidity_warning",
        "liquidity",
    ):
        fail("Low-liquidity warnings must be enabled.")

    if not require_boolean(
        section,
        "reject_unexecutable_signals",
        "liquidity",
    ):
        fail("Unexecutable signals must be rejected.")


def validate_sorting(config: dict) -> None:
    columns = require_list(
        config["sorting_columns"],
        "sorting_columns",
    )

    require_exact_string_set(
        columns,
        EXPECTED_COLUMNS,
        "sorting_columns",
    )


def validate_ranking(config: dict) -> None:
    section = require_mapping(config["ranking"], "ranking")

    require_exact_keys(
        section,
        {
            "primary_metric",
            "secondary_metrics",
            "maximum_results",
            "allow_fewer_than_maximum",
            "no_qualifying_signal",
        },
        "ranking",
    )

    require_string(
        section,
        "primary_metric",
        "ranking",
        "estimated_net_return_after_costs",
    )

    secondary = require_list(
        section["secondary_metrics"],
        "ranking.secondary_metrics",
    )

    require_exact_string_set(
        secondary,
        {
            "probability_of_positive_return",
            "execution_feasibility",
            "downside_risk",
        },
        "ranking.secondary_metrics",
    )

    if require_integer(
        section,
        "maximum_results",
        "ranking",
    ) != 10:
        fail("Maximum ranking results must equal 10.")

    if not require_boolean(
        section,
        "allow_fewer_than_maximum",
        "ranking",
    ):
        fail("The system must be allowed to return fewer than 10 signals.")

    require_string(
        section,
        "no_qualifying_signal",
        "ranking",
        "NO QUALIFYING OPPORTUNITY",
    )


def validate_prediction(config: dict) -> None:
    section = require_mapping(config["prediction"], "prediction")

    expected = {
        "forecast_entry_price",
        "forecast_exit_price",
        "forecast_net_return",
        "forecast_probability",
        "forecast_downside_risk",
        "include_fees_and_slippage",
        "calibrate_probability_on_historical_results",
    }

    require_exact_keys(section, expected, "prediction")

    for key in expected:
        if not require_boolean(section, key, "prediction"):
            fail(f"prediction.{key} must be enabled.")


def validate_risk(config: dict) -> None:
    section = require_mapping(config["risk"], "risk")

    expected = {
        "capital_preservation_priority",
        "high_risk_category_warning",
        "no_automatic_orders",
        "no_guaranteed_profit_claims",
        "reject_incomplete_data",
        "reject_unexecutable_signals",
        "require_out_of_sample_validation",
    }

    require_exact_keys(section, expected, "risk")

    for key in expected:
        if not require_boolean(section, key, "risk"):
            fail(f"risk.{key} must be enabled.")

    if not section["no_automatic_orders"]:
        fail("Automatic order execution is strictly prohibited.")


def validate_engines(config: dict) -> int:
    section = require_mapping(config["engines"], "engines")

    require_exact_keys(
        section,
        {
            "selected",
            "require_operational_verification",
            "never_claim_uninstalled_engine_is_running",
        },
        "engines",
    )

    selected = require_list(
        section["selected"],
        "engines.selected",
    )

    require_exact_string_set(
        selected,
        EXPECTED_ENGINES,
        "engines.selected",
    )

    if not require_boolean(
        section,
        "require_operational_verification",
        "engines",
    ):
        fail("Operational verification of engines must be required.")

    if not require_boolean(
        section,
        "never_claim_uninstalled_engine_is_running",
        "engines",
    ):
        fail("Uninstalled engines must never be reported as operational.")

    return len(selected)


def validate_data(config: dict) -> None:
    section = require_mapping(config["data"], "data")

    require_exact_keys(
        section,
        {
            "source_policy",
            "currency",
            "never_invent_missing_prices",
            "record_source_and_timestamp",
            "document_data_gaps",
        },
        "data",
    )

    require_string(
        section,
        "source_policy",
        "data",
        "public_free_verifiable",
    )

    require_string(
        section,
        "currency",
        "data",
        "NGN",
    )

    for key in [
        "never_invent_missing_prices",
        "record_source_and_timestamp",
        "document_data_gaps",
    ]:
        if not require_boolean(section, key, "data"):
            fail(f"data.{key} must be enabled.")


def validate_interface(config: dict) -> None:
    section = require_mapping(config["interface"], "interface")

    expected = {
        "show_eight_sorting_columns",
        "show_seven_company_details",
        "customizable_holding_period",
        "show_liquidity_classification",
        "show_high_risk_warning",
    }

    require_exact_keys(section, expected, "interface")

    for key in expected:
        if not require_boolean(section, key, "interface"):
            fail(f"interface.{key} must be enabled.")


def load_config() -> dict:
    if not CONFIG_FILE.is_file():
        fail(f"Configuration file not found: {CONFIG_FILE}")

    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as file:
            config = yaml.load(file, Loader=StrictLoader)

    except yaml.YAMLError as error:
        fail(f"Invalid YAML configuration: {error}")

    except (OSError, UnicodeError) as error:
        fail(f"Cannot read configuration file: {error}")

    return require_mapping(config, "root")


def validate_config() -> None:
    config = load_config()

    require_exact_keys(
        config,
        EXPECTED_ROOT_KEYS,
        "root",
    )

    validate_project(config)
    validate_universe(config)

    minimum, maximum, default = validate_holding_period(config)

    validate_categories(config)
    validate_liquidity(config)
    validate_sorting(config)
    validate_ranking(config)
    validate_prediction(config)
    validate_risk(config)

    engine_count = validate_engines(config)

    validate_data(config)
    validate_interface(config)

    print()
    print("=" * 48)
    print("NGX INSTITUTIONAL INTELLIGENCE")
    print("CONFIGURATION VALIDATION: PASSED")
    print("=" * 48)
    print("Market: NGX")
    print("Currency: NGN")
    print("Mode: SIGNALS ONLY")
    print(f"Holding period: {minimum} to {maximum} sessions")
    print(f"Default horizon: {default} sessions")
    print(f"Categories validated: {len(EXPECTED_CATEGORIES)}")
    print(f"Liquidity levels: {len(EXPECTED_LIQUIDITY)}")
    print(f"Sorting columns: {len(EXPECTED_COLUMNS)}")
    print(f"Selected engines: {engine_count}")
    print("Data policy: PUBLIC / FREE / VERIFIABLE")
    print("Automatic trading: DISABLED")
    print("Missing prices fabrication: PROHIBITED")
    print("High-risk warning: REQUIRED")
    print("=" * 48)
    print("All configuration checks passed.")
    print()


def main() -> int:
    try:
        validate_config()
        return 0

    except ValidationError as error:
        print()
        print("=" * 48)
        print("NGX CONFIGURATION VALIDATION: FAILED")
        print("=" * 48)
        print(f"ERROR: {error}")
        print()
        return 1

    except Exception as error:
        print()
        print("UNEXPECTED VALIDATION ERROR")
        print(f"{type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())

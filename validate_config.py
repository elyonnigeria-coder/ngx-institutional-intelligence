
from pathlib import Path
import sys
import yaml
from yaml.constructor import ConstructorError

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config" / "strategy.yaml"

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


class StrictLoader(yaml.SafeLoader):
    """Reject duplicate YAML mapping keys."""


def construct_mapping(loader, node, deep=False):
    mapping = {}

    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)

        try:
            duplicate = key in mapping
        except TypeError:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                "unhashable YAML key",
                key_node.start_mark,
            )

        if duplicate:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"duplicate key: {key!r}",
                key_node.start_mark,
            )

        mapping[key] = loader.construct_object(
            value_node, deep=deep
        )

    return mapping


StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    construct_mapping,
)


def fail(message):
    print(f"VALIDATION FAILED: {message}")
    sys.exit(1)


def require_mapping(data, name):
    if not isinstance(data, dict):
        fail(f"Section '{name}' must be a YAML mapping.")
    return data


def require_boolean(data, key, section):
    value = data.get(key)

    if not isinstance(value, bool):
        fail(f"{section}.{key} must be true or false.")

    return value


def require_list(data, key, section):
    value = data.get(key)

    if not isinstance(value, list):
        fail(f"{section}.{key} must be a list.")

    return value


def main():
    if not CONFIG_FILE.is_file():
        fail(f"File not found: {CONFIG_FILE}")

    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as file:
            config = yaml.load(file, Loader=StrictLoader)

    except yaml.YAMLError as error:
        fail(f"Invalid YAML: {error}")

    except (OSError, UnicodeError) as error:
        fail(f"Cannot read configuration: {error}")

    require_mapping(config, "root")

    required_sections = [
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
    ]

    for section in required_sections:
        if section not in config:
            fail(f"Missing required section: {section}")

    project = require_mapping(config["project"], "project")

    if project.get("market") != "NGX":
        fail("Only the NGX market is supported.")

    if project.get("mode") != "signals_only":
        fail("Trading mode must be signals_only.")

    if require_boolean(project, "automated_trading", "project"):
        fail("Automated trading must remain disabled.")

    universe = require_mapping(config["universe"], "universe")

    if universe.get("scope") != "all_listed_equities":
        fail("Universe scope must be all_listed_equities.")

    require_boolean(
        universe, "include_illiquid_stocks", "universe"
    )

    require_boolean(
        universe,
        "exclude_suspended_stocks_from_executable_signals",
        "universe",
    )

    holding = require_mapping(
        config["holding_period"], "holding_period"
    )

    if holding.get("unit") != "NGX_trading_sessions":
        fail("Holding period unit must be NGX trading sessions.")

    minimum = holding.get("minimum_sessions")
    maximum = holding.get("maximum_sessions")
    default = holding.get("default_sessions")

    for name, value in [
        ("minimum_sessions", minimum),
        ("maximum_sessions", maximum),
        ("default_sessions", default),
    ]:
        if isinstance(value, bool) or not isinstance(value, int):
            fail(f"holding_period.{name} must be an integer.")

    if not (1 <= minimum <= default <= maximum <= 60):
        fail("Holding period must satisfy 1 <= minimum <= default <= maximum <= 60.")

    presets = require_list(
        holding, "allowed_presets", "holding_period"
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

    require_boolean(holding, "allow_custom", "holding_period")
    require_boolean(
        holding, "use_official_trading_calendar", "holding_period"
    )

    categories = require_list(
        config, "categories", "root"
    )

    category_ids = []

    for index, category in enumerate(categories):
        category = require_mapping(
            category, f"categories[{index}]"
        )

        category_id = category.get("id")

        if not isinstance(category_id, str):
            fail(f"categories[{index}].id must be a string.")

        category_ids.append(category_id)

    if len(category_ids) != len(set(category_ids)):
        fail("Duplicate category IDs detected.")

    if set(category_ids) != EXPECTED_CATEGORIES:
        fail("The five approved NGX categories are not correctly configured.")

    liquidity = require_mapping(
        config["liquidity"], "liquidity"
    )

    classification = require_list(
        liquidity, "classification", "liquidity"
    )

    if set(classification) != {"high", "intermediate", "low"}:
        fail("Liquidity must define high, intermediate and low.")

    sorting_columns = require_list(
        config, "sorting_columns", "root"
    )

    if set(sorting_columns) != EXPECTED_COLUMNS:
        fail("The eight required sorting columns are incomplete or incorrect.")

    ranking = require_mapping(config["ranking"], "ranking")

    if ranking.get("primary_metric") != "estimated_net_return_after_costs":
        fail("Ranking must prioritize estimated net return after costs.")

    if ranking.get("maximum_results") != 10:
        fail("Maximum ranking results must equal 10.")

    prediction = require_mapping(
        config["prediction"], "prediction"
    )

    for key in [
        "forecast_entry_price",
        "forecast_exit_price",
        "forecast_net_return",
        "forecast_probability",
        "forecast_downside_risk",
        "include_fees_and_slippage",
        "calibrate_probability_on_historical_results",
    ]:
        require_boolean(prediction, key, "prediction")

    risk = require_mapping(config["risk"], "risk")

    for key in [
        "capital_preservation_priority",
        "high_risk_category_warning",
        "no_automatic_orders",
        "no_guaranteed_profit_claims",
        "reject_incomplete_data",
        "reject_unexecutable_signals",
        "require_out_of_sample_validation",
    ]:
        require_boolean(risk, key, "risk")

    if not risk["no_automatic_orders"]:
        fail("Automatic order execution must remain disabled.")

    engines = require_mapping(config["engines"], "engines")

    selected = require_list(
        engines, "selected", "engines"
    )

    if any(not isinstance(engine, str) for engine in selected):
        fail("Engine names must be strings.")

    if len(selected) != len(set(selected)):
        fail("Duplicate engines detected.")

    if set(selected) != EXPECTED_ENGINES:
        fail("The five approved engines are not correctly configured.")

    data = require_mapping(config["data"], "data")

    if data.get("source_policy") != "public_free_verifiable":
        fail("Only public, free and verifiable data are permitted.")

    if data.get("currency") != "NGN":
        fail("Currency must be NGN.")

    require_boolean(data, "never_invent_missing_prices", "data")
    require_boolean(data, "record_source_and_timestamp", "data")
    require_boolean(data, "document_data_gaps", "data")

    interface = require_mapping(
        config["interface"], "interface"
    )

    for key in [
        "show_eight_sorting_columns",
        "show_seven_company_details",
        "customizable_holding_period",
        "show_liquidity_classification",
        "show_high_risk_warning",
    ]:
        require_boolean(interface, key, "interface")

    print("------------------------------------")
    print("NGX CONFIGURATION VALIDATION PASSED")
    print("------------------------------------")
    print("Market: NGX")
    print("Trading mode: Signals only")
    print(f"Holding period: {minimum} to {maximum} sessions")
    print(f"Default horizon: {default} sessions")
    print(f"Categories: {len(category_ids)}")
    print(f"Sorting columns: {len(sorting_columns)}")
    print(f"Selected engines: {len(selected)}")
    print("Automatic trading: DISABLED")
    print("------------------------------------")


if __name__ == "__main__":
    main()

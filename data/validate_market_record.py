
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import yaml
from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = ROOT / "data" / "sources.yaml"
DEFAULT_SCHEMA = ROOT / "data" / "schemas" / "market_record.schema.json"

MAX_INPUT_BYTES = 10 * 1024 * 1024
VALIDATOR_VERSION = "1.2.0"
FUTURE_TIMESTAMP_TOLERANCE = timedelta(minutes=5)

ALLOWED_COLLECTION_METHODS = {
    "manual",
    "authorized_download",
    "authorized_api",
    "approved_import",
}


class ValidationFailure(Exception):
    """Expected validation failure."""


class StrictYamlLoader(yaml.SafeLoader):
    """YAML loader rejecting duplicate mapping keys."""


def construct_strict_mapping(loader, node, deep=False):
    mapping = {}

    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)

        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise ValidationFailure(
                "YAML mapping contains a non-hashable key"
            ) from exc

        if duplicate:
            raise ValidationFailure(f"Duplicate YAML key: {key!r}")

        mapping[key] = loader.construct_object(value_node, deep=deep)

    return mapping


StrictYamlLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    construct_strict_mapping,
)


def reject_duplicate_json_keys(pairs):
    result = {}

    for key, value in pairs:
        if key in result:
            raise ValidationFailure(f"Duplicate JSON key: {key!r}")
        result[key] = value

    return result


def reject_json_constant(value):
    raise ValidationFailure(f"Invalid JSON numeric constant: {value}")


def read_limited(path: Path) -> bytes:
    try:
        if not path.is_file():
            raise ValidationFailure(f"File does not exist: {path}")

        if path.stat().st_size > MAX_INPUT_BYTES:
            raise ValidationFailure(
                f"File exceeds the {MAX_INPUT_BYTES}-byte limit: {path}"
            )

        return path.read_bytes()

    except OSError as exc:
        raise ValidationFailure(f"Cannot read {path}: {exc}") from exc


def load_yaml(path: Path) -> dict:
    raw = read_limited(path)

    try:
        value = yaml.load(
            raw.decode("utf-8"),
            Loader=StrictYamlLoader,
        )
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValidationFailure(f"Invalid YAML in {path}: {exc}") from exc

    if not isinstance(value, dict):
        raise ValidationFailure("YAML root must be a mapping")

    return value


def load_json(path: Path) -> dict:
    raw = read_limited(path)

    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=reject_duplicate_json_keys,
            parse_constant=reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationFailure(f"Invalid JSON in {path}: {exc}") from exc

    if not isinstance(value, dict):
        raise ValidationFailure("JSON root must be an object")

    return value


def require_mapping(value, label):
    if not isinstance(value, dict):
        raise ValidationFailure(f"{label} must be a mapping")
    return value


def nonempty_string(value):
    return isinstance(value, str) and bool(value.strip())


def parse_date(value):
    if not isinstance(value, str):
        return None

    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None

    # Require canonical ISO date representation.
    if parsed.isoformat() != value:
        return None

    return parsed


def parse_datetime(value):
    if not isinstance(value, str):
        return None

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None

    if parsed.tzinfo is None:
        return None

    return parsed.astimezone(timezone.utc)


def validate_registry(registry: dict):
    if registry.get("schema_version") != "4.0.0":
        raise ValidationFailure("Unsupported registry schema_version")

    if registry.get("registry_id") != "ngx_market_data_sources":
        raise ValidationFailure("Unexpected registry_id")

    policy = require_mapping(
        registry.get("registry_policy"),
        "registry_policy",
    )

    if policy.get("unknown_source_behavior") != "reject":
        raise ValidationFailure("Unknown source behavior must be reject")

    if policy.get("default_production_approval") is not False:
        raise ValidationFailure(
            "Production approval must default to false"
        )

    verification_policy = require_mapping(
        registry.get("source_verification_policy"),
        "source_verification_policy",
    )

    revalidation_days = verification_policy.get(
        "revalidation_required_after_days"
    )

    if (
        isinstance(revalidation_days, bool)
        or not isinstance(revalidation_days, int)
        or revalidation_days < 1
    ):
        raise ValidationFailure(
            "Invalid source verification revalidation period"
        )

    sources = registry.get("sources")

    if not isinstance(sources, list) or not sources:
        raise ValidationFailure("Registry sources must be a non-empty list")

    indexed = {}

    for index, source in enumerate(sources):
        label = f"sources[{index}]"
        require_mapping(source, label)

        source_id = source.get("id")

        if not nonempty_string(source_id):
            raise ValidationFailure(
                f"{label}.id must be a non-empty string"
            )

        if source_id in indexed:
            raise ValidationFailure(f"Duplicate source id: {source_id}")

        if not nonempty_string(source.get("name")):
            raise ValidationFailure(f"{source_id}: missing source name")

        source_url = source.get("url")

        if not nonempty_string(source_url):
            raise ValidationFailure(f"{source_id}: missing source URL")

        parsed = urlparse(source_url)

        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValidationFailure(
                f"{source_id}: source URL must be HTTPS without credentials"
            )

        allowed_hosts = source.get("allowed_url_hosts")

        if (
            not isinstance(allowed_hosts, list)
            or not allowed_hosts
            or not all(nonempty_string(host) for host in allowed_hosts)
        ):
            raise ValidationFailure(
                f"{source_id}: invalid allowed_url_hosts"
            )

        normalized_hosts = {
            host.lower().rstrip(".")
            for host in allowed_hosts
        }

        if parsed.hostname.lower().rstrip(".") not in normalized_hosts:
            raise ValidationFailure(
                f"{source_id}: canonical URL host is not allowlisted"
            )

        # Check structural integrity of sections used by eligibility rules.
        for section in (
            "access",
            "collection",
            "permissions",
            "verification",
        ):
            require_mapping(
                source.get(section),
                f"{source_id}.{section}",
            )

        indexed[source_id] = source

    return indexed, revalidation_days


def validate_source_url(record_url, source):
    if not nonempty_string(record_url):
        return False

    try:
        parsed = urlparse(record_url)
        hostname = parsed.hostname
    except ValueError:
        return False

    if (
        parsed.scheme != "https"
        or not hostname
        or parsed.username
        or parsed.password
    ):
        return False

    allowed_hosts = {
        host.lower().rstrip(".")
        for host in source.get("allowed_url_hosts", [])
        if isinstance(host, str)
    }

    return hostname.lower().rstrip(".") in allowed_hosts


def source_production_eligibility(
    source: dict,
    collection_method: str,
    today: date,
    revalidation_days: int,
):
    reasons = []

    verification = source["verification"]
    collection = source["collection"]
    permissions = source["permissions"]

    if verification.get("status") != "verified":
        reasons.append("source_verification_not_verified")

    if not nonempty_string(verification.get("verified_by")):
        reasons.append("verification_identity_missing")

    verified_on = parse_date(verification.get("verification_date"))

    if verified_on is None:
        reasons.append("verification_date_missing_or_invalid")
    else:
        age = (today - verified_on).days

        if age < 0:
            reasons.append("verification_date_in_future")
        elif age > revalidation_days:
            reasons.append("source_verification_expired")

    if not nonempty_string(verification.get("verification_method")):
        reasons.append("verification_method_missing")

    if not nonempty_string(verification.get("verification_result")):
        reasons.append("verification_result_missing")

    evidence = verification.get("evidence_references")

    if (
        not isinstance(evidence, list)
        or not evidence
        or not all(nonempty_string(item) for item in evidence)
    ):
        reasons.append("verification_evidence_missing")

    # access.status is an access classification/status field, not a legal
    # permission grant. Legal permission is checked below.
    if permissions.get("access") != "approved":
        reasons.append("access_permission_not_approved")

    if permissions.get("redistribution") != "approved":
        reasons.append("redistribution_permission_not_approved")

    if collection.get("authorization_status") != "approved":
        reasons.append("collection_authorization_not_approved")

    approved_method = collection.get("approved_method")

    if not nonempty_string(approved_method):
        reasons.append("approved_collection_method_missing")
    elif approved_method != collection_method:
        reasons.append("collection_method_not_approved_for_source")

    if collection_method != "manual":
        if permissions.get("automated_collection") != "approved":
            reasons.append("automated_collection_permission_not_approved")

    if source.get("production_approved") is not True:
        reasons.append("source_not_approved_for_production")

    return not reasons, reasons


def validate_business_rules(record, sources):
    errors = []

    security = record["security"]
    session = record["trading_session"]
    prices = record["raw_prices"]
    volume = record["volume"]
    provenance = record["provenance"]

    source_id = provenance.get("source_id")

    if not isinstance(source_id, str) or source_id not in sources:
        return ["unknown_source"]

    source = sources[source_id]

    if not validate_source_url(provenance.get("source_url"), source):
        errors.append("source_url_not_allowlisted")

    if provenance.get("schema_version") != record.get("schema_version"):
        errors.append("provenance_schema_version_mismatch")

    # The registry declares published_at as required metadata.
    # The schema permits null, so the key must exist but may be null.
    if "published_at" not in provenance:
        errors.append("published_at_metadata_missing")

    trade_date = parse_date(session.get("trade_date"))
    provenance_date = parse_date(provenance.get("trade_date"))

    if trade_date is None or provenance_date is None:
        errors.append("invalid_trade_date")
    elif trade_date != provenance_date:
        errors.append("trade_date_mismatch")

    today = datetime.now(timezone.utc).date()

    if trade_date is not None and trade_date > today:
        errors.append("trade_date_in_future")

    retrieved_at = parse_datetime(provenance.get("retrieved_at"))

    if retrieved_at is None:
        errors.append("retrieved_at_missing_timezone_or_invalid")
    else:
        now = datetime.now(timezone.utc)

        if retrieved_at > now + FUTURE_TIMESTAMP_TOLERANCE:
            errors.append("retrieval_timestamp_in_future")

        published_value = provenance.get("published_at")

        if published_value is not None:
            published_at = parse_datetime(published_value)

            if published_at is None:
                errors.append("published_at_invalid_or_timezone_missing")
            elif published_at > retrieved_at:
                errors.append("publication_after_retrieval")

    collection_method = provenance.get("collection_method")

    if collection_method not in ALLOWED_COLLECTION_METHODS:
        errors.append("invalid_collection_method")

    if security.get("exchange") != "NGX":
        errors.append("wrong_exchange")

    market = record["market"]

    if market.get("currency") != "NGN":
        errors.append("wrong_market_currency")

    if market.get("timezone") != "Africa/Lagos":
        errors.append("wrong_market_timezone")

    status = session.get("session_status")
    listing_status = security.get("listing_status")

    values = {}

    for name in ("open", "high", "low", "close", "previous_close"):
        value = prices.get(name)

        if value is None:
            continue

        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            errors.append(f"invalid_{name}_price")
        else:
            values[name] = float(value)

    if status == "traded":
        for name in ("open", "high", "low", "close"):
            if prices.get(name) is None:
                errors.append(f"missing_{name}_for_traded_session")

        if all(name in values for name in ("open", "high", "low", "close")):
            if values["high"] < max(
                values["open"],
                values["low"],
                values["close"],
            ):
                errors.append("ohlc_high_inconsistency")

            if values["low"] > min(
                values["open"],
                values["high"],
                values["close"],
            ):
                errors.append("ohlc_low_inconsistency")

    if status in ("no_trade", "suspended"):
        for name in ("open", "high", "low", "close"):
            if prices.get(name) is not None:
                errors.append(f"{name}_present_for_non_trading_session")

    if status == "suspended" and listing_status != "suspended":
        errors.append("suspension_status_mismatch")

    if listing_status == "suspended" and status != "suspended":
        errors.append("suspended_security_session_mismatch")

    if listing_status in ("suspended", "delisted", "unknown"):
        errors.append("security_not_signal_eligible")

    shares = volume.get("shares_traded")
    trades = volume.get("trades_count")
    traded_value = volume.get("traded_value")

    for name, value in (
        ("shares_traded", shares),
        ("trades_count", trades),
        ("traded_value", traded_value),
    ):
        if value is None:
            continue

        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            errors.append(f"invalid_{name}")

    if status == "no_trade":
        if shares not in (None, 0):
            errors.append("volume_present_for_no_trade_session")

        if trades not in (None, 0):
            errors.append("trades_present_for_no_trade_session")

        if traded_value not in (None, 0):
            errors.append("traded_value_present_for_no_trade_session")

    if shares == 0 and trades not in (None, 0):
        errors.append("trades_conflict_with_zero_volume")

    if trades == 0 and shares not in (None, 0):
        errors.append("volume_conflicts_with_zero_trades")

    return errors


def validate_record(record, schema, sources, revalidation_days):
    Draft202012Validator.check_schema(schema)

    validator = Draft202012Validator(
        schema,
        format_checker=FormatChecker(),
    )

    schema_errors = sorted(
        validator.iter_errors(record),
        key=lambda error: (
            list(map(str, error.absolute_path)),
            error.message,
        ),
    )

    errors = [
        "schema:"
        + "/".join(map(str, error.absolute_path))
        + ": "
        + error.message
        for error in schema_errors
    ]

    if errors:
        return {
            "valid": False,
            "production_eligible": False,
            "errors": errors,
            "eligibility_reasons": ["schema_validation_failed"],
            "validator_version": VALIDATOR_VERSION,
        }

    provenance = record["provenance"]
    source_id = provenance.get("source_id")

    # Unknown source must produce a controlled failure, never a KeyError.
    if not isinstance(source_id, str) or source_id not in sources:
        return {
            "valid": False,
            "production_eligible": False,
            "errors": ["unknown_source"],
            "eligibility_reasons": ["unknown_source"],
            "validator_version": VALIDATOR_VERSION,
        }

    errors.extend(validate_business_rules(record, sources))

    source = sources[source_id]
    collection_method = provenance.get("collection_method")

    # Research validity and production authorization are separate:
    # an unapproved method does not erase an otherwise valid observation.
    eligible, reasons = source_production_eligibility(
        source=source,
        collection_method=collection_method,
        today=datetime.now(timezone.utc).date(),
        revalidation_days=revalidation_days,
    )

    session = record["trading_session"]
    security = record["security"]
    quality = record["quality"]

    if session["session_status"] != "traded":
        reasons.append("session_not_traded")

    if security["listing_status"] != "listed":
        reasons.append("security_not_listed")

    if provenance["verification_status"] != "verified":
        reasons.append("record_provenance_not_verified")

    if quality["status"] != "verified":
        reasons.append("record_quality_not_verified")

    if quality.get("validation_flags"):
        reasons.append("quality_validation_flags_present")

    if quality.get("missing_fields"):
        reasons.append("quality_missing_fields_present")

    adjusted = record.get("adjusted_prices")

    if adjusted is not None:
        if adjusted["adjustment_status"] != "verified":
            reasons.append("adjusted_prices_not_verified")

        if any(
            adjusted.get(field) is None
            for field in ("open", "high", "low", "close")
        ):
            reasons.append("adjusted_prices_incomplete")

    liquidity = record.get("liquidity")

    if liquidity is None:
        reasons.append("liquidity_data_missing")
    else:
        if liquidity["classification_status"] != "calibrated":
            reasons.append("liquidity_not_calibrated")

        if liquidity["classification"] == "unknown":
            reasons.append("liquidity_classification_unknown")

        for field in (
            "average_daily_volume",
            "average_daily_traded_value",
            "measurement_window_sessions",
            "calculation_reference",
        ):
            if liquidity.get(field) is None:
                reasons.append(f"liquidity_{field}_missing")

    corporate_actions = record.get("corporate_actions", [])

    if any(
        action["verification_status"] != "verified"
        for action in corporate_actions
    ):
        reasons.append("corporate_action_not_verified")

    if errors:
        eligible = False

    if reasons:
        eligible = False

    return {
        "valid": not errors,
        "production_eligible": eligible,
        "errors": sorted(set(errors)),
        "eligibility_reasons": sorted(set(reasons)),
        "validator_version": VALIDATOR_VERSION,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Validate a canonical NGX market record."
    )

    parser.add_argument(
        "--record",
        required=True,
        help="Path to the market record JSON file.",
    )

    parser.add_argument(
        "--registry",
        default=str(DEFAULT_REGISTRY),
        help="Path to data/sources.yaml.",
    )

    parser.add_argument(
        "--schema",
        default=str(DEFAULT_SCHEMA),
        help="Path to market_record.schema.json.",
    )

    args = parser.parse_args()

    try:
        registry = load_yaml(Path(args.registry))
        schema = load_json(Path(args.schema))
        record = load_json(Path(args.record))

        sources, revalidation_days = validate_registry(registry)

        result = validate_record(
            record=record,
            schema=schema,
            sources=sources,
            revalidation_days=revalidation_days,
        )

        print(json.dumps(result, indent=2, sort_keys=True))

        if not result["valid"]:
            print("MARKET RECORD VALIDATION FAILED.", file=sys.stderr)
            return 1

        if not result["production_eligible"]:
            print(
                "VALID RECORD — BLOCKED FROM PRODUCTION SIGNALS.",
                file=sys.stderr,
            )
            return 2

        print("VALID RECORD — PRODUCTION ELIGIBILITY PASSED.")
        return 0

    except ValidationFailure as exc:
        print(f"VALIDATION ERROR: {exc}", file=sys.stderr)
        return 1

    except (OSError, TypeError, ValueError, KeyError) as exc:
        print(
            f"VALIDATION ERROR: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1

    except Exception as exc:
        print(
            f"UNEXPECTED VALIDATOR ERROR: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

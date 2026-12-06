
from __future__ import annotations

import argparse
import json
import math
import os
import stat
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import yaml
from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = ROOT / "data" / "sources.yaml"
DEFAULT_SCHEMA = ROOT / "data" / "schemas" / "market_record.schema.json"

MAX_INPUT_BYTES = 10 * 1024 * 1024
READ_CHUNK_SIZE = 64 * 1024
VALIDATOR_VERSION = "1.3.0"
FUTURE_TIMESTAMP_TOLERANCE = timedelta(minutes=5)
MARKET_TIMEZONE = ZoneInfo("Africa/Lagos")

ALLOWED_COLLECTION_METHODS = {
    "manual",
    "authorized_download",
    "authorized_api",
    "approved_import",
}

ALLOWED_VERIFICATION_STATUSES = {
    "pending",
    "verified",
    "partially_verified",
    "rejected",
    "expired",
}

ALLOWED_PERMISSION_STATUSES = {
    "pending_verification",
    "approved",
    "prohibited",
    "unknown",
}

ALLOWED_AUTHORIZATION_STATUSES = {
    "pending_verification",
    "approved",
    "prohibited",
    "unknown",
}

ALLOWED_ACCESS_STATUSES = {
    "available",
    "available_on_request",
    "pending_verification",
    "unavailable",
    "unknown",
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


def market_now() -> datetime:
    return datetime.now(MARKET_TIMEZONE)


def market_today() -> date:
    return market_now().date()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def read_limited(path: Path) -> bytes:
    """
    Read a regular file through one opened descriptor.

    The size limit is enforced against the opened file and while reading,
    avoiding a separate stat-then-read path race.
    """
    flags = os.O_RDONLY

    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY

    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW

    descriptor = None

    try:
        descriptor = os.open(path, flags)
        metadata = os.fstat(descriptor)

        if not stat.S_ISREG(metadata.st_mode):
            raise ValidationFailure(
                f"Input is not a regular file: {path}"
            )

        if metadata.st_size > MAX_INPUT_BYTES:
            raise ValidationFailure(
                f"File exceeds the {MAX_INPUT_BYTES}-byte limit: {path}"
            )

        chunks = []
        total = 0

        while True:
            chunk = os.read(descriptor, READ_CHUNK_SIZE)

            if not chunk:
                break

            total += len(chunk)

            if total > MAX_INPUT_BYTES:
                raise ValidationFailure(
                    f"File exceeds the {MAX_INPUT_BYTES}-byte limit: {path}"
                )

            chunks.append(chunk)

        return b"".join(chunks)

    except ValidationFailure:
        raise
    except OSError as exc:
        raise ValidationFailure(
            f"Cannot safely read {path}: {exc}"
        ) from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)


def load_yaml(path: Path) -> dict:
    raw = read_limited(path)

    try:
        value = yaml.load(
            raw.decode("utf-8"),
            Loader=StrictYamlLoader,
        )
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValidationFailure(
            f"Invalid YAML in {path}: {exc}"
        ) from exc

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
        raise ValidationFailure(
            f"Invalid JSON in {path}: {exc}"
        ) from exc

    if not isinstance(value, dict):
        raise ValidationFailure("JSON root must be an object")

    return value


def require_mapping(value, label):
    if not isinstance(value, dict):
        raise ValidationFailure(f"{label} must be a mapping")
    return value


def nonempty_string(value):
    return isinstance(value, str) and bool(value.strip())


def valid_number(value, *, strictly_positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False

    try:
        if not math.isfinite(value):
            return False
    except (OverflowError, TypeError, ValueError):
        return False

    if strictly_positive:
        return value > 0

    return value >= 0


def valid_integer(value, *, strictly_positive=False):
    if isinstance(value, bool) or not isinstance(value, int):
        return False

    if strictly_positive:
        return value > 0

    return value >= 0


def parse_date(value):
    if not isinstance(value, str):
        return None

    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None

    if parsed.isoformat() != value:
        return None

    return parsed


def parse_datetime(value):
    if not isinstance(value, str):
        return None

    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value

    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None

    return parsed.astimezone(timezone.utc)


def normalized_host(value):
    if not isinstance(value, str) or not value.strip():
        return None

    host = value.strip().lower().rstrip(".")

    if not host or "/" in host or ":" in host or "@" in host:
        return None

    return host


def parse_https_url(value):
    if not nonempty_string(value):
        return None

    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        return None

    if "\\" in value:
        return None

    try:
        parsed = urlparse(value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return None

    if parsed.scheme.lower() != "https":
        return None

    if not hostname or parsed.username is not None or parsed.password is not None:
        return None

    if port not in (None, 443):
        return None

    if parsed.fragment:
        return None

    host = normalized_host(hostname)

    if host is None:
        return None

    return parsed, host


def validate_registry(registry: dict):
    require_mapping(registry, "registry")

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

    if not valid_integer(revalidation_days, strictly_positive=True):
        raise ValidationFailure(
            "Invalid source verification revalidation period"
        )

    sources = registry.get("sources")

    if not isinstance(sources, list) or not sources:
        raise ValidationFailure(
            "Registry sources must be a non-empty list"
        )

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
            raise ValidationFailure(
                f"Duplicate source id: {source_id}"
            )

        if not nonempty_string(source.get("name")):
            raise ValidationFailure(
                f"{source_id}: missing source name"
            )

        parsed_url = parse_https_url(source.get("url"))

        if parsed_url is None:
            raise ValidationFailure(
                f"{source_id}: source URL must be HTTPS without "
                "credentials, fragments or non-standard ports"
            )

        _, canonical_host = parsed_url

        allowed_hosts = source.get("allowed_url_hosts")

        if (
            not isinstance(allowed_hosts, list)
            or not allowed_hosts
            or not all(normalized_host(host) for host in allowed_hosts)
        ):
            raise ValidationFailure(
                f"{source_id}: invalid allowed_url_hosts"
            )

        normalized_hosts = {
            normalized_host(host) for host in allowed_hosts
        }

        if canonical_host not in normalized_hosts:
            raise ValidationFailure(
                f"{source_id}: canonical URL host is not allowlisted"
            )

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

        access = source["access"]
        collection = source["collection"]
        permissions = source["permissions"]
        verification = source["verification"]

        access_status = access.get("status")
        if (
            not isinstance(access_status, str)
            or access_status not in ALLOWED_ACCESS_STATUSES
        ):
            raise ValidationFailure(
                f"{source_id}: invalid access.status"
            )

        authorization_status = collection.get("authorization_status")
        if (
            not isinstance(authorization_status, str)
            or authorization_status not in ALLOWED_AUTHORIZATION_STATUSES
        ):
            raise ValidationFailure(
                f"{source_id}: invalid collection.authorization_status"
            )

        for permission_name in (
            "access",
            "automated_collection",
            "redistribution",
        ):
            permission_status = permissions.get(permission_name)

            if (
                not isinstance(permission_status, str)
                or permission_status not in ALLOWED_PERMISSION_STATUSES
            ):
                raise ValidationFailure(
                    f"{source_id}: invalid permissions.{permission_name}"
                )

        verification_status = verification.get("status")
        if (
            not isinstance(verification_status, str)
            or verification_status not in ALLOWED_VERIFICATION_STATUSES
        ):
            raise ValidationFailure(
                f"{source_id}: invalid verification.status"
            )

        production_approved = source.get("production_approved")

        if not isinstance(production_approved, bool):
            raise ValidationFailure(
                f"{source_id}: production_approved must be boolean"
            )

        indexed[source_id] = source

    return indexed, revalidation_days


def validate_source_url(record_url, source):
    parsed_result = parse_https_url(record_url)

    if parsed_result is None:
        return False

    _, hostname = parsed_result

    allowed_hosts = source.get("allowed_url_hosts", [])

    if not isinstance(allowed_hosts, list):
        return False

    normalized_hosts = {
        normalized_host(host)
        for host in allowed_hosts
        if normalized_host(host) is not None
    }

    return hostname in normalized_hosts


def source_production_eligibility(
    source: dict,
    collection_method,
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

    # access.status is an access classification, not a legal permission.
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
            reasons.append(
                "automated_collection_permission_not_approved"
            )

    if source.get("production_approved") is not True:
        reasons.append("source_not_approved_for_production")

    return not reasons, reasons


def validate_price_group(prices, prefix, errors, *, require_positive):
    names = ("open", "high", "low", "close")
    values = {}

    for name in names:
        value = prices.get(name)

        if value is None:
            if require_positive:
                errors.append(f"missing_{prefix}{name}")
            continue

        if not valid_number(value, strictly_positive=require_positive):
            errors.append(f"invalid_{prefix}{name}")
            continue

        values[name] = float(value)

    if all(name in values for name in names):
        if values["high"] < max(
            values["open"],
            values["low"],
            values["close"],
        ):
            errors.append(f"{prefix}ohlc_high_inconsistency")

        if values["low"] > min(
            values["open"],
            values["high"],
            values["close"],
        ):
            errors.append(f"{prefix}ohlc_low_inconsistency")

    return values


def validate_adjusted_prices(adjusted, reasons):
    if adjusted.get("adjustment_status") != "verified":
        reasons.append("adjusted_prices_not_verified")
        return

    values = validate_price_group(
        adjusted,
        "adjusted_",
        reasons,
        require_positive=True,
    )

    for field in (
        "methodology_reference",
        "source_series_reference",
    ):
        if not nonempty_string(adjusted.get(field)):
            reasons.append(f"adjusted_{field}_missing")

    calculated_at = parse_datetime(adjusted.get("calculated_at"))

    if calculated_at is None:
        reasons.append("adjusted_calculated_at_invalid")

    # The schema requires all four values for verified adjusted prices.
    # This explicit check also protects callers that bypass schema validation.
    if len(values) != 4:
        reasons.append("adjusted_prices_incomplete")


def validate_business_rules(record, sources):
    errors = []

    security = record["security"]
    session = record["trading_session"]
    prices = record["raw_prices"]
    volume = record["volume"]
    provenance = record["provenance"]
    market = record["market"]

    source_id = provenance.get("source_id")

    if not isinstance(source_id, str) or source_id not in sources:
        return ["unknown_source"]

    source = sources[source_id]

    if not validate_source_url(provenance.get("source_url"), source):
        errors.append("source_url_not_allowlisted")

    if provenance.get("schema_version") != record.get("schema_version"):
        errors.append("provenance_schema_version_mismatch")

    # Registry provenance policy requires this metadata key.
    # A null value remains allowed by the canonical schema.
    if "published_at" not in provenance:
        errors.append("published_at_metadata_missing")

    trade_date = parse_date(session.get("trade_date"))
    provenance_date = parse_date(provenance.get("trade_date"))

    if trade_date is None or provenance_date is None:
        errors.append("invalid_trade_date")
    elif trade_date != provenance_date:
        errors.append("trade_date_mismatch")

    if trade_date is not None and trade_date > market_today():
        errors.append("trade_date_in_future")

    retrieved_at = parse_datetime(provenance.get("retrieved_at"))

    if retrieved_at is None:
        errors.append("retrieved_at_missing_timezone_or_invalid")
    else:
        now = utc_now()

        if retrieved_at > now + FUTURE_TIMESTAMP_TOLERANCE:
            errors.append("retrieval_timestamp_in_future")

        published_value = provenance.get("published_at")

        if published_value is not None:
            published_at = parse_datetime(published_value)

            if published_at is None:
                errors.append(
                    "published_at_invalid_or_timezone_missing"
                )
            elif published_at > retrieved_at:
                errors.append("publication_after_retrieval")

    collection_method = provenance.get("collection_method")

    if (
        not isinstance(collection_method, str)
        or collection_method not in ALLOWED_COLLECTION_METHODS
    ):
        errors.append("invalid_collection_method")

    if security.get("exchange") != "NGX":
        errors.append("wrong_exchange")

    if market.get("currency") != "NGN":
        errors.append("wrong_market_currency")

    if market.get("timezone") != "Africa/Lagos":
        errors.append("wrong_market_timezone")

    status = session.get("session_status")
    listing_status = security.get("listing_status")

    if status == "unknown":
        errors.append("unknown_trading_session_status")

    if status == "traded":
        if session.get("official_calendar_verified") is not True:
            errors.append("official_calendar_not_verified")

        if not nonempty_string(session.get("session_reference")):
            errors.append("official_session_reference_missing")

        validate_price_group(
            prices,
            "",
            errors,
            require_positive=True,
        )

    elif status in ("no_trade", "suspended"):
        for name in ("open", "high", "low", "close"):
            value = prices.get(name)

            if value is not None:
                errors.append(
                    f"{name}_present_for_non_trading_session"
                )

    # previous_close is historical context, not a current-session OHLC value.
    previous_close = prices.get("previous_close")

    if previous_close is not None and not valid_number(
        previous_close,
        strictly_positive=True,
    ):
        errors.append("invalid_previous_close_price")

    if status == "suspended" and listing_status != "suspended":
        errors.append("suspension_status_mismatch")

    if listing_status == "suspended" and status != "suspended":
        errors.append("suspended_security_session_mismatch")

    if listing_status in ("suspended", "delisted", "unknown"):
        errors.append("security_not_signal_eligible")

    shares = volume.get("shares_traded")
    trades = volume.get("trades_count")
    traded_value = volume.get("traded_value")

    if shares is not None and not valid_integer(shares):
        errors.append("invalid_shares_traded")

    if trades is not None and not valid_integer(trades):
        errors.append("invalid_trades_count")

    if traded_value is not None and not valid_number(traded_value):
        errors.append("invalid_traded_value")

    if status == "traded":
        if not valid_integer(shares, strictly_positive=True):
            errors.append("traded_session_requires_positive_volume")

        if not valid_integer(trades, strictly_positive=True):
            errors.append("traded_session_requires_positive_trade_count")

        if not valid_number(traded_value, strictly_positive=True):
            errors.append("traded_session_requires_positive_traded_value")

    if status == "no_trade":
        if shares not in (None, 0):
            errors.append("volume_present_for_no_trade_session")

        if trades not in (None, 0):
            errors.append("trades_present_for_no_trade_session")

        if traded_value not in (None, 0):
            errors.append("traded_value_present_for_no_trade_session")

    if status == "suspended":
        if shares not in (None, 0):
            errors.append("volume_present_for_suspended_session")

        if trades not in (None, 0):
            errors.append("trades_present_for_suspended_session")

        if traded_value not in (None, 0):
            errors.append("traded_value_present_for_suspended_session")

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

    _, reasons = source_production_eligibility(
        source=source,
        collection_method=collection_method,
        today=market_today(),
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
        validate_adjusted_prices(adjusted, reasons)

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

    # Any data-integrity error blocks production eligibility.
    production_eligible = not errors and not reasons

    return {
        "valid": not errors,
        "production_eligible": production_eligible,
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
            print(
                "MARKET RECORD VALIDATION FAILED.",
                file=sys.stderr,
            )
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


from __future__ import annotations

import copy
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data.validate_market_record import (
    VALIDATOR_VERSION,
    ValidationFailure,
    load_json,
    load_yaml,
    validate_record,
    validate_registry,
)

REGISTRY_PATH = ROOT / "data" / "sources.yaml"
SCHEMA_PATH = ROOT / "data" / "schemas" / "market_record.schema.json"


@pytest.fixture(scope="module")
def registry():
    return load_yaml(REGISTRY_PATH)


@pytest.fixture(scope="module")
def schema():
    return load_json(SCHEMA_PATH)


@pytest.fixture(scope="module")
def source_context(registry):
    return validate_registry(registry)


@pytest.fixture
def valid_record(registry):
    source = registry["sources"][0]
    now = datetime.now(timezone.utc)
    trade_day = date.today() - timedelta(days=2)
    trade_date = trade_day.isoformat()

    return {
        "schema_version": "4.0.0",
        "record_id": f"NGX-TEST-{trade_date}-DANGCEM",
        "security": {
            "ticker": "DANGCEM",
            "company_name": "Test Company",
            "isin": None,
            "exchange": "NGX",
            "sector": "Industrial Goods",
            "listing_status": "listed",
            "security_type": "equity",
        },
        "market": {
            "currency": "NGN",
            "timezone": "Africa/Lagos",
            "market_code": "NGX",
        },
        "trading_session": {
            "trade_date": trade_date,
            "session_status": "traded",
            "official_calendar_verified": True,
            "session_reference": "TEST-SESSION-001",
        },
        "raw_prices": {
            "open": 100.0,
            "high": 110.0,
            "low": 95.0,
            "close": 105.0,
            "previous_close": 98.0,
            "price_basis": "unadjusted",
        },
        "volume": {
            "shares_traded": 10000,
            "trades_count": 150,
            "traded_value": 1050000.0,
            "volume_unit": "shares",
            "value_currency": "NGN",
        },
        "provenance": {
            "source_id": source["id"],
            "source_url": source["url"],
            "retrieved_at": now.isoformat(),
            "published_at": None,
            "trade_date": trade_date,
            "original_record_reference": "TEST-ORIGINAL-001",
            "collection_method": "manual",
            "verification_status": "verified",
            "import_id": "TEST-IMPORT-001",
            "schema_version": "4.0.0",
            "source_schema_version": None,
            "content_hash_sha256": None,
            "source_evidence_reference": None,
        },
        "quality": {
            "status": "verified",
            "validation_flags": [],
            "missing_fields": [],
            "validated_at": now.isoformat(),
            "validator_version": VALIDATOR_VERSION,
        },
    }


def run_validation(record, schema, source_context):
    sources, revalidation_days = source_context

    return validate_record(
        record=record,
        schema=schema,
        sources=sources,
        revalidation_days=revalidation_days,
    )


# =========================================================
# VERSION AND BASELINE
# =========================================================

def test_validator_version_is_1_2_0():
    assert VALIDATOR_VERSION == "1.2.0"


def test_real_registry_passes_structural_validation(registry):
    sources, days = validate_registry(registry)

    assert isinstance(sources, dict)
    assert len(sources) >= 1
    assert days == registry[
        "source_verification_policy"
    ]["revalidation_required_after_days"]


def test_real_schema_is_valid(schema):
    Draft202012Validator.check_schema(schema)


def test_baseline_record_passes_data_validation(
    valid_record, schema, source_context
):
    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is True
    assert result["errors"] == []


def test_pending_source_cannot_produce_signals(
    valid_record, schema, source_context
):
    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is True
    assert result["production_eligible"] is False
    assert "source_verification_not_verified" in (
        result["eligibility_reasons"]
    )


# =========================================================
# UNKNOWN SOURCE AND URL SECURITY
# =========================================================

def test_unknown_source_is_rejected(
    valid_record, schema, source_context
):
    valid_record["provenance"]["source_id"] = "unknown_source"

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert result["production_eligible"] is False
    assert "unknown_source" in result["errors"]


def test_unknown_source_does_not_raise_key_error(
    valid_record, schema, source_context
):
    valid_record["provenance"]["source_id"] = "unknown_source"

    result = run_validation(valid_record, schema, source_context)

    assert isinstance(result, dict)
    assert result["valid"] is False
    assert result["production_eligible"] is False


def test_non_string_source_id_is_rejected_by_schema(
    valid_record, schema, source_context
):
    valid_record["provenance"]["source_id"] = 123

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert result["production_eligible"] is False
    assert "schema_validation_failed" in result["eligibility_reasons"]
    assert any(
        error.startswith("schema:provenance/source_id:")
        for error in result["errors"]
    )


def test_null_source_id_is_rejected_by_schema(
    valid_record, schema, source_context
):
    valid_record["provenance"]["source_id"] = None

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert result["production_eligible"] is False
    assert "schema_validation_failed" in result["eligibility_reasons"]


def test_unapproved_url_host_is_rejected(
    valid_record, schema, source_context
):
    valid_record["provenance"]["source_url"] = (
        "https://malicious.example/fake-market-data"
    )

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "source_url_not_allowlisted" in result["errors"]


def test_http_source_url_is_rejected(
    valid_record, schema, source_context
):
    valid_record["provenance"]["source_url"] = (
        "http://www.ngxgroup.com/fake"
    )

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "source_url_not_allowlisted" in result["errors"]


def test_source_url_with_credentials_is_rejected(
    valid_record, schema, source_context
):
    valid_record["provenance"]["source_url"] = (
        "https://user:password@www.ngxgroup.com/data"
    )

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "source_url_not_allowlisted" in result["errors"]


# =========================================================
# COLLECTION AUTHORIZATION
# =========================================================

def test_unapproved_manual_method_blocks_production_not_research(
    valid_record, schema, source_context
):
    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is True
    assert result["production_eligible"] is False
    assert (
        "approved_collection_method_missing"
        in result["eligibility_reasons"]
    )


def test_unapproved_automated_collection_blocks_production(
    valid_record, schema, source_context
):
    valid_record["provenance"]["collection_method"] = "authorized_api"

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is True
    assert result["production_eligible"] is False
    assert (
        "approved_collection_method_missing"
        in result["eligibility_reasons"]
        or "collection_method_not_approved_for_source"
        in result["eligibility_reasons"]
    )


def test_invalid_collection_method_is_rejected(
    valid_record, schema, source_context
):
    valid_record["provenance"]["collection_method"] = (
        "unauthorized_scraping"
    )

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert result["production_eligible"] is False


def test_missing_redistribution_permission_blocks_production(
    valid_record, schema, source_context
):
    result = run_validation(valid_record, schema, source_context)

    assert result["production_eligible"] is False
    assert (
        "redistribution_permission_not_approved"
        in result["eligibility_reasons"]
    )


# =========================================================
# PROVENANCE AND TIMESTAMPS
# =========================================================

def test_missing_published_at_key_is_rejected(
    valid_record, schema, source_context
):
    del valid_record["provenance"]["published_at"]

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "published_at_metadata_missing" in result["errors"]


def test_null_published_at_is_accepted_by_schema(
    valid_record, schema, source_context
):
    valid_record["provenance"]["published_at"] = None

    result = run_validation(valid_record, schema, source_context)

    assert "published_at_metadata_missing" not in result["errors"]


def test_naive_retrieval_timestamp_is_rejected(
    valid_record, schema, source_context
):
    valid_record["provenance"]["retrieved_at"] = (
        "2026-12-04T15:00:00"
    )

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False


def test_future_retrieval_timestamp_is_rejected(
    valid_record, schema, source_context
):
    future = datetime.now(timezone.utc) + timedelta(days=2)
    valid_record["provenance"]["retrieved_at"] = future.isoformat()

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "retrieval_timestamp_in_future" in result["errors"]


def test_publication_after_retrieval_is_rejected(
    valid_record, schema, source_context
):
    retrieved = datetime.now(timezone.utc)
    published = retrieved + timedelta(hours=1)

    valid_record["provenance"]["retrieved_at"] = retrieved.isoformat()
    valid_record["provenance"]["published_at"] = published.isoformat()

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "publication_after_retrieval" in result["errors"]


def test_trade_date_mismatch_is_rejected(
    valid_record, schema, source_context
):
    valid_record["provenance"]["trade_date"] = (
        date.today() - timedelta(days=3)
    ).isoformat()

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "trade_date_mismatch" in result["errors"]


def test_future_trade_date_is_rejected(
    valid_record, schema, source_context
):
    future = date.today() + timedelta(days=2)
    value = future.isoformat()

    valid_record["trading_session"]["trade_date"] = value
    valid_record["provenance"]["trade_date"] = value

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "trade_date_in_future" in result["errors"]


# =========================================================
# OHLC PRICE INTEGRITY
# =========================================================

@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("open", -1),
        ("high", -1),
        ("low", -1),
        ("close", -1),
        ("previous_close", -1),
        ("open", True),
        ("close", float("inf")),
        ("high", float("nan")),
    ],
)
def test_invalid_prices_are_rejected(
    valid_record, schema, source_context, field, value
):
    valid_record["raw_prices"][field] = value

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert result["production_eligible"] is False


def test_inconsistent_high_price_is_rejected(
    valid_record, schema, source_context
):
    valid_record["raw_prices"]["high"] = 99.0

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "ohlc_high_inconsistency" in result["errors"]


def test_inconsistent_low_price_is_rejected(
    valid_record, schema, source_context
):
    valid_record["raw_prices"]["low"] = 101.0

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "ohlc_low_inconsistency" in result["errors"]


def test_missing_traded_close_is_rejected(
    valid_record, schema, source_context
):
    valid_record["raw_prices"]["close"] = None

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "missing_close_for_traded_session" in result["errors"]


# =========================================================
# VOLUME INTEGRITY
# =========================================================

@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("shares_traded", -1),
        ("trades_count", -1),
        ("traded_value", -1),
        ("shares_traded", True),
        ("trades_count", float("inf")),
        ("traded_value", float("nan")),
    ],
)
def test_invalid_volume_values_are_rejected(
    valid_record, schema, source_context, field, value
):
    valid_record["volume"][field] = value

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert result["production_eligible"] is False


def test_zero_shares_with_positive_trades_is_rejected(
    valid_record, schema, source_context
):
    valid_record["volume"]["shares_traded"] = 0
    valid_record["volume"]["trades_count"] = 10

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "trades_conflict_with_zero_volume" in result["errors"]


def test_positive_shares_with_zero_trades_is_rejected(
    valid_record, schema, source_context
):
    valid_record["volume"]["shares_traded"] = 100
    valid_record["volume"]["trades_count"] = 0

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert "volume_conflicts_with_zero_trades" in result["errors"]


# =========================================================
# NO-TRADE AND SUSPENSION
# =========================================================

def test_no_trade_record_is_valid_but_not_production_eligible(
    valid_record, schema, source_context
):
    valid_record["trading_session"]["session_status"] = "no_trade"

    for field in ("open", "high", "low", "close"):
        valid_record["raw_prices"][field] = None

    valid_record["volume"]["shares_traded"] = 0
    valid_record["volume"]["trades_count"] = 0
    valid_record["volume"]["traded_value"] = 0

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is True
    assert result["production_eligible"] is False
    assert "session_not_traded" in result["eligibility_reasons"]


def test_suspended_security_cannot_be_production_eligible(
    valid_record, schema, source_context
):
    valid_record["security"]["listing_status"] = "suspended"
    valid_record["trading_session"]["session_status"] = "suspended"

    for field in ("open", "high", "low", "close"):
        valid_record["raw_prices"][field] = None

    result = run_validation(valid_record, schema, source_context)

    assert result["production_eligible"] is False


# =========================================================
# LIQUIDITY AND QUALITY
# =========================================================

def test_missing_liquidity_blocks_production(
    valid_record, schema, source_context
):
    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is True
    assert result["production_eligible"] is False
    assert "liquidity_data_missing" in result["eligibility_reasons"]


def test_unverified_quality_blocks_production(
    valid_record, schema, source_context
):
    valid_record["quality"]["status"] = "partially_verified"

    result = run_validation(valid_record, schema, source_context)

    assert result["production_eligible"] is False
    assert "record_quality_not_verified" in result["eligibility_reasons"]


def test_quality_flags_block_production(
    valid_record, schema, source_context
):
    valid_record["quality"]["validation_flags"] = ["source_conflict"]

    result = run_validation(valid_record, schema, source_context)

    assert result["production_eligible"] is False
    assert "quality_validation_flags_present" in (
        result["eligibility_reasons"]
    )


def test_missing_quality_fields_block_production(
    valid_record, schema, source_context
):
    valid_record["quality"]["missing_fields"] = ["isin"]

    result = run_validation(valid_record, schema, source_context)

    assert result["production_eligible"] is False
    assert "quality_missing_fields_present" in (
        result["eligibility_reasons"]
    )


# =========================================================
# CORPORATE ACTIONS
# =========================================================

def test_unverified_corporate_action_blocks_production(
    valid_record, schema, source_context
):
    valid_record["corporate_actions"] = [
        {
            "event_type": "cash_dividend",
            "verification_status": "unverified",
        }
    ]

    result = run_validation(valid_record, schema, source_context)

    assert result["production_eligible"] is False
    assert "corporate_action_not_verified" in (
        result["eligibility_reasons"]
    )


def test_verified_corporate_action_does_not_add_blocker(
    valid_record, schema, source_context
):
    valid_record["corporate_actions"] = [
        {
            "event_type": "cash_dividend",
            "verification_status": "verified",
        }
    ]

    result = run_validation(valid_record, schema, source_context)

    assert "corporate_action_not_verified" not in (
        result["eligibility_reasons"]
    )


# =========================================================
# FAIL-CLOSED AND INPUT IMMUTABILITY
# =========================================================

def test_validation_does_not_mutate_record(
    valid_record, schema, source_context
):
    original = copy.deepcopy(valid_record)

    run_validation(valid_record, schema, source_context)

    assert valid_record == original


def test_invalid_schema_record_is_fail_closed(
    valid_record, schema, source_context
):
    del valid_record["security"]["ticker"]

    result = run_validation(valid_record, schema, source_context)

    assert result["valid"] is False
    assert result["production_eligible"] is False
    assert "schema_validation_failed" in (
        result["eligibility_reasons"]
    )


def test_result_always_contains_expected_fields(
    valid_record, schema, source_context
):
    result = run_validation(valid_record, schema, source_context)

    assert set(result) == {
        "valid",
        "production_eligible",
        "errors",
        "eligibility_reasons",
        "validator_version",
    }


def test_result_contains_validator_version(
    valid_record, schema, source_context
):
    result = run_validation(valid_record, schema, source_context)

    assert result["validator_version"] == VALIDATOR_VERSION


# =========================================================
# REGISTRY SECURITY
# =========================================================

def test_duplicate_source_id_is_rejected(registry):
    corrupted = copy.deepcopy(registry)
    corrupted["sources"].append(
        copy.deepcopy(corrupted["sources"][0])
    )

    with pytest.raises(
        ValidationFailure,
        match="Duplicate source id",
    ):
        validate_registry(corrupted)


def test_invalid_revalidation_period_is_rejected(registry):
    corrupted = copy.deepcopy(registry)
    corrupted["source_verification_policy"][
        "revalidation_required_after_days"
    ] = True

    with pytest.raises(
        ValidationFailure,
        match="Invalid source verification revalidation period",
    ):
        validate_registry(corrupted)


def test_non_https_registry_source_is_rejected(registry):
    corrupted = copy.deepcopy(registry)
    corrupted["sources"][0]["url"] = (
        "http://www.ngxgroup.com/data"
    )

    with pytest.raises(
        ValidationFailure,
        match="source URL must be HTTPS",
    ):
        validate_registry(corrupted)


def test_unallowlisted_registry_host_is_rejected(registry):
    corrupted = copy.deepcopy(registry)
    corrupted["sources"][0]["allowed_url_hosts"] = [
        "malicious.example"
    ]

    with pytest.raises(
        ValidationFailure,
        match="canonical URL host is not allowlisted",
    ):
        validate_registry(corrupted)

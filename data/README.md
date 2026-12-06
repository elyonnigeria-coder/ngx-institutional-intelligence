
# NGX INSTITUTIONAL INTELLIGENCE
# MARKET DATA FOUNDATION

Version: 2.0
Market: Nigerian Exchange (NGX)
Base currency: NGN
Initial frequency: Daily
Operating mode: Research and signals only

---

## 1. MISSION AND OBJECTIVES

Build a reliable, auditable, reproducible and cost-conscious market data foundation for Nigerian Exchange equities.

This data foundation is the common source of validated market information for all analytical engines.

Its primary objectives are:

- Cover all listed NGX equities.
- Collect historical daily market data from verifiable sources.
- Preserve original source records.
- Standardize market data into a common format.
- Detect missing, inconsistent or unreliable information.
- Maintain corporate action and trading status records.
- Provide consistent datasets to all selected analytical engines.
- Support historical research, quantitative analysis and signal generation.

The initial implementation must remain simple and operationally economical.

---

## 2. DATA SOURCE POLICY

### 2.1 Source priority

Use the following source hierarchy:

1. Official Nigerian Exchange publications and market information.
2. Official company announcements and investor relations disclosures.
3. Official regulatory and corporate filings.
4. Publicly accessible and independently verifiable financial data providers.
5. Other secondary sources, only when their origin and reliability can be established.

Official sources must be preferred whenever the relevant information is available.

### 2.2 Source requirements

Every source must have:

- Source name.
- Original URL or document reference.
- Retrieval timestamp.
- Publication date, when available.
- Data coverage period.
- Currency and units, where applicable.
- Verification status.
- Applicable access and usage restrictions.

Public accessibility must not automatically be interpreted as permission for unrestricted commercial reuse.

Respect source terms, licensing conditions and applicable restrictions.

### 2.3 Source conflicts

When two sources report different values:

- Preserve both original records.
- Record the discrepancy.
- Prefer the authoritative source when identifiable.
- Do not silently overwrite conflicting information.
- Flag unresolved discrepancies for review.

Never invent a replacement value.

---

## 3. INITIAL DATA COVERAGE

### 3.1 Equity universe

Cover all listed NGX equities.

Maintain a security master containing, where available:

- Company name.
- Official ticker symbol.
- Exchange identifier.
- Listing status.
- Listing date.
- Sector.
- Security classification.
- Currency.
- Last verified date.

Include illiquid securities in the research universe.

Exclude suspended securities from executable trading signals until their trading status is verified.

### 3.2 Daily market data

Collect the following fields when available:

| Field | Description |
|---|---|
| date | NGX trading date |
| ticker | Official security symbol |
| open | Opening price |
| high | Highest traded price |
| low | Lowest traded price |
| close | Closing price |
| volume | Number of shares traded |
| traded_value | Total traded value |
| previous_close | Previous valid closing price |
| source | Original data source |
| retrieved_at | Retrieval timestamp |
| verification_status | Data verification status |

Store original reported values without silently modifying them.

### 3.3 Additional information

Collect when publicly available:

- Company announcements.
- Financial statements.
- Earnings reports.
- Dividend declarations.
- Dividend payment dates.
- Rights issues.
- Stock splits.
- Bonus issues.
- Mergers and acquisitions.
- Other corporate actions.
- Trading suspensions and resumptions.

Do not assume that all historical information is available for every security.

---

## 4. RAW DATA AND NORMALIZED DATA

Maintain three distinct data layers.

### 4.1 Raw layer

Purpose: preserve original source information.

Requirements:

- Keep original records unchanged.
- Record source and retrieval timestamp.
- Preserve original units and field names.
- Retain import and verification history.
- Never silently replace historical raw records.

### 4.2 Normalized layer

Purpose: provide standardized data for analysis.

Requirements:

- Standardized ticker symbols.
- Consistent trading dates.
- Consistent NGN monetary units.
- Standardized OHLCV fields.
- Explicit missing-value representation.
- Corporate action references.
- Data quality flags.

Every normalized record must be traceable to its original source.

### 4.3 Adjusted data layer

Purpose: support historically consistent return calculations.

Where sufficient information exists, provide:

- Unadjusted historical prices.
- Split-adjusted prices.
- Dividend-adjusted prices, when methodology and data permit.
- Corporate action adjustment factors.
- Adjustment methodology and calculation date.

Never mix adjusted and unadjusted prices without explicit identification.

Never apply an adjustment when the underlying corporate action cannot be verified.

---

## 5. DATA QUALITY AND VALIDATION

Every imported dataset must undergo automated validation.

### 5.1 Structural validation

Check:

- Required fields.
- Valid ticker symbols.
- Valid dates.
- Correct data types.
- Currency and units.
- Duplicate records.
- Missing values.
- Source identification.

### 5.2 Price validation

For records with complete OHLC prices:

- Prices must be numeric.
- Prices must be non-negative.
- High must be greater than or equal to low.
- High must be greater than or equal to open and close.
- Low must be less than or equal to open and close.

Invalid records must be flagged and excluded from calculations that require valid prices.

### 5.3 Volume and traded value

Check:

- Volume must be numeric and non-negative.
- Traded value must be numeric and non-negative.
- Zero volume must not automatically be interpreted as a missing record.
- Trading activity must be consistent with the reported security status.

### 5.4 Temporal validation

Check:

- Valid NGX trading dates.
- Duplicate dates for the same security.
- Unexpected gaps in historical records.
- Market holidays.
- Suspensions.
- Trading resumptions.
- Publication and retrieval timestamps.

A missing trading record must not automatically be interpreted as a zero-price session.

### 5.5 Anomaly detection

Flag, without automatically deleting:

- Extreme daily price movements.
- Unusual volume changes.
- Suspicious price discontinuities.
- Conflicting closing prices.
- Possible corporate action effects.
- Unexpected historical revisions.

An anomaly flag is not proof that a record is incorrect.

---

## 6. MISSING DATA POLICY

Missing data must remain explicitly missing.

The system must never:

- Invent historical prices.
- Replace missing prices with zero.
- Copy the previous close as an actual closing price.
- Treat a non-trading day as a trading session.
- Infer trading volume without a verified source.
- Present estimated values as official market observations.

Permitted treatments:

- Flag the missing field.
- Identify the affected date and security.
- Search an approved alternative source.
- Preserve the original missing-data status.
- Exclude affected observations from calculations when necessary.

Every analytical engine must receive missing-data indicators where relevant.

---

## 7. DATA VERIFICATION STATUS

Each record or dataset must have an explicit status:

### VERIFIED
Source and required fields have passed the applicable verification checks.

### PARTIALLY_VERIFIED
Some information is valid, but one or more required fields remain incomplete or uncertain.

### MISSING
Required information is unavailable.

### REJECTED
The record failed critical validation or source-integrity checks.

Rejected records must not enter production signal calculations.

---

## 8. CORPORATE ACTIONS

Corporate actions must be recorded separately from ordinary daily market prices.

Track when available:

- Stock splits.
- Bonus issues.
- Rights issues.
- Cash dividends.
- Special dividends.
- Mergers.
- Acquisitions.
- Delistings.
- Other capital restructuring events.

Each event should include:

- Security ticker.
- Event type.
- Announcement date.
- Effective date.
- Relevant payment or entitlement dates.
- Official source.
- Verification status.
- Adjustment methodology, when applicable.

Corporate actions must be considered when calculating historical returns and comparing prices across periods.

---

## 9. LIQUIDITY AND EXECUTION DATA

The data foundation must support liquidity analysis for every listed equity.

Collect when available:

- Average daily volume.
- Average daily traded value.
- Trading frequency.
- Bid-ask spread.
- Recent trading activity.
- Suspended or inactive status.

Liquidity classification:

- HIGH
- INTERMEDIATE
- LOW

Classification thresholds must be calibrated using historical NGX data.

Do not classify a security as highly liquid merely because it has a high price or market capitalization.

Execution feasibility must be assessed separately from expected return.

Low-liquidity securities may remain in research rankings but must carry appropriate warnings and execution restrictions.

---

## 10. HISTORICAL STORAGE AND TRACEABILITY

Maintain separate storage for:

1. Raw source data.
2. Normalized market data.
3. Adjusted historical data.
4. Corporate action records.
5. Security master.
6. Data quality reports.
7. Import logs.
8. Source metadata.

Each import operation should record:

- Import identifier.
- Source.
- Start and completion timestamps.
- Number of records received.
- Number of records accepted.
- Number of records rejected.
- Number of missing records.
- Validation outcome.

Historical source records must remain reproducible and auditable.

---

## 11. COMMON DATA FORMAT FOR ANALYTICAL ENGINES

All analytical engines must consume the same validated normalized dataset.

Selected engines:

- Qlib.
- Kronos.
- TimesFM.
- TradingAgents.
- FinRL.

The common data layer must provide:

- Standardized historical prices.
- Trading volume.
- Trading dates.
- Security identifiers.
- Corporate action information.
- Liquidity indicators.
- Missing-data indicators.
- Data source metadata.

Engine-specific transformations must take place after the common validation layer.

No engine may independently invent or silently modify source market data.

An engine must not be declared operational until its integration, data compatibility and output have been tested.

---

## 12. INITIAL PIPELINE IMPLEMENTATION

The first implementation must focus on a simple daily pipeline.

Expected workflow:

1. Identify approved data sources.
2. Retrieve available NGX market data.
3. Preserve original source records.
4. Normalize the data.
5. Validate prices, volume and dates.
6. Check duplicates and missing observations.
7. Record corporate actions.
8. Generate data quality reports.
9. Publish validated datasets for analytical use.

The pipeline must support repeatable imports and safe recovery after failed operations.

Do not introduce complex streaming infrastructure or expensive services before the daily historical pipeline is operational.

---

## 13. SECURITY AND OPERATIONAL SAFETY

- Store credentials outside source code.
- Never commit API keys or passwords.
- Use environment variables or approved secret storage.
- Log data import failures.
- Preserve historical audit records.
- Restrict write access to raw historical datasets.
- Validate external input before processing.
- Avoid executing untrusted downloaded files.

---

## 14. FINANCIAL AND RESEARCH SAFETY

The platform operates in signals-only mode.

It must not:

- Execute automatic orders.
- Guarantee investment returns.
- Present forecasts as certain outcomes.
- Generate executable signals from rejected data.
- Ignore transaction costs.
- Ignore liquidity and execution constraints.

Signals must account for:

- Estimated transaction costs.
- Slippage assumptions.
- Liquidity.
- Data quality.
- Forecast uncertainty.
- Downside risk.

High-risk opportunities must carry a separate risk warning.

---

## 15. ACCEPTANCE CRITERIA

The initial data foundation is considered ready for integration when:

- The NGX equity universe can be represented.
- Approved data sources are documented.
- Historical daily records can be imported.
- Original source records are preserved.
- Normalized OHLCV data passes validation.
- Duplicate records are detected.
- Missing data is explicitly flagged.
- Corporate actions can be recorded.
- Suspended securities are identifiable.
- Data provenance is reproducible.
- Quality reports can be generated.
- All five analytical engines can receive the common data format.

Passing these criteria does not prove that forecasts are profitable or that every analytical engine is operational.

---

## 16. IMPLEMENTATION PRIORITY

Build in this order:

1. Security master and NGX equity universe.
2. Approved source registry.
3. Daily historical data importer.
4. Raw data storage.
5. Normalization and validation.
6. Corporate action records.
7. Data quality reporting.
8. Common engine data interface.
9. Historical backtesting dataset.

The priority is data reliability, traceability and reproducibility.

Complexity, infrastructure cost and processing frequency must remain proportional to demonstrated operational needs.

---

END OF DOCUMENT

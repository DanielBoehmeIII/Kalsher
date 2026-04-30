# Kalsher Project Status

Last updated: 2026-04-30

## Current Summary

Kalsher is a live Kalshi market scanner with working market ingestion, quote normalization, stable IDs, snapshot history, domain classification, domain model routing, optional provider-backed evidence adapters, ranking diagnostics, API diagnostics, and a componentized Next.js dashboard.

The system remains conservative. It does not claim profitability, does not invent external facts, and does not create random domain edges. Domain models use configured evidence, Kalshi contract structure, quote quality, or explicit missing-evidence statuses.

## Working Pipeline

The current live pipeline is:

1. Fetch Kalshi market pages.
2. Parse active markets into stable `ActiveMarket` objects.
3. Normalize quotes into `p_market`.
4. Reject unusable or junk-wide quotes from ranking.
5. Load prior snapshots before writing the current snapshot.
6. Classify each market into a visible category and internal domain.
7. Collect optional external evidence through domain adapters.
8. Evaluate the selected domain model through the registry.
9. Compute domain, snapshot, and microstructure adjustments separately.
10. Compute cost-adjusted edge, required edge, confidence, and position sizing.
11. Rank only markets with usable, rankable quotes, sufficient volume, and edge above the cost-adjusted threshold.
12. Return ranked opportunities, near misses, blockers, coverage, and missing-evidence diagnostics.

Snapshot causality is preserved: the current scan is not used as prior history for that same scan.

## Main Files

- `data/kalshi_client.py`: Kalshi pagination, quote parsing, stable IDs, lifecycle and quote diagnostics, snapshot read/write.
- `live/inference.py`: domain classification, domain models, registry, snapshot/microstructure adjustments, required-edge logic, prediction output.
- `data/evidence_adapters.py`: domain adapter orchestration, sports contract parsing, provider status normalization, safe missing-key behavior.
- `data/providers/`: provider clients for The Odds API, Alpha Vantage, Open-Meteo, GDELT, and entertainment open-data sources, with retries, cache fallback, and secret redaction.
- `api/main.py`: FastAPI endpoints, scan orchestration, ranked/near-miss diagnostics, provider status serialization, export support.
- `ui/app/page.tsx`: thin entry point for the dashboard.
- `ui/app/api/scan/route.ts`: Next API proxy to the FastAPI scanner.
- `ui/components/`: componentized dashboard, metrics, source health, model coverage, charts, opportunity tabs, diagnostics, command palette, loading/error states.
- `tests/test_inference.py`: domain model, cost-adjusted edge, and probability logic tests.
- `tests/test_scan_api.py`: scan API, quote filtering, snapshot causality, and diagnostics tests.
- `tests/test_provider_adapters.py`: provider adapter parsing, mocked provider responses, and non-fatal missing-key tests.

## Supported Domains

The registry currently supports:

- `sports`
- `politics/elections`
- `macro/economics`
- `commodities`
- `crypto`
- `weather/climate`
- `entertainment/culture`
- `financial/markets`
- `technology/science`
- `legal/regulatory/geopolitical`
- `general/unknown`

The classifier uses market title, ticker, stable ID, category, subtitle, and tags. It is tuned around the current live Kalshi scan, where sports and cross-category sports parlays dominate.

## Domain Model Behavior

### Sports

`SportsDomainModel` parses sport type, sports form, participants, stat thresholds, side, leg count, complexity score, and quote quality.

Supported sports forms include:

- `single_game_result`
- `player_prop`
- `team_prop` where parseable
- `spread`
- `over_under`
- `multi_leg_parlay`
- `cross_category_parlay`
- `tournament/outright`
- `unknown_sports`

Sports can now use configured odds-provider evidence for matched events. If odds evidence is missing or ambiguous, the model falls back to structural behavior only. Complex high-probability parlays may receive a small fragility adjustment, and complex very-low-probability parlays may receive a tiny tail-floor adjustment when quote quality is acceptable.

### Macro

`MacroDomainModel` uses FRED-derived `MacroSignals` only for macro-classified markets. If FRED fails, it returns `source_failed` and scanning continues.

It parses broad macro indicators such as CPI, PCE, Fed/rates, jobs, GDP, recession, treasury yields, mortgage rates, and retail sales. The current adjustment is a broad trend hook, not a calibrated release forecast.

### Crypto

`CryptoDomainModel` uses CoinGecko momentum and spot price for mapped crypto assets such as BTC and ETH when the contract is a price-threshold style market.

Regulatory crypto markets do not get a spot-price-based adjustment; they require regulatory or news evidence.

### Weather, Financial, Commodities, Culture, Legal/Geo

These domains now have real provider paths:

- weather: Open-Meteo geocoding and forecast threshold comparison
- financial: Alpha Vantage quote threshold comparison
- commodities: Alpha Vantage commodity or proxy quote threshold comparison
- culture/news: GDELT recent article and source-count evidence
- entertainment/culture: Apple iTunes Search API catalog context, MusicBrainz release context, and Reddit public-search social trend context
- legal/geopolitical/news: GDELT recent article and source-count evidence

Provider evidence is used only when the adapter can parse the contract and retrieve applicable data. Missing, ambiguous, disabled, or failed providers return explicit status and missing-evidence fields instead of fabricating an edge.

### Politics And Technology

Politics/elections and technology/science routes are present in the domain layer and diagnostics. They currently depend on external evidence paths and remain conservative when direct evidence is unavailable.

### Unknown

`UnknownDomainModel` is the safe fallback.

It returns:

- status: `model_missing`
- adjustment: `0.0`
- confidence: `0.0`
- missing evidence: `unknown_domain_model_missing`

Only snapshot and microstructure can affect these markets.

## Optional Evidence Providers

Provider clients live in `data/providers/`.

Current clients:

- `TheOddsApiSportsClient`
- `AlphaVantageFinancialClient`
- `OpenMeteoWeatherClient`
- `GdeltNewsClient`
- `EntertainmentOpenDataClient`

Current behavior:

- providers are optional
- missing keys return `missing_key`
- Open-Meteo, GDELT, Apple iTunes Search, MusicBrainz, and Reddit public-search paths do not require API keys, though MusicBrainz/Reddit user-agent env vars are supported
- provider responses are cached
- stale successful cache can be used as degraded fallback where configured
- provider errors are caught and redacted
- `/scan`, `/scan/summary`, `/diagnostics/export`, and `/health` expose provider and evidence statuses

## Environment Variables

`.env.example` includes placeholders for:

- Kalshi source config
- FRED keys
- live/paper execution flags
- UI API URL
- sports odds provider keys and settings
- polling/election evidence keys
- weather evidence settings
- Alpha Vantage financial and commodity evidence keys
- culture/news evidence settings
- entertainment open-data settings (`MUSICBRAINZ_USER_AGENT`, `ITUNES_COUNTRY`, `REDDIT_USER_AGENT`, `SOCIAL_TREND_REDDIT_ENABLED`)
- legal/geopolitical evidence settings
- commodity evidence settings

No real secrets are stored.

## API Diagnostics

`/scan` currently returns:

- ranked opportunities, near misses, closest edges, and top candidates
- `domain_counts`
- `domain_model_status_counts`
- `missing_model_counts`
- `missing_evidence_counts`
- `blocker_counts`
- `trade_blocker_counts`
- `edge_status_counts`
- `provider_status_by_domain`
- `provider_errors_by_domain`
- `active_domain_models`
- `inactive_domain_models`
- `model_coverage`
- `unsupported_domain_count`
- `unclassified_examples`
- `top_unknown_tokens`
- counts of markets with domain, snapshot, microstructure, and external-evidence adjustments
- `external_evidence_status`

Additional endpoints:

- `/scan/summary`: compact scanner diagnostics.
- `/diagnostics/export`: JSON export, or CSV with `format=csv`.
- `/health`: source and provider health snapshot.

These diagnostics are intended to make missing evidence, ranking blockers, and model coverage visible.

## UI Status

The Next.js UI is now componentized and client-refresh driven.

It shows:

- source health
- market and ranking metrics
- why no trades / blocker summary
- model coverage
- domain distribution charts
- missing evidence chart
- adjustment source chart
- diagnostics summary
- ranked opportunities
- near misses and full scan table
- external evidence routing
- command palette
- loading skeleton and error states
- optional auto-refresh

The scan table includes domain explanation, parsed market type, evidence quality, adjustment reason, missing data reason, sports form, legs, complexity, participants, adjustment components, quote status, rank score, and blocker/improvement hints.

## Latest Validation

Validation commands run on 2026-04-29:

```bash
pytest
npm run build
```

Latest observed results:

- `pytest`: 77 passed
- `npm run build`: passed
- Next.js build output includes `/`, `/_not-found`, and `/api/scan`

Live API note:

- `curl -s http://127.0.0.1:8000/health` did not connect because no backend server was listening on port 8000 during this update.

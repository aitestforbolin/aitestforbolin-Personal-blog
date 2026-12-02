import datetime as dt
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).parents[1] / "scripts" / "build_market_briefing_packet.py"
SPEC = importlib.util.spec_from_file_location("market_packet", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def asset(source="Yahoo Finance"):
    return {
        "id": "DXY",
        "source": source,
        "comparison": {
            "kind": "16:00_ET",
            "previous": None,
            "current": {"date": "2026-08-25", "value": 98.8},
        },
    }


class MarketBriefingPacketTests(unittest.TestCase):
    def test_null_daily_close_requires_completed_regular_quote_near_close(self):
        payload = self.yahoo_daily_payload([("2026-10-09", 110.38), ("2026-10-12", None)])
        end = int(dt.datetime.fromisoformat("2026-10-12T16:00:00-04:00").timestamp())
        payload["chart"]["result"][0]["meta"] = {"regularMarketTime": end, "regularMarketPrice": 111.45, "chartPreviousClose": 999,
                                                "currentTradingPeriod": {"regular": {"end": end}}}
        row = {"id": "XLC"}
        self.assertTrue(MODULE.normalize_session_market(row, "2026-10-12", payload))
        self.assertEqual(row["previousClose"], 110.38)
        self.assertEqual(row["price"], 111.45)
        self.assertEqual(row["priceSourceBasis"], "completed_regular_session_quote")
        self.assertEqual(MODULE.session_change_issues(row, "2026-10-12"), [])
        for timestamp in [end - 1, end - 60, end + 6, end + 60, end - 3 * 86400]:
            payload["chart"]["result"][0]["meta"]["regularMarketTime"] = timestamp
            self.assertIsNone(MODULE.yahoo_daily_session_pair(payload, "2026-10-12"))
        payload["chart"]["result"][0]["meta"]["regularMarketTime"] = end
        payload["chart"]["result"][0]["timestamp"].pop()
        self.assertIsNone(MODULE.yahoo_daily_session_pair(payload, "2026-10-12"))

    def test_bond_holiday_uses_latest_real_official_date_without_relabelling(self):
        points = [{"time": dt.datetime.fromisoformat(day + "T15:30:00-04:00").timestamp() * 1000, "value": value}
                  for day, value in [("2026-10-08", 5.22), ("2026-10-09", 5.24)]]
        item = MODULE.macro_asset({"id": "US10Y", "source": "U.S. Treasury", "points": points}, "2026-10-12")
        self.assertEqual(item["comparison"]["current"]["date"], "2026-10-09")
        self.assertEqual(item["comparison"]["previous"]["date"], "2026-10-08")
        self.assertTrue(item["comparison"]["marketClosed"])
        self.assertEqual(MODULE.treasury_comparison_issues([item], "2026-10-12"), ["US02Y", "US30Y"])
        self.assertIn("US10Y", MODULE.treasury_comparison_issues([item], "2026-10-13"))
        item["comparison"]["current"]["date"] = "2026-10-08"
        self.assertIn("US10Y", MODULE.treasury_comparison_issues([item], "2026-10-12"))

    def test_daily_history_cache_gap_uses_same_provider_explicit_window(self):
        stale = self.yahoo_daily_payload([("2026-10-08", 110), ("2026-10-09", 111)])
        fresh = self.yahoo_daily_payload([("2026-10-09", 111), ("2026-10-12", 112)])
        row = {"id": "XLC"}
        with mock.patch.object(MODULE, "fetch_json", side_effect=[stale, fresh]) as fetch:
            self.assertEqual(MODULE.normalize_session_markets([row], "2026-10-12"), [])
        self.assertEqual(row["priceDate"], "2026-10-12")
        self.assertEqual(row["previousCloseDate"], "2026-10-09")
        self.assertIn("query2.finance.yahoo.com", fetch.call_args_list[1].args[0])
        self.assertIn("period1=", fetch.call_args_list[1].args[0])

    def test_all_daily_history_requests_missing_target_still_fail(self):
        stale = self.yahoo_daily_payload([("2026-10-08", 110), ("2026-10-09", 111)])
        with mock.patch.object(MODULE, "fetch_json", return_value=stale):
            self.assertEqual(MODULE.normalize_session_markets([{"id": "XLRE"}], "2026-10-12"), ["XLRE:daily_pair_missing"])

    @staticmethod
    def yahoo_daily_payload(rows, chart_previous_close=None):
        return {
            "chart": {"result": [{
                "meta": {"chartPreviousClose": chart_previous_close},
                "timestamp": [
                    int(dt.datetime.fromisoformat(day + "T16:00:00-04:00").timestamp())
                    for day, _ in rows
                ],
                "indicators": {"quote": [{"close": [value for _, value in rows]}]},
            }]}
        }

    def test_rows_from_supported_shapes(self):
        rows = [{"id": "SPX"}]
        self.assertEqual(MODULE.rows_from(rows, ("markets",)), rows)
        self.assertEqual(MODULE.rows_from({"markets": rows}, ("markets",)), rows)
        self.assertEqual(MODULE.rows_from({"data": rows}, ("markets", "data")), rows)

    def test_market_date_accepts_iso_and_milliseconds(self):
        self.assertEqual(MODULE.market_date({"tradingDate": "2026-08-10"}), "2026-08-10")
        self.assertEqual(MODULE.market_date({"updatedAt": 1786320000000}), "2026-08-10")

    def test_source_metadata_preserves_revision_and_fetch_time(self):
        self.assertEqual(
            MODULE.source_metadata({
                "sourceRevision": "rev-1", "fetchedAt": 123, "data": [],
            }),
            {"sourceRevision": "rev-1", "fetchedAt": 123},
        )

    def test_2026_09_17_dow_uses_previous_actual_trading_day(self):
        payload = self.yahoo_daily_payload(
            [
                ("2026-09-15", 52064.10),
                ("2026-09-16", 51461.90),
                ("2026-09-17", 51778.04),
            ],
            chart_previous_close=52064.10,
        )
        row = {"id": "DJI", "previousClose": 52064.10, "changePercent": -0.55}
        self.assertTrue(MODULE.normalize_session_market(row, "2026-09-17", payload))
        self.assertAlmostEqual(row["price"], 51778.04, places=2)
        self.assertAlmostEqual(row["previousClose"], 51461.90, places=2)
        self.assertAlmostEqual(row["change"], 316.14, places=2)
        self.assertAlmostEqual(row["changePercent"], 0.6143, places=4)
        self.assertEqual(row["priceDate"], "2026-09-17")
        self.assertEqual(row["previousCloseDate"], "2026-09-16")
        self.assertEqual(MODULE.session_change_issues(row, "2026-09-17"), [])

    def test_all_index_and_sector_assets_have_daily_history_mappings(self):
        self.assertEqual(
            set(MODULE.SESSION_YAHOO_SYMBOLS),
            MODULE.SESSION_MARKET_IDS,
        )

    def test_session_change_validation_rejects_inconsistent_values(self):
        row = {
            "id": "SPX",
            "price": 101,
            "previousClose": 100,
            "change": -1,
            "changePercent": 1,
            "priceDate": "2026-09-17",
            "previousCloseDate": "2026-09-16",
        }
        issues = MODULE.session_change_issues(row, "2026-09-17")
        self.assertIn("SPX:change_mismatch", issues)
        self.assertIn("SPX:direction_mismatch", issues)

    def test_market_api_requests_five_day_history(self):
        self.assertIn("range=5d", MODULE.MARKETS_URL)

    def test_safe_error_details_preserve_http_status_and_retries(self):
        failure = MODULE.FetchFailure(
            category="http",
            attempts=3,
            exception_type="HTTPError",
            http_status=429,
        )
        self.assertEqual(
            MODULE.safe_error_details(failure),
            {
                "category": "http",
                "exceptionType": "HTTPError",
                "attempts": 3,
                "retries": 2,
                "httpStatus": 429,
            },
        )

    def test_required_sector_contract_is_complete(self):
        sectors = {"XLK", "XLY", "XLC", "XLV", "XLU", "XLP", "XLE", "XLI", "XLB", "XLRE", "XLF"}
        self.assertTrue(sectors <= MODULE.REQUIRED_MARKETS)
        self.assertIn("SOX", MODULE.REQUIRED_MARKETS)

    def test_breadth_requires_numeric_counts_and_consistent_percentage(self):
        rows = [
            {
                "id": "SP500", "advancers": 283, "decliners": 218,
                "advancePercent": 56.4870259481, "status": "ok",
            },
            {
                "id": "NASDAQ", "advancers": 1991, "decliners": 2766,
                "advancePercent": 99.0, "status": "ok",
            },
        ]
        missing, invalid = MODULE.breadth_quality_issues(rows)
        self.assertEqual(missing, [])
        self.assertEqual(invalid, ["NASDAQ:percent_mismatch"])

        rows[0]["advancePercent"] = None
        _, invalid = MODULE.breadth_quality_issues(rows)
        self.assertIn("SP500:missing_numeric", invalid)

    def test_breadth_cache_requires_same_date_and_complete_values(self):
        rows = [
            {"id": "SP500", "advancers": 283, "decliners": 218, "advancePercent": 56.487},
            {"id": "NASDAQ", "advancers": 1991, "decliners": 2766, "advancePercent": 41.854},
        ]
        packet = {"tradingDate": "2026-08-26", "breadth": rows}
        self.assertEqual(
            MODULE.same_date_cached_breadth(packet, "2026-08-26"), rows
        )
        self.assertEqual(MODULE.same_date_cached_breadth(packet, "2026-08-25"), [])
        packet["breadth"][0]["advancePercent"] = None
        self.assertEqual(MODULE.same_date_cached_breadth(packet, "2026-08-26"), [])

    def test_fresh_swissquote_gold_quote_is_noncritical_when_anchor_is_missing(self):
        assets = [{
            "id": "GOLD",
            "source": "Swissquote",
            "price": 4603.56,
            "updatedAt": 1787775540000,
            "comparison": {"previous": {"value": 4667.095}, "current": None},
        }]
        critical, warnings = MODULE.classify_comparison_gaps(
            assets, "2026-08-26", ["GOLD"]
        )
        self.assertEqual(critical, [])
        self.assertEqual(warnings, ["GOLD:latest_only_no_16:00_ET_anchor"])

    def test_yahoo_gold_proxy_replaces_missing_spot_anchors(self):
        previous = int(dt.datetime(2026, 8, 31, 19, 55, tzinfo=dt.timezone.utc).timestamp())
        current = int(dt.datetime(2026, 9, 1, 19, 55, tzinfo=dt.timezone.utc).timestamp())
        payload = {
            "chart": {"result": [{
                "timestamp": [previous, current],
                "indicators": {"quote": [{"close": [4470.0, 4430.0]}]},
            }]}
        }
        assets = [{
            "id": "GOLD",
            "source": "Swissquote",
            "price": 4429.8,
            "comparison": {"previous": None, "current": None},
        }]
        with mock.patch.object(MODULE, "fetch_json", return_value=payload):
            changed = MODULE.replace_missing_gold_anchor_with_yahoo_proxy(
                assets, "2026-09-01"
            )
        self.assertTrue(changed)
        self.assertEqual(assets[0]["source"], "Yahoo Finance")
        self.assertEqual(assets[0]["sourceSymbol"], "GC=F")
        self.assertEqual(assets[0]["instrumentId"], "GC_FUTURES")
        self.assertEqual(assets[0]["instrumentType"], "futures_proxy")
        self.assertEqual(assets[0]["proxyFor"], "XAU/USD")
        self.assertEqual(assets[0]["comparison"]["previous"]["value"], 4470.0)
        self.assertEqual(assets[0]["comparison"]["current"]["value"], 4430.0)
        self.assertFalse(
            any(issue.startswith("GOLD:") for issue in MODULE.macro_provider_issues(assets))
        )

    def test_unlabelled_yahoo_gold_is_rejected(self):
        assets = [{
            "id": "GOLD", "source": "Yahoo Finance", "sourceSymbol": "GC=F",
        }]
        self.assertIn("GOLD:Yahoo Finance", MODULE.macro_provider_issues(assets))

    def test_stale_gold_quote_remains_critical(self):
        assets = [{
            "id": "GOLD", "source": "Swissquote", "price": 4603.56,
            "updatedAt": 1787688000000,
        }]
        critical, warnings = MODULE.classify_comparison_gaps(
            assets, "2026-08-26", ["GOLD"]
        )
        self.assertEqual(critical, ["GOLD"])
        self.assertEqual(warnings, [])

    def test_compact_market_drops_history_points(self):
        row = {"id": "SPX", "price": 10, "changePercent": 1, "points": [{"time": 1, "value": 9}]}
        self.assertEqual(
            MODULE.compact_market(row),
            {"id": "SPX", "price": 10, "changePercent": 1},
        )

    def test_future_events_reads_curated_event_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data"
            data.mkdir()
            (data / "us-macro-calendar.json").write_text("[]", encoding="utf-8")
            curated = [
                {"event_id": "nvda-earnings", "date_bjt": "2026-08-27", "title": "NVIDIA earnings"},
                {"event_id": "expired", "date_bjt": "2026-08-10", "title": "Expired"},
            ]
            (data / "tech-company-events-curated.json").write_text(json.dumps(curated), encoding="utf-8")
            events = MODULE.future_events(dt.date(2026, 8, 26), root=root)
            self.assertEqual([event["event_id"] for event in events], ["nvda-earnings"])

    def test_local_calendar_date_uses_shanghai_not_utc(self):
        moment = dt.datetime(2026, 8, 25, 22, 10, tzinfo=dt.timezone.utc)
        self.assertEqual(MODULE.local_calendar_date(moment), dt.date(2026, 8, 26))

    def test_previous_packet_inherits_only_older_same_provider_anchor(self):
        assets = [asset()]
        previous = {
            "tradingDate": "2026-08-22",
            "macroAssets": [{
                "id": "DXY",
                "source": "Yahoo Finance",
                "comparison": {"current": {"date": "2026-08-22", "value": 99.1}},
            }],
        }
        inherited, gaps = MODULE.inherit_macro_comparisons(assets, "2026-08-25", previous)
        self.assertEqual(assets[0]["comparison"]["previous"]["value"], 99.1)
        self.assertEqual(inherited, ["DXY:previous_packet"])
        self.assertEqual(set(gaps), {"BRN1!", "BTCUSDT", "GOLD"})

    def test_provider_mismatch_is_rejected(self):
        assets = [asset("Yahoo Finance")]
        previous = {
            "tradingDate": "2026-08-22",
            "macroAssets": [{
                "id": "DXY",
                "source": "Another Provider",
                "comparison": {"current": {"date": "2026-08-22", "value": 99.1}},
            }],
        }
        inherited, gaps = MODULE.inherit_macro_comparisons(assets, "2026-08-25", previous)
        self.assertIsNone(assets[0]["comparison"]["previous"])
        self.assertEqual(inherited, [])
        self.assertIn("DXY", gaps)

    def test_yahoo_intraday_recovery_extracts_btc_close_anchors(self):
        previous = int(dt.datetime(2026, 8, 31, 19, 55, tzinfo=dt.timezone.utc).timestamp())
        current = int(dt.datetime(2026, 9, 1, 19, 55, tzinfo=dt.timezone.utc).timestamp())
        payload = {
            "chart": {"result": [{
                "timestamp": [previous, current],
                "indicators": {"quote": [{"close": [78570, 77225]}]},
            }]}
        }
        comparison = MODULE.yahoo_intraday_comparison(payload, "2026-09-01")
        self.assertEqual(comparison["previous"]["date"], "2026-08-31")
        self.assertEqual(comparison["previous"]["value"], 78570.0)
        self.assertEqual(comparison["current"]["date"], "2026-09-01")
        self.assertEqual(comparison["current"]["value"], 77225.0)
        self.assertEqual(comparison["current"]["minutesBeforeClose"], 5)

    def test_recover_yahoo_anchor_preserves_provider_and_fills_only_missing_values(self):
        previous = int(dt.datetime(2026, 8, 31, 19, 55, tzinfo=dt.timezone.utc).timestamp())
        current = int(dt.datetime(2026, 9, 1, 19, 55, tzinfo=dt.timezone.utc).timestamp())
        payload = {
            "chart": {"result": [{
                "timestamp": [previous, current],
                "indicators": {"quote": [{"close": [78570, 77225]}]},
            }]}
        }
        item = {
            "id": "BTCUSDT", "source": "Yahoo Finance",
            "comparison": {"kind": "16:00_ET", "previous": None, "current": None},
        }
        with mock.patch.object(MODULE, "fetch_json", return_value=payload):
            changed = MODULE.recover_yahoo_anchor(item, "2026-09-01")
        self.assertTrue(changed)
        self.assertEqual(item["comparison"]["previous"]["value"], 78570.0)
        self.assertEqual(item["comparison"]["current"]["value"], 77225.0)
        self.assertEqual(item["comparison"]["current"]["inheritedFrom"], "yahoo_intraday_recovery")

        mismatched = {
            "id": "BTCUSDT", "source": "Another Provider",
            "comparison": {"previous": None, "current": None},
        }
        with mock.patch.object(MODULE, "fetch_json") as fetch:
            self.assertFalse(MODULE.recover_yahoo_anchor(mismatched, "2026-09-01"))
            fetch.assert_not_called()

    def test_recover_stale_non_null_btc_pair_with_explicit_window(self):
        def payload(rows):
            return {"chart": {"result": [{
                "timestamp": [int(dt.datetime.fromisoformat(day + "T16:00:00-05:00").timestamp()) for day, _ in rows],
                "indicators": {"quote": [{"close": [value for _, value in rows]}]},
            }]}}
        item = {"id": "BTCUSDT", "source": "Yahoo Finance", "comparison": {
            "previous": {"date": "2026-11-29", "value": 90},
            "current": {"date": "2026-11-30", "value": 100},
        }}
        with mock.patch.object(MODULE, "fetch_json", side_effect=[
            payload([("2026-11-29", 90), ("2026-11-30", 100)]),
            payload([("2026-11-30", 100), ("2026-12-01", 110)]),
        ]) as fetch:
            self.assertTrue(MODULE.recover_yahoo_anchor(item, "2026-12-01"))
            self.assertIn("interval=1m", fetch.call_args.args[0])
        self.assertEqual(item["comparison"]["previous"]["date"], "2026-11-30")
        self.assertEqual(item["comparison"]["current"]["date"], "2026-12-01")

    def test_treasury_recovery_crosses_month_boundary_and_never_relabels(self):
        xml = b"""<feed xmlns:m="metadata" xmlns:d="data"><entry><m:properties>
        <d:NEW_DATE>2026-12-01T00:00:00</d:NEW_DATE><d:BC_2YEAR>4.5</d:BC_2YEAR>
        <d:BC_10YEAR>4.9</d:BC_10YEAR><d:BC_30YEAR>5.2</d:BC_30YEAR>
        </m:properties></entry></feed>"""
        current = MODULE.parse_treasury_curve(xml)
        previous = {"2026-11-30": {"US02Y": 4.4, "US10Y": 4.8, "US30Y": 5.2}}
        markets = []
        with mock.patch.object(MODULE, "fetch_treasury_month", side_effect=[current, previous]) as fetch:
            audit = MODULE.recover_treasury_markets(markets, "2026-12-01")
        self.assertEqual([call.args[0] for call in fetch.call_args_list], ["202612", "202611"])
        self.assertEqual(audit["status"], "ok")
        self.assertEqual(len(markets), 3)
        assets = [MODULE.macro_asset(row, "2026-12-01") for row in markets]
        self.assertEqual(MODULE.treasury_comparison_issues(assets, "2026-12-01"), [])
        self.assertEqual(MODULE.macro_provider_issues(assets), ["BRN1!:missing", "BTCUSDT:missing", "DXY:missing", "GOLD:missing"])
        with mock.patch.object(MODULE, "fetch_treasury_month", return_value=previous):
            missing = []
            audit = MODULE.recover_treasury_markets(missing, "2026-12-01")
        self.assertEqual(missing, [])
        self.assertEqual(audit["status"], "unavailable")

    def test_delayed_rebuild_reuses_only_same_date_swissquote_latest(self):
        current = [{
            "id": "GOLD", "source": "Swissquote", "price": 101,
            "updatedAt": int(dt.datetime(2026, 9, 3, 15, tzinfo=dt.timezone.utc).timestamp() * 1000),
        }]
        previous = {
            "tradingDate": "2026-09-02",
            "macroAssets": [{
                "id": "GOLD", "source": "Swissquote", "price": 99,
                "updatedAt": int(dt.datetime(2026, 9, 2, 19, 50, tzinfo=dt.timezone.utc).timestamp() * 1000),
            }],
        }
        self.assertTrue(
            MODULE.inherit_same_date_gold_latest(current, "2026-09-02", previous)
        )
        self.assertEqual(current[0]["price"], 99)
        self.assertEqual(current[0]["latestInheritedFrom"], "same_date_previous_packet")

        current[0]["price"] = 101
        self.assertFalse(
            MODULE.inherit_same_date_gold_latest(current, "2026-09-01", previous)
        )
        self.assertEqual(current[0]["price"], 101)

    def test_treasury_comparison_preserves_flat_consecutive_days(self):
        sep1 = int(dt.datetime(2026, 9, 1, 19, 30, tzinfo=dt.timezone.utc).timestamp() * 1000)
        sep2 = int(dt.datetime(2026, 9, 2, 19, 30, tzinfo=dt.timezone.utc).timestamp() * 1000)
        row = {
            "id": "US10Y",
            "source": "U.S. Treasury",
            "points": [
                {"time": sep1, "value": 4.79},
                {"time": sep2, "value": 4.79},
            ],
        }
        item = MODULE.macro_asset(row, "2026-09-02")
        self.assertEqual(item["comparison"]["previous"]["date"], "2026-09-01")
        self.assertEqual(item["comparison"]["previous"]["value"], 4.79)
        self.assertEqual(item["comparison"]["current"]["date"], "2026-09-02")
        self.assertEqual(item["comparison"]["current"]["value"], 4.79)
        self.assertEqual(MODULE.treasury_comparison_issues([item], "2026-09-02"), ["US02Y", "US30Y"])

    def test_treasury_missing_previous_is_a_validation_issue(self):
        assets = [
            {
                "id": asset_id,
                "comparison": {
                    "kind": "official_daily",
                    "previous": None if asset_id == "US10Y" else {
                        "date": "2026-09-01", "value": 4.0
                    },
                    "current": {"date": "2026-09-02", "value": 4.1},
                },
            }
            for asset_id in MODULE.TREASURY_IDS
        ]
        self.assertEqual(
            MODULE.treasury_comparison_issues(assets, "2026-09-02"),
            ["US10Y"],
        )

    def test_fixed_comparison_rejects_stale_non_null_current_anchor(self):
        assets = [
            {
                "id": asset_id,
                "comparison": {
                    "previous": {"date": "2026-08-31", "value": 99},
                    "current": {
                        "date": "2026-09-01" if asset_id == "DXY" else "2026-09-02",
                        "value": 100,
                    },
                },
            }
            for asset_id in MODULE.FIXED_ANCHOR_IDS - {"GOLD"}
        ]
        self.assertEqual(
            MODULE.fixed_comparison_issues(assets, "2026-09-02"),
            ["DXY"],
        )

    def test_session_market_dates_must_match_target(self):
        rows = [
            {
                "id": item,
                "tradingDate": "2026-09-01" if item == "XLK" else "2026-09-02",
                "price": 100,
                "changePercent": 1,
                "status": "ok",
            }
            for item in MODULE.SESSION_MARKET_IDS
        ]
        self.assertEqual(
            MODULE.session_market_date_issues(rows, "2026-09-02"),
            ["XLK:2026-09-01"],
        )

    def test_generated_after_new_york_close(self):
        before = dt.datetime(2026, 8, 25, 19, 59, tzinfo=dt.timezone.utc)
        after = dt.datetime(2026, 8, 25, 20, 1, tzinfo=dt.timezone.utc)
        self.assertFalse(MODULE.generated_after_close(before, "2026-08-25"))
        self.assertTrue(MODULE.generated_after_close(after, "2026-08-25"))

    def test_candidate_failure_is_warning_not_packet_failure(self):
        anchor_time = dt.datetime(2026, 8, 25, 19, 55, tzinfo=dt.timezone.utc).timestamp()
        treasury_previous = dt.datetime(2026, 8, 24, 19, 30, tzinfo=dt.timezone.utc).timestamp()
        treasury_current = dt.datetime(2026, 8, 25, 19, 30, tzinfo=dt.timezone.utc).timestamp()
        markets = []
        for market_id in MODULE.REQUIRED_MARKETS:
            row = {
                "id": market_id,
                "tradingDate": "2026-08-25",
                "source": MODULE.EXPECTED_MACRO_SOURCES.get(market_id, "Yahoo Finance"),
                "price": 100.0,
                "changePercent": 1.0,
                "status": "ok",
            }
            if market_id in MODULE.FIXED_ANCHOR_IDS:
                row["points"] = [{"time": anchor_time, "value": 100.0}]
            elif market_id in {"US02Y", "US10Y", "US30Y"}:
                row["points"] = [
                    {"time": treasury_previous, "value": 4.0},
                    {"time": treasury_current, "value": 4.1},
                ]
            markets.append(row)
        breadth = [
            {"id": item, "advancers": 60, "decliners": 40, "advancePercent": 60}
            for item in MODULE.REQUIRED_BREADTH
        ]
        previous = {
            "tradingDate": "2026-08-22",
            "macroAssets": [
                {
                    "id": market_id,
                    "source": MODULE.EXPECTED_MACRO_SOURCES[market_id],
                    "comparison": {"current": {"date": "2026-08-22", "value": 99.0}},
                }
                for market_id in MODULE.FIXED_ANCHOR_IDS
            ],
        }

        def fake_fetch(url, attempts=3):
            if url == MODULE.MARKETS_URL:
                return markets
            if url == MODULE.BREADTH_URL:
                return breadth
            return self.yahoo_daily_payload([
                ("2026-08-24", 99.0),
                ("2026-08-25", 100.0),
            ])

        def fake_candidate(ticker, trading_date=None):
            return {
                "ticker": ticker,
                "tradingDate": "2026-08-25",
                "close": 101,
                "previousClose": 100,
                "changePercent": 1,
                "status": "incomplete" if ticker == "NVDA" else "ok",
                "priceDate": "2026-08-25", "previousCloseDate": "2026-08-24", "comparisonBasis": "yahoo_daily_history",
            }

        def fake_load(path, default):
            path = str(path)
            if path == "/tmp/test-previous-packet.json":
                return previous
            if path.endswith("btc-etf-flow.json"):
                return {"latest": {"date": "2026-08-25"}, "source": "Farside"}
            return default

        with (
            mock.patch.object(MODULE, "fetch_json", side_effect=fake_fetch),
            mock.patch.object(MODULE, "fetch_candidate", side_effect=fake_candidate),
            mock.patch.object(MODULE, "load_json", side_effect=fake_load),
            mock.patch.dict("os.environ", {"PREVIOUS_PACKET_PATH": "/tmp/test-previous-packet.json"}),
        ):
            packet = MODULE.build_packet(
                now=dt.datetime(2026, 8, 25, 22, 10, tzinfo=dt.timezone.utc)
            )
        self.assertTrue(packet["validation"]["complete"], packet["validation"]["criticalErrors"])
        self.assertNotIn("candidate_quote_failures:NVDA", packet["validation"]["criticalErrors"])
        self.assertIn("candidate_quote_failures:NVDA", packet["validation"]["warnings"])
        self.assertEqual(packet["validation"]["candidateQuoteFailures"], ["NVDA"])

    def test_fewer_than_five_candidate_quotes_is_critical(self):
        def quote(ticker, day="2026-09-02"):
            return {
                "ticker": ticker,
                "tradingDate": day,
                "priceDate": day, "previousCloseDate": "2026-09-01", "comparisonBasis": "yahoo_daily_history",
                "close": 101,
                "previousClose": 100,
                "changePercent": 1,
                "status": "ok",
            }

        self.assertEqual(
            MODULE.candidate_quote_issues(
                [quote(str(index)) for index in range(4)], "2026-09-02"
            ),
            ["insufficient_valid_candidate_quotes:4"],
        )
        candidates = [quote(str(index)) for index in range(5)]
        self.assertEqual(
            MODULE.candidate_quote_issues(candidates, "2026-09-02"), []
        )
        candidates[0]["tradingDate"] = "2026-09-01"
        self.assertEqual(
            MODULE.candidate_quote_issues(candidates, "2026-09-02"),
            ["insufficient_valid_candidate_quotes:4"],
        )

    def test_candidate_cache_requires_complete_same_date_packet(self):
        row = {
            "ticker": "NVDA",
            "tradingDate": "2026-09-02",
            "priceDate": "2026-09-02", "previousCloseDate": "2026-09-01", "comparisonBasis": "yahoo_daily_history",
            "close": 101,
            "previousClose": 100,
            "changePercent": 1,
            "status": "ok",
        }
        packet = {
            "tradingDate": "2026-09-02",
            "candidateStocks": [row],
            "validation": {"complete": True},
        }
        self.assertEqual(
            MODULE.same_date_cached_candidates(packet, "2026-09-02"),
            {"NVDA": row},
        )
        packet["validation"]["complete"] = False
        self.assertEqual(
            MODULE.same_date_cached_candidates(packet, "2026-09-02"), {}
        )



class BreadthRecoveryTests(unittest.TestCase):

    def test_candidate_null_range_bar_retries_explicit_session_window(self):
        stale = MarketBriefingPacketTests.yahoo_daily_payload([("2026-10-30", 100), ("2026-11-02", None)])
        fresh = MarketBriefingPacketTests.yahoo_daily_payload([("2026-10-30", 100), ("2026-11-02", 102)])
        with mock.patch.object(MODULE, "fetch_json", side_effect=[stale, fresh]) as fetch:
            row = MODULE.fetch_candidate("NVDA", "2026-11-02")
        self.assertEqual(row["close"], 102)
        self.assertEqual(row["previousClose"], 100)
        self.assertEqual(MODULE.candidate_validation_issues(row, "2026-11-02"), [])
        self.assertIn("query2.finance.yahoo.com", fetch.call_args_list[1].args[0])
        self.assertIn("period1=", fetch.call_args_list[1].args[0])

    def test_candidate_stale_range_never_changes_requested_session(self):
        stale = MarketBriefingPacketTests.yahoo_daily_payload([("2026-10-29", 98), ("2026-10-30", 100)])
        fresh = MarketBriefingPacketTests.yahoo_daily_payload([("2026-10-30", 100), ("2026-11-02", 101)])
        with mock.patch.object(MODULE, "fetch_json", side_effect=[stale, fresh]):
            row = MODULE.fetch_candidate("NVDA", "2026-11-02")
        self.assertEqual(row["tradingDate"], "2026-11-02")
        self.assertEqual(row["priceDate"], "2026-11-02")
        self.assertEqual(row["previousCloseDate"], "2026-10-30")

    def test_candidate_all_windows_missing_target_remains_invalid(self):
        stale = MarketBriefingPacketTests.yahoo_daily_payload([("2026-10-29", 98), ("2026-10-30", 100)])
        with mock.patch.object(MODULE, "fetch_json", return_value=stale) as fetch:
            row = MODULE.fetch_candidate("NVDA", "2026-11-02")
        self.assertEqual(fetch.call_count, 3)
        self.assertIsNone(row["close"])
        self.assertEqual(row["status"], "incomplete")
        self.assertFalse(MODULE.valid_candidate(row, "2026-11-02"))

    def test_candidate_accepts_only_short_regular_closing_auction_delay(self):
        payload = MarketBriefingPacketTests.yahoo_daily_payload([("2026-10-30", 100), ("2026-11-02", None)])
        end = int(dt.datetime.fromisoformat("2026-11-02T16:00:00-05:00").timestamp())
        meta = {"regularMarketTime": end, "regularMarketPrice": 102,
                "postMarketPrice": 999, "chartPreviousClose": 999,
                "currentTradingPeriod": {"regular": {"end": end}}}
        payload["chart"]["result"][0]["meta"] = meta
        for lag in (0, 1, 2, 5):
            meta["regularMarketTime"] = end + lag
            with mock.patch.object(MODULE, "fetch_json", return_value=payload):
                row = MODULE.fetch_candidate("NVDA", "2026-11-02")
            self.assertEqual(row["close"], 102)
            self.assertEqual(row["previousClose"], 100)
            self.assertEqual(row["priceSourceBasis"], "completed_regular_session_quote")
            self.assertTrue(MODULE.valid_candidate(row, "2026-11-02"))
        for lag in (-1, 6, 60, 86400):
            meta["regularMarketTime"] = end + lag
            with mock.patch.object(MODULE, "fetch_json", return_value=payload):
                row = MODULE.fetch_candidate("NVDA", "2026-11-02")
            self.assertIsNone(row["close"])
            self.assertFalse(MODULE.valid_candidate(row, "2026-11-02"))

    def test_candidate_null_latest_bar_never_relabels_prior_price(self):
        payload = MarketBriefingPacketTests.yahoo_daily_payload([("2026-10-12", 100), ("2026-10-13", None)])
        with mock.patch.object(MODULE, "fetch_json", return_value=payload):
            row = MODULE.fetch_candidate("NVDA")
        self.assertIsNone(row["close"])
        self.assertEqual(row["status"], "incomplete")
        end = int(dt.datetime.fromisoformat("2026-10-13T16:00:00-04:00").timestamp())
        payload["chart"]["result"][0]["meta"] = {"regularMarketTime": end, "regularMarketPrice": 102,
            "currentTradingPeriod": {"regular": {"end": end}}}
        with mock.patch.object(MODULE, "fetch_json", return_value=payload):
            row = MODULE.fetch_candidate("NVDA")
        self.assertEqual(row["close"], 102)
        self.assertEqual(row["previousClose"], 100)
        self.assertEqual(row["changePercent"], 2)
        self.assertEqual(MODULE.candidate_validation_issues(row, "2026-10-13"), [])

    def test_legacy_candidate_cache_without_price_provenance_is_rejected(self):
        row = {"ticker": "NVDA", "tradingDate": "2026-10-13", "close": 101, "previousClose": 100, "changePercent": 1, "status": "ok"}
        packet = {"tradingDate": "2026-10-13", "candidateStocks": [row], "validation": {"complete": True}}
        self.assertEqual(MODULE.same_date_cached_candidates(packet, "2026-10-13"), {})

    def test_target_requires_three_synchronized_completed_etfs(self):
        end = int(dt.datetime.fromisoformat("2026-10-13T16:00:00-04:00").timestamp())
        payload = {"symbols": [{"symbol": s, "points": [{"timestamp": end}]} for s in ("SPY.US", "QQQ.US", "DIA.US")]}
        now = dt.datetime.fromisoformat("2026-10-13T23:00:00+00:00")
        self.assertEqual(MODULE.closed_snapshot_target(payload, now), "2026-10-13")
        self.assertIsNone(MODULE.closed_snapshot_target(payload, now.replace(hour=19)))
        payload["symbols"][0]["points"][0]["timestamp"] -= 86400
        self.assertIsNone(MODULE.closed_snapshot_target(payload, now))

    def test_missing_or_duplicate_holding_is_rejected(self):
        now = dt.datetime(2026, 10, 9, 0, tzinfo=dt.timezone.utc)
        for rows in ([{"s": "NYSE:A", "d": [1]}],
                     [{"s": "NYSE:A", "d": [1]}, {"s": "NASDAQ:A", "d": [1]}]):
            with self.assertRaises(ValueError):
                MODULE.scan_spy_breadth({"data": rows}, ["A", "B"], "2026-10-08", "2026-10-07", now)

    def test_complete_holdings_proxy_keeps_full_denominator_and_identity(self):
        now = dt.datetime(2026, 10, 9, 0, tzinfo=dt.timezone.utc)
        row = MODULE.scan_spy_breadth({"data": [
            {"s": "NYSE:A", "d": [1]}, {"s": "NASDAQ:B", "d": [-1]},
            {"s": "NYSE:C", "d": [0]}]}, ["A", "B", "C"], "2026-10-08", "2026-10-07", now)
        self.assertEqual(row["observed"], 3)
        self.assertEqual(row["advancePercent"], 50)
        self.assertEqual(row["universeBasis"], "SPY_holdings_proxy")

    def test_recovery_after_next_open_is_rejected_before_any_fetch(self):
        with mock.patch.object(MODULE, "urlopen") as fetch:
            with self.assertRaises(ValueError):
                MODULE.recover_sp500_breadth("2026-10-08", dt.datetime(2026, 10, 9, 14, tzinfo=dt.timezone.utc))
            fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()



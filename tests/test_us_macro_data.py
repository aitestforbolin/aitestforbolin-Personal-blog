# 用途：离线验证 scripts/update_us_macro_data.py 的口径换算、衍生计算、修正追踪与反覆盖保护。
import datetime as dt
import unittest

from scripts import update_us_macro_data as macro


class UsMacroDataTests(unittest.TestCase):
    def test_format_value_handles_scale_sign_unit_and_negative_zero(self):
        self.assertEqual(
            macro.format_value(165.0, {"precision": 1, "scale": 0.1, "unit": "万人", "signed": True}),
            "+16.5 万人",
        )
        self.assertEqual(
            macro.format_value(-0.0001, {"precision": 1, "unit": "%", "signed": True}),
            "0.0%",
        )
        self.assertEqual(
            macro.format_value(55.8, {"precision": 1, "unit": "", "signed": False}),
            "55.8",
        )

    def test_transform_series_supports_lin_chg_pch_and_pc1(self):
        series = [
            ("2025-10-01", 100.0),
            ("2026-09-01", 102.0),
            ("2026-10-01", 105.0),
        ]
        self.assertEqual(macro.transform_series(series, "lin")[0], ("2026-10-01", 105.0))
        self.assertEqual(macro.transform_series(series, "chg")[0], ("2026-10-01", 3.0))
        pch = macro.transform_series(series, "pch")
        self.assertEqual(pch[0][0], "2026-10-01")
        self.assertAlmostEqual(pch[0][1], ((105.0 - 102.0) / 102.0) * 100.0, places=6)
        pc1 = macro.transform_series(series, "pc1")
        self.assertEqual(pc1, [("2026-10-01", 5.0)])

    def test_next_sync_at_handles_dual_hours_and_skips_weekends(self):
        schedule = {"utcHours": [15, 22], "utcMinute": 32, "utcWeekdays": [1, 2, 3, 4, 5]}
        friday_evening = dt.datetime(2026, 12, 25, 22, 33, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(macro.next_sync_at(friday_evening, schedule), "2026-12-28T15:32:00Z")
        monday_afternoon = dt.datetime(2026, 12, 28, 15, 33, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(macro.next_sync_at(monday_afternoon, schedule), "2026-12-28T22:32:00Z")

    def test_build_snapshot_handles_subtract_divide_ism_and_revision(self):
        config = {
            "schedule": {"label": "工作日23:32 / 次日06:32", "utcHours": [15, 22], "utcMinute": 32, "utcWeekdays": [1, 2, 3, 4, 5]},
            "groups": [
                {
                    "id": "growth",
                    "title": "增长",
                    "metrics": [
                        {
                            "id": "retail-control",
                            "title": "零售销售控制组",
                            "seriesId": "RSXFS",
                            "subtract": ["RSMVPD"],
                            "readings": [{"id": "mom", "label": "季调环比", "units": "pch", "unit": "%", "precision": 1, "signed": True}],
                        },
                        {
                            "id": "jolts",
                            "title": "职位空缺",
                            "seriesId": "JTSJOL",
                            "readings": [{"id": "vu-ratio", "label": "空缺/失业比", "units": "lin", "unit": "个", "divideBy": "UNEMPLOY", "precision": 2, "signed": False}],
                        },
                        {
                            "id": "ism-services-pmi",
                            "title": "ISM 服务业 PMI",
                            "source": "ISM",
                            "seriesId": "ISM_SVC_PMI",
                            "ismKey": "pmi",
                            "readings": [{"id": "level", "label": "总指数", "units": "lin", "unit": "", "precision": 1, "signed": False}],
                        },
                    ],
                }
            ],
        }
        fred_pool = {
            "RSXFS": [("2026-09-01", 120.0), ("2026-10-01", 122.0), ("2026-11-01", 125.0)],
            "RSMVPD": [("2026-09-01", 20.0), ("2026-10-01", 20.0), ("2026-11-01", 20.0)],
            "JTSJOL": [("2026-10-01", 7700.0)],
            "UNEMPLOY": [("2026-10-01", 7000.0)],
        }
        ism_seed = {"pmi": {"2026-10-01": 54.5, "2026-11-01": 55.8}, "new_orders": {}, "prices": {}}
        checked_at = dt.datetime(2026, 12, 25, 22, 33, 0, tzinfo=dt.timezone.utc)

        ism_meta = {"updatedAt": "2026-12-24", "nextUpdateAt": "2027-01-06"}
        snap = macro.build_snapshot(config, None, ism_seed, fred_pool, {}, checked_at, ism_meta=ism_meta)
        self.assertEqual(snap["status"], "healthy")
        self.assertEqual(snap["successfulReadings"], 3)
        metric_by_id = {m["id"]: m for m in snap["groups"][0]["metrics"]}
        metrics = {mid: m["readings"][0] for mid, m in metric_by_id.items()}
        self.assertEqual(metrics["retail-control"]["actual"], "+2.9%")
        self.assertEqual(metrics["jolts"]["actual"], "1.10 个")
        self.assertEqual(metrics["ism-services-pmi"]["actual"], "55.8")
        self.assertEqual(metric_by_id["ism-services-pmi"]["manualMeta"], ism_meta)
        self.assertNotIn("manualMeta", metric_by_id["retail-control"])

        # Partial failure: when FRED fails while ISM retains cached history, FRED readings stay stale and snapshot is partial
        empty_ism = {"pmi": {}, "new_orders": {}, "prices": {}}
        partial = macro.build_snapshot(config, snap, empty_ism, {}, {"RSXFS": "timeout"}, checked_at + dt.timedelta(hours=7))
        self.assertEqual(partial["status"], "partial")
        self.assertEqual(partial["groups"][0]["metrics"][0]["readings"][0]["status"], "stale")
        self.assertEqual(partial["groups"][0]["metrics"][0]["readings"][0]["actual"], "+2.9%")

        # Anti-overwrite protection: if 0 readings succeed (FRED-only config), preserve previous usable snapshot as stale
        fred_only_config = {
            **config,
            "groups": [{**config["groups"][0], "metrics": config["groups"][0]["metrics"][:2]}],
        }
        fred_snap = macro.build_snapshot(fred_only_config, None, empty_ism, fred_pool, {}, checked_at)
        preserved = macro.build_snapshot(fred_only_config, fred_snap, empty_ism, {}, {"RSXFS": "timeout"}, checked_at + dt.timedelta(hours=7))
        self.assertEqual(preserved["status"], "stale")
        self.assertEqual(preserved["error"], "all_sources_failed")
        self.assertEqual(preserved["groups"][0]["metrics"][0]["readings"][0]["actual"], "+2.9%")


if __name__ == "__main__":
    unittest.main()

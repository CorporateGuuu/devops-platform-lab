"""Check the SLO dashboard targets and namespace isolation offline."""

import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class DashboardTest(unittest.TestCase):
    def test_slo_stats_use_instant_scoped_queries_and_unique_ids(self):
        dashboard = json.loads((ROOT / "deploy/helm/platform-service/files/grafana-dashboard.json").read_text())
        self.assertEqual(dashboard["uid"], "__DASHBOARD_UID__")
        panels = dashboard["panels"]
        self.assertEqual(len({panel["id"] for panel in panels}), len(panels))
        stats = [p for p in panels if p["id"] in (11, 12, 13, 14)]
        self.assertEqual(len(stats), 4)
        expected = {"platform_service:slo_availability:ratio30d", "platform_service:slo_availability_objective:ratio",
                    "platform_service:slo_error_budget_remaining:ratio30d", "platform_service:slo_release_gate:ready"}
        for panel in stats:
            target = panel["targets"][0]
            self.assertTrue(target["instant"])
            self.assertFalse(target["range"])
            self.assertIn('service="__SERVICE__",namespace="__NAMESPACE__"', target["expr"])
            expected.remove(target["expr"].split("{", 1)[0])
            self.assertEqual(panel["fieldConfig"]["defaults"]["noValue"], "No signal")
        self.assertFalse(expected)
        burn = next(p for p in panels if p["id"] == 15)
        self.assertEqual({t["legendFormat"] for t in burn["targets"]}, {"5m", "30m", "1h", "6h"})
        for target in burn["targets"]:
            self.assertIn('service="__SERVICE__",namespace="__NAMESPACE__"', target["expr"])


if __name__ == "__main__":
    unittest.main()

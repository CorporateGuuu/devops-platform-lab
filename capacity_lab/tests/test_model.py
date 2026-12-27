import copy
import unittest

from capacity_lab.model import (cpu_millicores, memory_mib, reservation_plan, hpa_snapshot,
                                within_bounds, settled_minimum, scaled)


def fixture(replicas=2, utilization=10, allowed=0):
    hpa = {"spec": {"minReplicas": 2, "maxReplicas": 4},
           "status": {"currentReplicas": replicas, "desiredReplicas": replicas,
                      "conditions": [{"type": "ScalingActive", "status": "True"}],
                      "currentMetrics": [{"type": "Resource", "resource": {
                          "name": "cpu", "current": {"averageUtilization": utilization}}}]}}
    deployment = {"status": {"replicas": replicas, "readyReplicas": replicas}}
    budget = {"metadata": {"generation": 1}, "status": {"observedGeneration": 1,
              "currentHealthy": replicas, "disruptionsAllowed": allowed}}
    return hpa, deployment, budget


class ModelTest(unittest.TestCase):
    def test_cpu_units(self):
        self.assertEqual(cpu_millicores("2"), 2000)
        self.assertEqual(cpu_millicores("100m"), 100)
        for val in ("-1m", "0.1", "01", "100Mi", False, None):
            with self.assertRaises(ValueError):
                cpu_millicores(val)

    def test_memory_units(self):
        self.assertEqual(memory_mib("2Gi"), 2048)
        self.assertEqual(memory_mib("256Mi"), 256)
        for val in ("2m", "1.5Gi", "-1Mi", None, "256"):
            with self.assertRaises(ValueError):
                memory_mib(val)

    def test_reservation_totals(self):
        p = reservation_plan(2, 4, "100m", "256Mi", "500m", "512Mi")
        self.assertEqual(p["minimum"]["cpuRequestMillicores"], 200)
        self.assertEqual(p["maximum"]["cpuRequestMillicores"], 400)
        self.assertEqual(p["minimum"]["memoryRequestMiB"], 512)
        self.assertEqual(p["maximum"]["memoryRequestMiB"], 1024)
        self.assertEqual(p["incrementalRequest"], {"cpuMillicores": 200, "memoryMiB": 512})
        self.assertEqual(p["maximum"]["cpuLimitMillicores"], 2000)

    def test_invalid_resource_plan(self):
        for args in [(4, 2, "100m", "256Mi", "500m", "512Mi"),
                     (0, 4, "100m", "256Mi", "500m", "512Mi"),
                     (True, 4, "100m", "256Mi", "500m", "512Mi"),
                     (2, 4, "600m", "256Mi", "500m", "512Mi"),
                     (2, 4, "100m", "1Gi", "500m", "512Mi"),
                     (2, 4, "0m", "256Mi", "500m", "512Mi")]:
            with self.assertRaises(ValueError):
                reservation_plan(*args)

    def test_idle_and_recovery(self):
        x = hpa_snapshot(*fixture())
        self.assertTrue(settled_minimum(x, 40))
        self.assertTrue(within_bounds(x))
        self.assertFalse(scaled(x))

    def test_scale_out_verified(self):
        x = hpa_snapshot(*fixture(3, 60, 1))
        self.assertTrue(scaled(x))
        self.assertFalse(settled_minimum(x, 40))

    def test_no_metric_fails_closed(self):
        h, d, p = fixture()
        del h["status"]["currentMetrics"]
        x = hpa_snapshot(h, d, p)
        self.assertIsNone(x["cpuUtilizationPercent"])
        self.assertFalse(settled_minimum(x, 40))
        self.assertFalse(scaled(x))

    def test_duplicate_metric_fails_closed(self):
        h, d, p = fixture()
        h["status"]["currentMetrics"] *= 2
        self.assertFalse(hpa_snapshot(h, d, p)["metricsActive"])

    def test_unknown_or_bad_metric(self):
        for value in (None, "10", -1, True):
            x = hpa_snapshot(*fixture(utilization=value))
            self.assertFalse(x["metricsActive"])
        h, d, p = fixture()
        h["status"]["conditions"][0]["status"] = "False"
        self.assertFalse(hpa_snapshot(h, d, p)["metricsActive"])

    def test_unready_replica(self):
        h, d, p = fixture(3, 60, 1)
        d["status"]["readyReplicas"] = 2
        self.assertFalse(scaled(hpa_snapshot(h, d, p)))

    def test_stale_pdb(self):
        h, d, p = fixture()
        p["metadata"]["generation"] = 2
        self.assertFalse(settled_minimum(hpa_snapshot(h, d, p), 40))

    def test_missing_pdb_count(self):
        h, d, p = fixture(3, 60, 1)
        del p["status"]["disruptionsAllowed"]
        self.assertFalse(scaled(hpa_snapshot(h, d, p)))

    def test_outside_bounds(self):
        x = hpa_snapshot(*fixture(5, 90, 3))
        self.assertFalse(within_bounds(x))
        self.assertFalse(scaled(x))

    def test_not_recovered_if_still_busy(self):
        self.assertFalse(settled_minimum(hpa_snapshot(*fixture(utilization=60)), 40))

    def test_invalid_bounds(self):
        h, d, p = fixture()
        h["spec"]["maxReplicas"] = 1
        with self.assertRaises(ValueError):
            hpa_snapshot(h, d, p)


if __name__ == "__main__":
    unittest.main()

"""Real read-only scans and bounded operator-owned characterization; never target code execution."""
from dataclasses import FrozenInstanceError, replace
import hashlib
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(sys.argv.pop(1)).resolve()
ATHENA = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 else None
sys.path.insert(0, str(ROOT / "python"))
sys.path.insert(0, str(ROOT.parent / "CodeJudge/src"))
from hardware_palace import HardwareSnapshot, Measurements, ResourceGraphQuery, NativeProvider, CodeJudgeHardwareContext, attach_to_report
from hardware_palace.contracts import inventory_hash
from hardware_palace.schema import validate as validate_schema


def run(*args, expected=0):
    result = subprocess.run([str(BINARY), *map(str, args), "--json"], capture_output=True, text=True, timeout=15)
    if result.returncode != expected:
        raise AssertionError(f"CLI expected {expected}, received {result.returncode}: {result.stderr[-1000:]} {result.stdout[-1000:]}")
    return json.loads(result.stdout)


class HardwareIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = HardwareSnapshot.from_dict(run("scan", "--fixture", "single-socket-smt"))
        cls.actual = HardwareSnapshot.from_dict(run("scan"))
        cls.schema = json.loads((ROOT / "schemas/hardware-snapshot.schema.json").read_text())

    def test_native_scan_and_schema(self):
        validate_schema(self.actual.data, self.schema)
        self.assertFalse(self.actual.data["synthetic"])
        self.assertEqual(self.actual.data["os"], {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}.get(platform.system(), "unknown"))
        self.assertNotIn('"observed_at":"pending"', self.actual._encoded)

    @unittest.skipUnless(platform.system() == "Darwin", "macOS read-only sysctl cross-check only")
    def test_current_machine_against_os_tools(self):
        host = next(n for n in self.actual.data["nodes"] if n["kind"] == "host")
        ram = next(n for n in self.actual.data["nodes"] if n["kind"] == "ram_pool")
        verified = 0
        for key, observation in (("hw.logicalcpu", host["attributes"]["logical_processor_count"]), ("hw.physicalcpu", host["attributes"]["physical_core_count"]), ("hw.memsize", ram["attributes"]["capacity"])):
            result = subprocess.run(["/usr/sbin/sysctl", "-n", key], capture_output=True, text=True, timeout=3)
            if result.returncode == 0 and observation["value"] is not None:
                self.assertEqual(observation["value"], int(result.stdout.strip()))
                verified += 1
        if not verified:
            self.skipTest("sysctl reference tool denied by current sandbox; no guessed cross-check")

    def test_all_synthetic_scenarios(self):
        for scenario in ("single-socket-smt", "multi-numa", "discrete-gpu", "integrated-gpu", "restricted-vm", "no-gpu", "unavailable-counters"):
            with self.subTest(scenario=scenario):
                snapshot = HardwareSnapshot.from_dict(run("scan", "--fixture", scenario))
                validate_schema(snapshot.data, self.schema)
                self.assertTrue(snapshot.data["synthetic"])
                for node in snapshot.data["nodes"]:
                    for observation in node["attributes"].values():
                        self.assertIn(observation["status"], {"synthetic", "unavailable"})

    def test_portable_fingerprint_and_snapshot_immutability(self):
        data = self.fixture.data
        self.assertEqual(inventory_hash(data), data["inventory_hash"])
        data["os"] = "mutated copy"
        self.assertNotEqual(self.fixture.data["os"], data["os"])
        with self.assertRaises(FrozenInstanceError):
            self.fixture._encoded = "bad"
        other = run("scan", "--fixture", "restricted-vm")  # includes a floating quota; cross-language IEEE-754 encoding
        HardwareSnapshot.from_dict(other)

    def test_invalid_graphs_and_units(self):
        for mutation in ("duplicate", "dangling", "unit", "cycle", "missing", "hash"):
            data = self.fixture.data
            if mutation == "duplicate": data["nodes"].append(data["nodes"][0])
            elif mutation == "dangling": data["edges"][0]["destination"] = "missing"
            elif mutation == "unit": next(n for n in data["nodes"] if n["kind"] == "ram_pool")["attributes"]["capacity"]["unit"] = "invalid"
            elif mutation == "cycle":
                data["edges"].append({**data["edges"][0], "id": "cycle", "source": "cpu.logical.0", "destination": "host", "relation": "contains"})
            elif mutation == "missing": next(n for n in data["nodes"] if n["kind"] == "ram_pool")["attributes"]["bandwidth"]["reason"] = None
            else: data["inventory_hash"] = "0"*64
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                HardwareSnapshot.from_dict(data)

    def test_shared_cache_query(self):
        graph = ResourceGraphQuery(self.fixture)
        groups = graph.cache_sharers("cpu.logical.0")
        self.assertEqual(len(groups), 2)
        self.assertEqual(next(g for g in groups if g["cache_id"] == "cache.l2.0")["logical_processors"], [f"cpu.logical.{i}" for i in range(4)])

    def test_shared_and_discrete_memory(self):
        for scenario, expected in (("integrated-gpu", "ram_pool"), ("discrete-gpu", "gpu_memory_pool")):
            snapshot = HardwareSnapshot.from_dict(run("scan", "--fixture", scenario))
            self.assertEqual(ResourceGraphQuery(snapshot).accessible_memory("gpu.0")[0]["kind"], expected)

    def test_guest_host_separation(self):
        snapshot = HardwareSnapshot.from_dict(run("scan", "--fixture", "restricted-vm"))
        graph = ResourceGraphQuery(snapshot)
        self.assertIsNone(graph.cache_sharers("cpu.logical.0"))
        self.assertIsNone(graph.inspect("host")["attributes"]["physical_core_count"]["value"])
        self.assertEqual(graph.environment_limits()[0]["attributes"]["memory_limit_bytes"]["value"], 536870912)

    def test_svg_shared_resources_unknowns_and_privacy(self):
        for scenario in ("single-socket-smt", "restricted-vm"):
            result = subprocess.run([str(BINARY), "map", "--fixture", scenario, "--format", "svg"], capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0)
            svg = ET.fromstring(result.stdout)
            nodes = [n for n in svg.iter() if "data-resource-id" in n.attrib]
            ids = [n.attrib["data-resource-id"] for n in nodes]
            self.assertEqual(len(ids), len(set(ids)))
            if scenario == "single-socket-smt": self.assertEqual(ids.count("cache.l2.0"), 1)
            else: self.assertTrue("PHYSICAL_HOST_DETAILS_UNAVAILABLE" in result.stdout, "guest physical-host limitation missing")
            self.assertIn("SYNTHETIC", result.stdout)
            self.assertTrue("unknown" in result.stdout, "unknown fields not displayed")
            self.assertNotIn("/Users/", result.stdout)

    def test_map_html_and_view_adapter(self):
        result = subprocess.run([str(BINARY), "map", "--fixture", "integrated-gpu", "--format", "html"], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0)
        self.assertIn("Scroll to pan", result.stdout)
        self.assertNotIn("https://", result.stdout)
        adapter = run("map", "--fixture", "integrated-gpu", "--format", "adapter")
        self.assertTrue(adapter["read_only"])
        self.assertEqual(adapter["telemetry_layer"], [])

    def test_separate_bounded_telemetry(self):
        result = run("sample", "--duration-seconds", ".06", "--interval-seconds", ".02")
        Measurements.from_dict(result)
        self.assertGreaterEqual(len(result["samples"]), 1)
        self.assertLessEqual(len(result["samples"]), 6)
        for sample in result["samples"]:
            for metric in sample["metrics"].values():
                self.assertIn(metric["status"], {"measured", "unavailable"})
                self.assertTrue(metric["scope"])

    def test_unavailable_fixture_counters(self):
        result = run("sample", "--fixture", "unavailable-counters")
        value = Measurements.from_dict(result).data["samples"][0]["metrics"]["cpu_utilization"]
        self.assertIsNone(value["value"])
        self.assertTrue(value["reason"])

    def test_bounded_characterization_no_fixed_timing_assertion(self):
        result = run("characterize", "--budget-seconds", ".09", "--max-bytes", "65536", "--trials", "3")
        Measurements.from_dict(result)
        self.assertEqual(result["max_allocation_bytes"], 65536)
        self.assertEqual(len(result["metrics"]), 4)
        for metric in result["metrics"]:
            if "raw_observations" in metric:
                self.assertLessEqual(len(metric["raw_observations"]), 3)
                if metric["status"] == "measured":
                    self.assertIsInstance(metric["median"], (float, int))
                    self.assertEqual(metric["sample_count"], len(metric["raw_observations"]))
        unsupported = run("characterize", "--fixture", "integrated-gpu", expected=4)
        self.assertEqual(unsupported["status"], "unsupported")

    def test_budget_rejection(self):
        for args in (("sample", "--duration-seconds", "60"), ("sample", "--duration-seconds", ".02", "--interval-seconds", "1"), ("characterize", "--max-bytes", "1000000000")):
            self.assertIn("error", run(*args, expected=2))

    def test_cancel_sampling_cleanly(self):
        if os.name != "posix": self.skipTest("POSIX SIGINT integration")
        process = subprocess.Popen([str(BINARY), "sample", "--duration-seconds", "5", "--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        # Wait for the command to reach bounded sampling rather than interrupting inventory initialization.
        time.sleep(.5)
        process.send_signal(signal.SIGINT)
        out, err = process.communicate(timeout=5)
        self.assertEqual(process.returncode, 4, err)
        self.assertEqual(json.loads(out)["status"], "cancelled")

    def test_saved_snapshot_inspect_compare(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "snapshot.json"
            p.write_text(self.fixture._encoded)
            value = run("inspect", "cpu.logical.0", "--snapshot", p, "--query", "cache-sharers")
            self.assertEqual(len(value["value"]), 2)
            self.assertTrue(run("compare", p, p)["same_inventory"])

    def test_native_provider_is_explicit(self):
        snapshot = NativeProvider(str(BINARY)).snapshot()
        self.assertFalse(snapshot.data["synthetic"])
        with self.assertRaises(ValueError): NativeProvider("athena-hardware").snapshot()

    @unittest.skipUnless(ATHENA, "standalone package: ATHENA CLI not supplied")
    def test_athena_command_bypasses_gateway_configuration(self):
        result = subprocess.run([str(ATHENA), "hardware", "scan", "--fixture", "single-socket-smt", "--json"],
            env={"PATH": os.environ.get("PATH", ""), "ATHENA_CONFIG": "/nonexistent/hardware-test-config.json"}, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        HardwareSnapshot.from_dict(json.loads(result.stdout))

    def test_codejudge_context_preserves_verdicts_and_big_o(self):
        try:
            from codejudge import AnalysisRequest, SourceUnit, analyze
            from codejudge.reporting import report_dict
        except ImportError: self.skipTest("CodeJudge not present in standalone checkout")
        text = "def f(n: int):\n for i in range(n):\n  pass\n"
        report = analyze(AnalysisRequest(SourceUnit("fixture.py", "python", hashlib.sha256(text.encode()).hexdigest(), "utf-8", text)))
        context = CodeJudgeHardwareContext(self.actual)
        measurements = Measurements.from_dict(run("sample", "--duration-seconds", ".04", "--interval-seconds", ".02"))
        if measurements.data.get("inventory_hash") == self.actual.data["inventory_hash"]:
            context = CodeJudgeHardwareContext(self.actual, measurements)
        attached = attach_to_report(report, context)
        self.assertEqual(attached.status, report.status)
        self.assertEqual(attached.findings, report.findings)
        self.assertEqual(attached.complexity_claims, report.complexity_claims)
        self.assertEqual(attached.test_results, report.test_results)
        data = report_dict(attached)
        self.assertIn(["hardware_snapshot_id", self.actual.snapshot_id], data["environment"])
        validate_schema(context.to_dict(report), json.loads((ROOT / "schemas/codejudge-context.schema.json").read_text()))

    def test_codejudge_cli_optional_bridge(self):
        if not (ROOT.parent / "CodeJudge/src/codejudge").exists(): self.skipTest("CodeJudge not present")
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "snapshot.json"
            p.write_text(self.fixture._encoded)
            environment = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": os.pathsep.join([str(ROOT / "python"), str(ROOT.parent / "CodeJudge/src")])}
            result = subprocess.run([sys.executable, "-m", "codejudge", "analyze", str(ROOT.parent / "CodeJudge/examples/linear.py"), "--hardware-snapshot", str(p), "--format", "json"], env=environment, capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout[-1000:])
            self.assertIn(["hardware_snapshot_id", self.fixture.snapshot_id], json.loads(result.stdout)["environment"])

    def test_measurements_must_match_environment_and_cannot_fake_fixture_measurements(self):
        sample = Measurements.from_dict(run("sample", "--fixture", "unavailable-counters"))
        with self.assertRaises(ValueError): CodeJudgeHardwareContext(self.actual, sample).to_dict()
        data = sample.data
        metric = data["samples"][0]["metrics"]["cpu_utilization"]
        metric.update(value=1, reason=None, status="measured")
        with self.assertRaises(ValueError): Measurements.from_dict(data)


if __name__ == "__main__":
    unittest.main(verbosity=1)

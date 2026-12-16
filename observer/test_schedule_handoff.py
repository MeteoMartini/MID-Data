"""Deterministic fence, standby artifact and exact workflow contract tests."""
from pathlib import Path
import copy
import tempfile
import unittest

from schedule_handoff import BASE, LEGACY, NONTERMINAL, STANDBY, READY, decide, recheck
from ruc_observer_execution_status import classify
from ruc_observer_artifact_bundle import read_artifact, bundle
from test_ruc_observer_artifact_bundle import artifact, TIME

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40


class HandoffTests(unittest.TestCase):
    def reader(self, states=None, running=None, drift=False, malformed=False):
        states = states or {wid: "disabled_manually" for wid in LEGACY}
        calls = []
        def read(url):
            calls.append(url)
            rest = url.removeprefix(BASE)
            wid = int(rest.split("/")[0])
            self.assertIn(wid, LEGACY)
            if "/runs?" in rest:
                state = rest.split("status=", 1)[1].split("&", 1)[0]
                self.assertIn(state, NONTERMINAL)
                row = {"id": 99, "workflow_id": wid, "status": state}
                if malformed:
                    return {"total_count": 1, "workflow_runs": []}
                if running == (wid, state):
                    return {"total_count": 1, "workflow_runs": [row]}
                return {"total_count": 0, "workflow_runs": []}
            return {"id": wid, "path": LEGACY[wid], "url": url,
                    "state": "active" if drift and calls.count(url) > 1 else states[wid]}
        return read, calls

    def test_manual_qualification_does_not_depend_on_legacy_availability(self):
        def forbidden(_):
            self.fail("manual qualification may not query the legacy scheduler")
        self.assertEqual(decide("workflow_dispatch", forbidden)["state"], "manual-qualification")
        with self.assertRaises(ValueError):
            decide("pull_request", forbidden)

    def test_any_active_legacy_keeps_both_effective_schedules_standby(self):
        for wid in LEGACY:
            states = {w: "disabled_manually" for w in LEGACY}
            states[wid] = "active"
            read, calls = self.reader(states)
            value = decide("schedule", read)
            self.assertEqual(value["state"], STANDBY)
            self.assertIs(value["ready"], False)
            self.assertEqual(len(calls), 2)

    def test_both_pinned_disabled_workflows_and_all_drained_inventories(self):
        read, calls = self.reader()
        q={"schema":"mid.data.observer-handoff-qualification.v1","dataSha":SHA,"publicationAuthorized":False}
        value = decide("schedule", read,sha=SHA,qualify_original=lambda get,sha:q)
        self.assertEqual(value["qualification"],q)
        self.assertEqual(value["state"], READY)
        self.assertIs(value["ready"], True)
        self.assertEqual(len(calls), 2 * (2 * len(LEGACY) + len(LEGACY) * len(NONTERMINAL)))

    def test_every_nonterminal_legacy_state_fences_measurement(self):
        for wid in LEGACY:
            for state in NONTERMINAL:
                with self.subTest(wid=wid, state=state):
                    read, _ = self.reader(running=(wid, state))
                    self.assertIs(decide("schedule", read)["ready"], False)

    def test_invalid_identity_unknown_state_drift_unavailable_and_incomplete_inventory_hold(self):
        read, _ = self.reader()
        def invalid(url):
            value = read(url)
            return dict(value, path="foreign.yml")
        with self.assertRaises(ValueError):
            decide("schedule", invalid)
        unknown = {wid: "disabled_inactivity" for wid in LEGACY}
        with self.assertRaises(ValueError):
            decide("schedule", self.reader(unknown)[0])
        with self.assertRaises(ValueError):
            decide("schedule", self.reader(drift=True)[0])
        with self.assertRaises(ValueError):
            decide("schedule", self.reader(malformed=True)[0])
        with self.assertRaises(OSError):
            decide("schedule", lambda _: (_ for _ in ()).throw(OSError("transport")))

    def test_legacy_disabled_does_not_authorize_unqualified_native_runs(self):
        read,_=self.reader()
        with self.assertRaisesRegex(ValueError,"missing exact"):
            decide("schedule",read,sha=SHA,qualify_original=lambda *_: (_ for _ in ()).throw(ValueError("missing exact qualification")))

    def test_final_fence_detects_state_drift_after_initial_qualification(self):
        q={"schema":"mid.data.observer-handoff-qualification.v1","dataSha":SHA,"publicationAuthorized":False,
           "productionSloAuthorized":False,
           **{k:{"runId":i+1,"runAttempt":1,"jobIds":[i+100],"artifacts":[{"id":i+200,"digest":"sha256:"+"a"*64,"name":k}]}
              for i,k in enumerate(("manualObserver","manualArchive","dynamicFull","dynamicFast"))}}
        read,_=self.reader()
        decision=decide("schedule",read,sha=SHA,qualify_original=lambda *_:q)
        receipt={**decision,"schema":"mid.data.ruc.observer-handoff.v1","repository":"MeteoMartini/MID-Data",
                 "workflowSha":SHA,"runId":42,"runAttempt":1,"publicationAuthorized":False,"productionSloAuthorized":False}
        def with_head(reader):
            return lambda url: {"name":"main","protected":True,"commit":{"sha":SHA}} if url.endswith("/branches/main") else reader(url)
        recheck("schedule",receipt,with_head(self.reader()[0]),sha=SHA,run_id=42,attempt=1,qualify_original=lambda *_:q)
        active={w:"disabled_manually" for w in LEGACY};active[next(iter(LEGACY))]="active"
        with self.assertRaisesRegex(ValueError,"changed immediately"):
            recheck("schedule",receipt,with_head(self.reader(active)[0]),sha=SHA,run_id=42,attempt=1,qualify_original=lambda *_:q)
        with self.assertRaisesRegex(ValueError,"identity drift"):
            recheck("schedule",dict(receipt,runAttempt=2),with_head(self.reader()[0]),sha=SHA,run_id=42,attempt=1,qualify_original=lambda *_:q)
        with self.assertRaisesRegex(ValueError,"changed immediately"):
            recheck("schedule",receipt,with_head(self.reader(running=(next(iter(LEGACY)),"queued"))[0]),sha=SHA,run_id=42,attempt=1,qualify_original=lambda *_:q)

    def test_recheck_rebinds_every_original_job_attempt_artifact_and_digest(self):
        keys=("manualObserver","manualArchive","dynamicFull","dynamicFast")
        q={"schema":"mid.data.observer-handoff-qualification.v1","dataSha":SHA,
           "publicationAuthorized":False,"productionSloAuthorized":False,
           **{k:{"runId":i+100,"runAttempt":1,"jobIds":[i+200],
                 "artifacts":[{"id":i+300,"digest":"sha256:"+"b"*64,"name":k}]}
              for i,k in enumerate(keys)}}
        read,_=self.reader()
        decision=decide("schedule",read,sha=SHA,qualify_original=lambda *_:copy.deepcopy(q))
        receipt={**decision,"schema":"mid.data.ruc.observer-handoff.v1","repository":"MeteoMartini/MID-Data",
                 "workflowSha":SHA,"runId":42,"runAttempt":1,
                 "publicationAuthorized":False,"productionSloAuthorized":False}
        def go(evidence, fresh):
            read,_=self.reader()
            get=lambda url: {"name":"main","protected":True,"commit":{"sha":SHA}} if url.endswith("/branches/main") else read(url)
            recheck("schedule",evidence,get,sha=SHA,run_id=42,attempt=1,qualify_original=fresh)
        go(receipt,lambda *_:copy.deepcopy(q))
        for lane in keys:
            for field,value in (("runId",999),("runAttempt",2),("jobIds",[999]),("artifacts",[])):
                with self.subTest(lane=lane,field=field):
                    tampered=copy.deepcopy(receipt);tampered["qualification"][lane][field]=value
                    with self.assertRaisesRegex(ValueError,"evidence drift"):
                        go(tampered,lambda *_:q)
            for field,value in (("id",999),("digest","sha256:"+"c"*64),("name","foreign")):
                tampered=copy.deepcopy(receipt)
                tampered["qualification"][lane]["artifacts"][0][field]=value
                with self.assertRaisesRegex(ValueError,"evidence drift"):
                    go(tampered,lambda *_:q)
        replaced=copy.deepcopy(q);replaced["dynamicFull"]["runAttempt"]=2
        with self.assertRaisesRegex(ValueError,"evidence drift"):
            go(receipt,lambda *_:replaced)
        with self.assertRaisesRegex(ValueError,"expired"):
            go(receipt,lambda *_:(_ for _ in ()).throw(ValueError("expired original")))
        with self.assertRaisesRegex(ValueError,"identity drift"):
            go(dict(receipt,productionSloAuthorized=True),lambda *_:q)

    def test_standby_not_a_measurement_and_not_lineage_drift(self):
        values = dict(event_id=42, attempt=1, lineage_ready="true",
                      checkout_sha=SHA, main_sha=SHA, workflow_sha=SHA,
                      schedule_handoff_state=STANDBY)
        status = classify(**values)
        self.assertEqual(status["result"], "schedule-handoff-standby")
        self.assertTrue(status["lineageReady"])
        self.assertFalse(status["directoryObserved"])
        self.assertFalse(status["productionSloAuthorized"])
        with tempfile.TemporaryDirectory() as tmp:
            p = artifact(tmp, with_directory=False, with_readback=False,
                         edits={"result": "schedule-handoff-standby"})
            self.assertEqual(read_artifact(p)["kind"], "schedule-handoff-standby")
            report, directory, readbacks = bundle([p], TIME)
            self.assertEqual((directory, readbacks), ([], []))
            self.assertEqual(report["unverifiedDataLineageOrUnmeasuredRuns"], 1)
            p = artifact(tmp, edits={"result": "schedule-handoff-standby"})
            with self.assertRaises(ValueError):
                read_artifact(p)
            rogue = Path(tmp)/"rogue.jsonl"
            rogue.write_text("bad")
            with self.assertRaises(ValueError):
                classify(**values, directory=rogue)

    def test_workflows_gate_actual_measurement_and_archive_not_just_status(self):
        filenames = ("mid-ruc-availability-observer.yml", "mid-ruc-observer-evidence-archive.yml")
        expected = (
            ("Original read-only observer regression and issuer checks",
             "DWD directory availability without downloading GRIB data",
             "Observe authoritative public Data Pages and MID Worker separately"),
            ("Original archive adversarial tests",
             "Authenticate native MID-Data original observation artifacts",
             "Compute interval-censored observations (never production SLO)",
             "Archive native provenance and reports (never rewrite historical MID records)"),
        )
        for filename, names in zip(filenames, expected):
            wt = (ROOT/".github/workflows"/filename).read_text()
            for name in names:
                block = wt.split("- name: " + name + "\n", 1)[1].split("\n      - ", 1)[0]
                self.assertIn("steps.lineage.outputs.schedule_ready == 'true'", block)
            self.assertGreaterEqual(wt.count("python3 observer/schedule_handoff.py --recheck"),2)
            self.assertIn("actions: read", wt)
            self.assertIn("observer-schedule-handoff-${{ github.run_id }}-${{ github.run_attempt }}", wt)
            self.assertNotIn(": write", wt)
            self.assertEqual(wt.count("  schedule:"), 1)


if __name__ == "__main__":
    unittest.main()

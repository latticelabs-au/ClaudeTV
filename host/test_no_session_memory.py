#!/usr/bin/env python3
"""The no-5h-limit verdict must outlive the login that proved it."""
import json, os, tempfile, time, unittest
import claude_usage_server as cus

RESET = int(time.time()) + 3 * 86400
ISO = cus._codex_iso(RESET)

def doc(status="ok", usage=None, last=None):
    a = {"number": 1, "alias": "solo", "email": "solo@example.test", "active": True,
         "usageStatus": status, "usage": usage}
    if last: a["lastGoodUsage"] = last
    return {"schemaVersion": cus.CSWAP_SCHEMA, "accounts": [a]}

WEEK = {"sevenDay": {"pct": 87.0, "resetsAt": ISO}}
BOTH = dict(WEEK, fiveHour={"pct": 6.0, "resetsAt": ISO})
OLD = {"sevenDay": {"pct": 11.0, "resetsAt": "2026-01-02T00:00:00+00:00"},
       "fiveHour": {"pct": 6.0, "resetsAt": "2026-01-01T00:00:00+00:00"}}

def headers(**extra):
    h = {cus._UNIFIED + "status": "allowed", cus._UNIFIED + "7d-utilization": "0.88",
         cus._UNIFIED + "7d-reset": str(RESET)}
    h.update({cus._UNIFIED + k.replace("_", "-"): v for k, v in extra.items()})
    return h

class NoSessionMemory(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup)
        saved = (cus.NO_SESSION_PATH, cus._no_session, dict(cus._tok), cus.CONFIG.get("CLAUDE_TOKENS"))
        def restore():
            cus.NO_SESSION_PATH, cus._no_session = saved[:2]
            cus._tok.clear(); cus._tok.update(saved[2])
            if saved[3] is None: cus.CONFIG.pop("CLAUDE_TOKENS", None)
            else: cus.CONFIG["CLAUDE_TOKENS"] = saved[3]
        self.addCleanup(restore)
        cus.NO_SESSION_PATH = os.path.join(self.dir.name, "no_session.json")
        cus._no_session = None; cus._tok.clear()
        tok = os.path.join(self.dir.name, "t")
        with open(tok, "w", encoding="utf-8") as f: f.write("sk-ant-" + "oat01-" + "x" * 94)
        cus.CONFIG["CLAUDE_TOKENS"] = "1=" + tok

    def read(self, d, h=None, seat=True):
        recs = cus.remember_no_session(cus.cswap_accounts_from_json(d))
        if not seat: return recs[0]
        cus._tok.clear()
        return cus.apply_token_seats(recs, time.time(), prober=lambda *a: (200, h or headers(), ""))[0]

    def restart(self): cus._no_session = None

    def test_week_still_reads_through_the_token_after_the_login_dies(self):
        self.read(doc(usage=WEEK)); self.restart()
        r = self.read(doc("relogin_required", last=OLD))
        self.assertEqual((r["u"]["w"], r["u"].get("nos"), r["stale"], r["auth"]), (88, 1, False, "ok"))

    def test_an_account_never_seen_without_a_limit_stays_incomplete(self):
        r = self.read(doc("relogin_required", last=OLD))
        self.assertTrue(r["stale"]); self.assertNotIn("nos", r["u"])

    def test_cswap_reading_the_token_itself_is_complete(self):
        self.read(doc(usage=WEEK), seat=False); self.restart()
        r = self.read(doc(usage=dict(WEEK, source="headers")), seat=False)
        self.assertEqual((r["u"]["w"], r["u"].get("nos"), r["stale"]), (87, 1, False))

    def test_a_new_5h_limit_ends_the_verdict(self):
        self.read(doc(usage=WEEK), seat=False)
        self.read(doc(usage=BOTH), seat=False); self.restart()
        self.assertEqual(cus._load_no_session(), set())
        self.read(doc(usage=WEEK), seat=False)
        r = self.read(doc("relogin_required", last=OLD), headers(**{"5h_utilization": "0.5", "5h_reset": str(RESET)}))
        self.assertEqual(r["u"]["s"], 50); self.assertNotIn("nos", r["u"])
        self.assertEqual(cus._load_no_session(), set())

    def test_a_held_old_5h_number_does_not_end_it(self):
        self.read(doc(usage=WEEK), seat=False)
        self.read(doc("relogin_required", last=OLD), seat=False)
        self.assertEqual(cus._load_no_session(), {"solo@example.test"})

    def test_shared_email_is_not_remembered(self):
        d = doc(usage=WEEK); d["accounts"].append(dict(d["accounts"][0], number=2, alias="twin"))
        cus.remember_no_session(cus.cswap_accounts_from_json(d))
        self.assertEqual(cus._load_no_session(), set())

    def test_a_broken_state_file_is_ignored(self):
        with open(cus.NO_SESSION_PATH, "w", encoding="utf-8") as f: f.write("{nope")
        self.assertEqual(cus._load_no_session(), set())

if __name__ == "__main__": unittest.main()

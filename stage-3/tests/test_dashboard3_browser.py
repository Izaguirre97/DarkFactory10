"""Dashboard cross tests of stage 3 in a headless browser: the stage-2 page on a state that holds
requires and via, and on a state imported from a stage-2 document (verification/stage-3/cross.md,
area interface). They skip when no Chrome is installed."""
from __future__ import annotations

import json
import os
import unittest

import kit
from kit import OPS, ok, post, request, reset, world, FEED
from kit2 import advisory2, scan2
from kit3 import release3, req
import test_dashboard_browser as tdb
from test_dashboard_browser import CHROME, VISIBLE

HERE = os.path.dirname(os.path.abspath(__file__))


@unittest.skipIf(CHROME is None, "no Chrome on this machine")
class TestDashboard3(tdb.TestDashboardBrowser):
    def test_dashboard_shows_the_fleet(self):     # the stage-2 case runs in its own file
        pass

    def open_and_check(self):
        b = self.b
        b.open(f"http://{kit.HOST}:{kit.PORT}/dashboard")
        self.type_and_click(OPS)
        self.assertTrue(b.wait(f"{VISIBLE}('summary-risk')"), "summary not shown after open")
        self.assertTrue(b.wait("JSON.stringify((function(){var o={};['summary-day','summary-open-exposures','summary-overdue','summary-exploited-open','summary-risk'].forEach(function(id){var e=document.querySelector('[data-testid=\"'+id+'\"]');o[id]=e?e.textContent.trim():null;});return o;})())===" + json.dumps(json.dumps(self.want_summary(), separators=(',', ':')))), self.shown_summary())
        for eco in ("", "wren", "heron", "plain"):
            self.choose(eco)
            self.assertTrue(self.rows_settle(self.want_rows(eco or None)), eco)

    def test_dashboard_new_elements(self):
        """S-2.36 S-2.38 S-2.40 S-3.1 S-3.11 S-3.31: the page shows the fleet when releases carry requires and exposures carry via, and after a stage-2 import"""
        deps = [(f"d{i:02d}", "t1", 1 + i % 5, [0, 1, 2, 3, 4, 5, 6]) for i in range(12)]
        reset(world(teams=["t1"], deployments=deps))
        release3("wren", "libz", "1.0.0", 0)
        release3("wren", "api", "1.0.0", 0, [req("libz", None, "2.0.0")])
        release3("wren", "worker", "1.0.0", 0, [req("libz"), req("api")])
        release3(None, "zlib", "1.0.0", 0, [req("ghost")])
        for i, (d, *_r) in enumerate(deps):
            items = [("wren", "libz", "1.0.0"), (None, "zlib", "1.0.0")]
            if i % 2:
                items += [("wren", "api", "1.0.0")]
            if i % 3 == 0:
                items += [("wren", "worker", "1.0.0")]
            scan2(d, items, 0)
        advisory2("W1", "wren", "libz", [(None, None)], 95, 0)
        advisory2("Z1", None, "zlib", [(None, None)], 40, 0)
        ok(post("/advisories/W1/exploited", {"day": 2}, FEED), 200)
        self.open_and_check()
        with open(os.path.join(HERE, "stage2_export.json")) as f:
            fx = json.load(f)
        self.assertEqual(request("POST", "/_test/import", raw=fx["export_raw"].encode()).status, 204)
        self.open_and_check()


if __name__ == "__main__":
    unittest.main()

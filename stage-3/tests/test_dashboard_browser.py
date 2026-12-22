"""Dashboard tests of stage 2 in a headless browser (S-2.36 to S-2.42), crossing the dashboard with the
stage-1 areas versions, exposures and risk and summary: the page shows what GET /summary and GET /exposures
answer. They skip when no Chrome is installed."""
from __future__ import annotations

import json
import unittest

import kit
from kit import FEED, OPS, SCANNER, exposures, get, ok, post, reset, world
from kit2 import advisory2, release2, scan2
from cdp import Browser, find_chrome

CHROME = find_chrome()
VISIBLE = """(function(id){var e=document.querySelector('[data-testid="'+id+'"]');if(!e)return false;
var s=getComputedStyle(e);if(s.display==='none'||s.visibility==='hidden'||e.getClientRects().length===0)return false;
for(var p=e;p;p=p.parentElement){var t=getComputedStyle(p);if(t.display==='none'||t.visibility==='hidden'||t.opacity==='0')return false;}
return true;})"""
ANY_FLEET = """(function(){var n=document.querySelectorAll('[data-testid^="summary-"],[data-testid^="exposure-"]');
var V=%s;for(var i=0;i<n.length;i++){if(V(n[i].getAttribute('data-testid')))return n[i].getAttribute('data-testid');}return null;})()""" % VISIBLE
ROWS = """(function(){var c=document.querySelector('[data-testid="exposures"]');if(!c)return null;
return Array.from(c.children).map(function(r){var id=r.getAttribute('data-testid');function t(s){var e=document.querySelector('[data-testid="'+id+s+'"]');return e?e.textContent.trim():null;}
return [id,t('-package'),t('-version'),t('-due'),t('-state')];});})()"""


def js(s):
    return json.dumps(s)


def state_of(e):
    return "exploited" if e["exploited"] else "overdue" if e["overdue"] else "open"


@unittest.skipIf(CHROME is None, "no Chrome on this machine")
class TestDashboardBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = Browser(CHROME)

    @classmethod
    def tearDownClass(cls):
        cls.b.close()

    def build(self):
        deps = [(f"d{i:02d}", "t1" if i % 2 else "t2", 1 + i % 5, [0, 1, 2, 3, 4, 5, 6]) for i in range(30)]
        reset(world(teams=["t1", "t2"], deployments=deps))
        release2("heron", "libz", "1.0", 0)
        release2("heron", "libz", "2.0", 0)
        release2("crane", "libz", "1.0", 0)
        release2("wren", "app", "1.0.0-rc.1", 0)
        release("libz", "1.0.0", 0)
        for i, (d, *_rest) in enumerate(deps):
            items = [("heron", "libz", "1.0.0" if i % 3 else "1.0"), ("crane", "libz", "1.00"), (None, "libz", "1.0.0")]
            if i % 4 == 0:
                items.append(("wren", "app", "1.0.0-rc.1+b"))
            scan2(d, items, 0)
        advisory2("H1", "heron", "libz", [(None, "2.0")], 95, 0)
        advisory2("H2", "heron", "libz", [("0.5", None)], 30, 0)
        advisory2("C1", "crane", "libz", [(None, None)], 75, 0)
        advisory2("W1", "wren", "app", [(None, "1.0.0")], 50, 0)
        ok(post("/advisories/C1/exploited", {"day": 3}, FEED), 200)
        release("other", "1.0.0", 9)   # day 9: H1 (fix_by 7) is overdue

    def type_and_click(self, token, button="dashboard-open"):
        self.b.eval(f"""(function(){{var e=document.querySelector('[data-testid="dashboard-token"]');
            var set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;set.call(e,{js(token)});
            e.dispatchEvent(new Event('input',{{bubbles:true}}));e.dispatchEvent(new Event('change',{{bubbles:true}}));
            document.querySelector('[data-testid="{button}"]').click();return true;}})()""")

    def choose(self, eco):
        self.b.eval(f"""(function(){{var e=document.querySelector('[data-testid="exposures-ecosystem"]');
            var set=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set;set.call(e,{js(eco)});
            e.dispatchEvent(new Event('input',{{bubbles:true}}));e.dispatchEvent(new Event('change',{{bubbles:true}}));return true;}})()""")

    def want_rows(self, eco=None):
        a = ok(get("/exposures?limit=50" + (f"&ecosystem={eco}" if eco else "")), 200)["exposures"]
        return [[f"exposure-{e['deployment_id']}/{e['advisory_id']}", f"{e['ecosystem']} {e['package']}", e["version"],
                 str(e["fix_by"]), state_of(e)] for e in a]

    def want_summary(self):
        s = ok(get("/summary"), 200)
        return {"summary-day": str(s["day"]), "summary-open-exposures": str(s["open_exposures"]), "summary-overdue": str(s["overdue"]),
                "summary-exploited-open": str(s["exploited_open"]), "summary-risk": str(s["risk"])}

    def shown_summary(self):
        return self.b.eval("""(function(){var o={};['summary-day','summary-open-exposures','summary-overdue','summary-exploited-open',
            'summary-risk'].forEach(function(id){var e=document.querySelector('[data-testid="'+id+'"]');o[id]=e?e.textContent.trim():null;});
            return o;})()""")

    def rows_settle(self, want):
        return self.b.wait(f"JSON.stringify({ROWS})==={js(json.dumps(want, separators=(',', ':')))}", timeout=8)

    def test_dashboard_shows_the_fleet(self):
        """S-2.36 S-2.37 S-2.38 S-2.39 S-2.40 S-2.41 S-2.42; S-1.61 S-1.63 S-1.64 S-1.73 S-2.11 on the page"""
        self.build()
        url = f"http://{kit.HOST}:{kit.PORT}"
        b = self.b
        b.open(url.rstrip("/") + "/dashboard")
        for id_ in ("dashboard-token", "dashboard-open", "dashboard-refresh", "exposures-ecosystem"):
            self.assertTrue(b.eval(f"!!document.querySelector('[data-testid=\"{id_}\"]')"), id_)
        self.assertIsNone(b.eval(ANY_FLEET), "fleet visible before open")
        opts = b.eval("""Array.from(document.querySelector('[data-testid="exposures-ecosystem"]').options).map(function(o){return o.value;})""")
        self.assertEqual(sorted(opts), sorted(["", "plain", "wren", "heron", "crane"]))
        self.assertEqual(b.eval("document.querySelector('[data-testid=\"exposures-ecosystem\"]').tagName"), "SELECT")
        # a token that is not the ops token
        for bad in (FEED, "nope"):
            self.type_and_click(bad)
            self.assertTrue(b.wait(f"{VISIBLE}('dashboard-error')"), f"no error for {bad}")
            self.assertTrue(b.eval("document.querySelector('[data-testid=\"dashboard-error\"]').textContent.trim().length>0"))
            self.assertIsNone(b.eval(ANY_FLEET), f"fleet visible with {bad}")
        # the ops token
        self.type_and_click(OPS)
        self.assertTrue(b.wait(f"{VISIBLE}('summary-risk')"), "summary not shown after open")
        self.assertFalse(b.eval(f"{VISIBLE}('dashboard-error')"), "error still visible after open")
        self.assertTrue(b.wait(f"JSON.stringify({js('x')}) && " + "JSON.stringify((function(){var o={};['summary-day','summary-open-exposures','summary-overdue','summary-exploited-open','summary-risk'].forEach(function(id){var e=document.querySelector('[data-testid=\"'+id+'\"]');o[id]=e?e.textContent.trim():null;});return o;})())===" + js(json.dumps(self.want_summary(), separators=(',', ':')))), self.shown_summary())
        want = self.want_rows()
        self.assertEqual(len(want), 50)
        self.assertTrue(self.rows_settle(want), (b.eval(ROWS) or [])[:3])
        states = {r[4] for r in want}
        self.assertEqual(states, {"exploited", "overdue", "open"})
        # the filter
        for eco in ("heron", "wren", "crane", "plain", ""):
            self.choose(eco)
            w = self.want_rows(eco or None)
            self.assertTrue(self.rows_settle(w), (eco, (b.eval(ROWS) or [])[:3]))
        self.choose("wren")
        self.assertTrue(self.rows_settle(self.want_rows("wren")))
        # refresh keeps the token and the filter
        scan2("d00", [("heron", "libz", "2.0")], 9)
        scan2("d01", [("crane", "libz", "1.0")], 10)
        b.eval("document.querySelector('[data-testid=\"dashboard-refresh\"]').click()")
        self.assertTrue(b.wait("JSON.stringify((function(){var o={};['summary-day','summary-open-exposures','summary-overdue','summary-exploited-open','summary-risk'].forEach(function(id){var e=document.querySelector('[data-testid=\"'+id+'\"]');o[id]=e?e.textContent.trim():null;});return o;})())===" + js(json.dumps(self.want_summary(), separators=(',', ':')))), self.shown_summary())
        self.assertTrue(self.rows_settle(self.want_rows("wren")), (b.eval(ROWS) or [])[:3])
        self.assertEqual(b.eval("document.querySelector('[data-testid=\"exposures-ecosystem\"]').value"), "wren")
        self.choose("")
        self.assertTrue(self.rows_settle(self.want_rows()))
        # a wrong token after a good open hides the fleet
        self.type_and_click("nope")
        self.assertTrue(b.wait(f"{VISIBLE}('dashboard-error')"))
        self.assertTrue(b.wait(f"{ANY_FLEET}===null"), b.eval(ANY_FLEET))


def release(pkg, ver, day):
    return ok(post("/releases", {"package": pkg, "version": ver, "day": day}, FEED), 201)


if __name__ == "__main__":
    unittest.main()

import unittest
from sync import build, read, ROOT, BASE, LIMITS
from health import transition, probe, audit_upstreams, mass_loss, frozen_guard, check_dependencies, compare_selected, maintenance_snapshot, compare_upstream_dependencies
import hashlib
import copy

def site(id="one", **kwargs):
    return dict(id=id, name=id, status="active", type=1, api="https://example.com/" + id,
                categories=["series"], primary_for=[], dependency_id=None, upstream="test fixture",
                authorization="synthetic test evidence", authorization_reviewed=True,
                security_reviewed=True, compatibility_reviewed=True, approved=True,
                playback_verified=True, score=90, **{}) | kwargs

class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.policy = read("config/policy.json")
        self.deps = {"dependencies": []}
    def build(self, *sites):
        return build({"sites": list(sites)}, self.policy, self.deps)
    def test_limits(self):
        self.assertEqual(sum(LIMITS.values()), 26)
    def test_committed_outputs(self):
        for path, data in build(read("config/registry.json"), self.policy, read("config/dependencies.json"), read("reports/health.json").get("sites", {})).items():
            self.assertEqual(read(path), data, path)
    def test_empty(self):
        result = self.build()
        self.assertEqual(len(result), 6)
        self.assertTrue(all(not x["sites"] for x in result.values()))
    def test_preview_isolation(self):
        r = self.build(site(status="pending_playback", approved=False, playback_verified=False))
        self.assertEqual(len(r["preview.json"]["sites"]), 1)
        self.assertFalse(r["tvbox.json"]["sites"])
    def test_review_required(self):
        for field in ["authorization_reviewed", "security_reviewed", "compatibility_reviewed", "approved", "playback_verified"]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.build(site(**{field: False}))
    def test_reject_duplicate(self):
        with self.assertRaises(ValueError):
            self.build(site(), site())
        with self.assertRaises(ValueError):
            self.build(site(), site("two", api="https://example.com/one"))
    def test_primary(self):
        r = self.build(site("one", score=80, primary_for=["series"]), site("two", score=99))
        self.assertEqual([x["key"] for x in r["sources/series.json"]["sites"]], ["one", "two"])
    def test_multiple_primaries(self):
        with self.assertRaises(ValueError):
            self.build(site("one", primary_for=["series"]), site("two", primary_for=["series"]))
    def test_capacity(self):
        with self.assertRaises(ValueError):
            self.build(*(site(str(i)) for i in range(9)))
    def test_isolated(self):
        self.assertFalse(self.build(site(status="isolated"))["tvbox.json"]["sites"])
    def test_multicategory(self):
        r = self.build(site(categories=["series", "movies"]))
        self.assertEqual(len(r["tvbox.json"]["sites"]), 1)
        self.assertEqual(len(r["sources/movies.json"]["sites"]), 1)
    def test_reject_unsafe(self):
        for changes in [{"api": "http://example.com"}, {"api": "https://user:pass@example.com"}, {"api": "https://example.com/?token=x"}, {"type": 3}, {"dependency_id": "jar"}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.build(site(**changes))
    def test_dependency_gate(self):
        with self.assertRaises(ValueError):
            build({"sites": []}, self.policy, {"dependencies": [{}]})
    def test_policy_change(self):
        with self.assertRaises(ValueError):
            build({"sites": []}, {**self.policy,"categories":{"short":99}}, self.deps)
    def test_trial_preview_only(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        r = build(registry, self.policy, deps)
        trials = [s for s in registry["sites"] if s["status"] in {"trial", "trial_verified"}]
        self.assertTrue(set(s["id"] for s in trials) <= {e["key"] for e in r["preview.json"]["sites"]})
        self.assertFalse(set(s["id"] for s in trials) & {e["key"] for e in r["tvbox.json"]["sites"]})
    def test_trial_approval_forbidden(self):
        with self.assertRaises(ValueError):
            self.build(site(status="trial"))
    def test_verified_trial_requires_matching_feedback(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        trials = [s for s in registry["sites"] if s["status"] == "trial_verified"]
        self.assertTrue(trials)
        s = dict(trials[0])
        for feedback in ({}, {**s["playback_feedback"], "upstream_ref": "wrong"},
                         {**s["playback_feedback"], "result": "fail"}):
            with self.subTest(feedback=feedback), self.assertRaises(ValueError):
                build({"sites": [{**s, "playback_feedback": feedback}]}, self.policy, deps)
    def test_verified_trial_not_formally_approved(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        s = next(s for s in registry["sites"] if s["status"] == "trial_verified")
        with self.assertRaises(ValueError):
            build({"sites": [{**s, "approved": True}]}, self.policy, deps)
    def test_user_failed_trial_excluded(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        result = build(registry, self.policy, deps)
        keys = {e["key"] for cfg in result.values() for e in cfg["sites"]}
        failed = [s for s in registry["sites"] if s.get("isolation_reason") == "user_reported_playback_failure"]
        self.assertTrue(failed)
        for s in failed:
            self.assertNotIn(s["id"], keys)
            self.assertFalse(s.get("health_managed"))
            self.assertTrue(s.get("reenable_requires_user_retest"))
    def test_verified_trial_prioritized(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        s = next(s for s in registry["sites"] if s["status"] == "trial_verified")
        new = {**s, "id": "fresh", "status": "trial", "playback_verified": False,
               "api": "https://example.com/new", "type": 1, "dependency_id": None, "trial_primary_for": [],
               "trial_entry": {"key":"fresh","name":s["name"],"type":1,"api":"https://example.com/new"}}
        result = build({"sites":[new,s]}, self.policy, deps)
        self.assertEqual([x["key"] for x in result["preview.json"]["sites"]], [s["id"],"fresh"])
    def test_preview_capacity_per_category(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        trials = [s for s in registry["sites"] if s["status"] in {"trial", "trial_verified"}]
        for category, limit in LIMITS.items():
            subset = [s for s in trials if category in s["categories"]]
            self.assertLessEqual(len(subset), limit)
            example = {"status":"trial","type":1,"dependency_id":None,"approved":False,
                       "playback_verified":False,"categories":[category],"name":"Fixture"}
            extra = [{**example, "id":f"fixture{i}", "api":f"https://example.com/{i}",
                      "trial_entry":{"key":f"fixture{i}","name":"Fixture","type":1,"api":f"https://example.com/{i}"}}
                     for i in range(limit + 1)]
            with self.subTest(category=category), self.assertRaisesRegex(ValueError, "Preview category limit exceeded"):
                build({"sites":extra}, self.policy, deps)
    def test_preview_policy_fixed(self):
        with self.assertRaises(ValueError):
            build({"sites":[]}, {**self.policy, "preview_category_limits":{"short":99}}, self.deps)
    def test_manual_isolation_cannot_be_reenabled_implicitly(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        s = next(s for s in registry["sites"] if s.get("reenable_requires_user_retest"))
        with self.assertRaisesRegex(ValueError, "Manual playback isolation"):
            build({"sites":[{**s, "status":"trial"}]}, self.policy, deps)
        with self.assertRaisesRegex(ValueError, "Manual playback isolation"):
            build({"sites":[{**s, "health_managed":True}]}, self.policy, deps)
    def test_playback_summary_matches_registry(self):
        registry = read("config/registry.json")
        summary = read("reports/health.json")["manual_playback"]
        feedback = {s["id"]:s["playback_feedback"]["result"] for s in registry["sites"] if "playback_feedback" in s}
        self.assertEqual(summary["tested"], len(feedback))
        self.assertEqual(summary["passed"], list(feedback.values()).count("ok"))
        self.assertEqual(summary["failed"], list(feedback.values()).count("fail"))
        self.assertEqual({k:v["result"] for k,v in summary["results"].items()}, feedback)
    def test_trial_ext_origin_only(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        original = next(s for s in registry["sites"] if s["id"] == "changzhang")
        # Synthetic fixture only; the real failed site must remain isolated.
        s = {**original, "status":"trial", "playback_verified":False, "reenable_requires_user_retest":False}
        s["release_ref"] = next(d["url"].split("/")[5] for d in deps["trial_dependencies"] if d["id"] == "qist-spider")
        result = build({"sites":[s]}, self.policy, deps)
        self.assertEqual(result["preview.json"]["sites"][0]["ext"], s["trial_entry"]["ext"])
        for bad in ["http://example.com", "https://example.com/path", "https://u:p@example.com", "https://example.com/?x=1", {"url":"https://example.com"}]:
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "Invalid trial ext"):
                build({"sites":[{**s, "trial_entry":{**s["trial_entry"],"ext":bad}}]}, self.policy, deps)
    def test_trial_pins_and_order(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        result = build(registry, self.policy, deps)
        pinned = {c:s["id"] for s in registry["sites"] for c in s.get("trial_primary_for", [])}
        self.assertEqual(set(pinned), set(LIMITS))
        expected = list(dict.fromkeys(pinned[c] for c in LIMITS))
        self.assertEqual([s["key"] for s in result["preview.json"]["sites"][:len(expected)]], expected)
    def test_trial_pin_rejects_unverified_and_duplicate(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        chosen = next(s for s in registry["sites"] if s.get("trial_primary_for"))
        c = chosen["trial_primary_for"][0]
        backup = next(s for s in registry["sites"] if s["status"] == "trial_verified"
                      and s["id"] != chosen["id"] and c in s["categories"])
        with self.assertRaisesRegex(ValueError, "Multiple trial primaries"):
            build({"sites":[chosen,{**backup,"trial_primary_for":[c]}]}, self.policy, deps)
        with self.assertRaisesRegex(ValueError, "Trial primary must be verified"):
            build({"sites":[{**chosen,"status":"trial","playback_verified":False}]}, self.policy, deps)
    def test_trial_primary_fallback(self):
        registry = read("config/registry.json")
        deps = read("config/dependencies.json")
        chosen = next(s for s in registry["sites"] if s.get("trial_primary_for"))
        c = chosen["trial_primary_for"][0]
        backup = next(s for s in registry["sites"] if s["status"] == "trial_verified"
                      and s["id"] != chosen["id"] and c in s["categories"])
        standby = {**backup,"trial_primary_for":[]}
        failed = {**chosen,"status":"isolated","playback_verified":False}
        result = build({"sites":[failed,standby]}, self.policy, deps)
        self.assertEqual([s["key"] for s in result["preview.json"]["sites"]], [standby["id"]])
    def test_wallpaper(self):
        self.assertTrue((ROOT/"assets/wallpaper.png").is_file())

class MaintenanceTests(unittest.TestCase):
    def test_failure_and_recovery(self):
        s = site()
        r = {}
        for i in range(1, 4):
            r = transition(s, r, "fail", f"2026-01-0{i}")
        self.assertEqual(s["status"], "isolated")
        r = transition(s, r, "ok", "2026-01-04")
        self.assertEqual(s["status"], "isolated")
        r = transition(s, r, "ok", "2026-01-05")
        self.assertEqual(s["status"], "active")
    def test_repeat_same_day(self):
        s = site()
        r = {}
        for i in range(4):
            r = transition(s, r, "fail", "2026-01-01")
        self.assertEqual(s["status"], "active")
        self.assertEqual(r["failure_days"], 1)
    def test_unknown(self):
        s = site()
        r = transition(s, {}, "fail", "2026-01-01")
        r = transition(s, r, "unknown", "2026-01-02")
        r = transition(s, r, "fail", "2026-01-03")
        self.assertEqual(s["status"], "active")
        self.assertEqual(r["failure_days"], 1)
    def test_manual_isolation(self):
        s = site(status="isolated")
        r = transition(s, {}, "ok", "2026-01-01")
        transition(s, r, "ok", "2026-01-02")
        self.assertEqual(s["status"], "isolated")
    def test_probe(self):
        def fake(url):
            if "ac=detail" in url:
                return "ok", {"list":[{"vod_id":1}]}
            if "ac=videolist" in url:
                return "ok", {"list":[{"vod_id":1}]}
            return "ok", {"class":[{"type_id":1}]}
        self.assertEqual(probe(site(), fake), "ok")
        self.assertEqual(probe(site(), lambda url: ("ok", {})), "fail")
        self.assertEqual(probe(site(), lambda url: ("unknown", None)), "unknown")
    def test_audit_no_import(self):
        config = {"upstreams":[{"id":"a", "audit_url":"https://raw.githubusercontent.com/a/b/main/x.json"}]}
        r = audit_upstreams(config, getter=lambda url: ("ok", {"sites":[{"type":3, "api":"secret"}],"spider":"unknown"}))
        self.assertEqual(r["a"]["types"], {"3":1})
        self.assertNotIn("secret", str(r))
    def test_audit_host_gate(self):
        with self.assertRaises(ValueError):
            audit_upstreams({"upstreams":[{"id":"a","audit_url":"https://example.com/x"}]})
    def test_bulk_loss_guard(self):
        before = {'sites':[site('one'),site('two')]}
        after = {'sites':[site('one',status='isolated'),site('two')]}
        self.assertTrue(mass_loss(before, after))
        self.assertFalse(mass_loss(before, before))
        self.assertFalse(mass_loss({'sites':[]}, before))
    def test_frozen_roster(self):
        registry, policy = read("config/registry.json"), read("config/policy.json")
        frozen_guard(registry, policy)
        with self.assertRaisesRegex(ValueError, "Unexpected new"):
            frozen_guard({"sites":registry["sites"]+[site("unapproved_new")]}, policy)
    def test_dependency_hash(self):
        data = b"fixture"
        dep = {"id":"fixture","url":"https://raw.githubusercontent.com/qist/tvbox/"+"a"*40+"/jar/spider.jar",
               "git_blob":hashlib.sha1(b"blob 7\x00"+data).hexdigest(),"size":len(data)}
        good = check_dependencies({"trial_dependencies":[dep]}, lambda url:("ok",data))
        self.assertEqual(good["fixture"]["status"], "integrity_ok")
        self.assertFalse(good["fixture"]["executed"])
        bad = check_dependencies({"trial_dependencies":[dep]}, lambda url:("ok",b"changed"))
        self.assertEqual(bad["fixture"]["status"], "integrity_mismatch")
    def test_frozen_snapshot_no_mutation(self):
        registry, policy, deps, upstreams = (read(p) for p in
            ("config/registry.json","config/policy.json","config/dependencies.json","config/upstreams.json"))
        before = copy.deepcopy((registry,policy,deps))
        r = maintenance_snapshot(registry,policy,deps,upstreams,{}, "full",
                                 dep_getter=lambda url:("unknown",None),
                                 json_getter=lambda url:("unknown",None))
        self.assertEqual((registry,policy,deps), before)
        self.assertEqual(len(r["trial_health"]),sum(s["status"]=="trial_verified" for s in registry["sites"]))
        self.assertEqual(r["maintenance"]["status"],"review_required")
        self.assertEqual(r["maintenance"]["playback_test"],"not_performed")
    def test_upstream_diff_metadata_only(self):
        registry, upstreams = read("config/registry.json"),read("config/upstreams.json")
        result = compare_selected(registry,upstreams,lambda url:("ok",{"sites":[{"key":"量子","type":1,"api":"https://example.com/changed"}]}))
        self.assertEqual(result["liangzi"]["status"],"changed_upstream")
        self.assertIn("api", result["liangzi"]["changed_fields"])
        self.assertNotIn("example.com",str(result))
    def test_upstream_dependency_change_no_repin(self):
        deps = read("config/dependencies.json")
        before = copy.deepcopy(deps)
        seen = []
        def fixture(url):
            seen.append(url)
            return "ok", b"changed"
        result = compare_upstream_dependencies(deps, fixture)
        self.assertEqual(deps,before)
        self.assertTrue(all("/master/" in url for url in seen))
        self.assertTrue(all(x["status"] == "changed_upstream" and not x["executed"] for x in result.values()))
    def test_watch_fallback(self):
        result = build({"sites":[site("main", status="watch", primary_for=["series"]),site("backup")]}, read("config/policy.json"),read("config/dependencies.json"))
        self.assertEqual(result["sources/series.json"]["sites"][0]["key"], "backup")


    def test_follow_upstream_holds_on_unavailable(self):
        from follow_upstream import plan
        registry, policy, deps = (read(p) for p in
            ("config/registry.json","config/policy.json","config/dependencies.json"))
        before = copy.deepcopy((registry, policy, deps))
        with self.assertRaises(ValueError):
            plan(registry, policy, deps, json_getter=lambda url: ("unknown", None))
        self.assertEqual((registry, policy, deps), before)

    def test_follow_upstream_partial_hold_and_approved_ext(self):
        from follow_upstream import plan, RAW, API, PATHS
        registry, policy, deps = (read(p) for p in
            ("config/registry.json","config/policy.json","config/dependencies.json"))
        # Exercise a synthetic active copy, even while the actual site is isolated.
        target = next(s for s in registry["sites"] if s["id"] == "guazi")
        if target["status"] == "isolated":
            target.update(status="trial_verified", playback_verified=True,
                          reenable_requires_user_retest=False)
            target["release_ref"] = next(d["url"].split("/")[5] for d in deps["trial_dependencies"] if d["id"] == "qist-spider")
        head = "b" * 40
        data = b"new dependency fixture"
        md5 = hashlib.md5(data, usedforsecurity=False).hexdigest()
        blob = hashlib.sha1(("blob " + str(len(data)) + "\0").encode() + data).hexdigest()
        sites = []
        ext = {"site": ["https://example.com", "https://example.org"]}
        for s in registry["sites"]:
            if s["status"] not in ("trial","trial_verified"):
                continue
            entry = copy.deepcopy(s["trial_entry"])
            entry["key"] = s["upstream_key"]
            if s.get("dependency_id") == "qist-python":
                entry["api"] = "./" + PATHS["qist-python"]
            if s["id"] == "guazi":
                entry["ext"] = ext
            sites.append(entry)
        def meta(url):
            if url == API + "git/ref/heads/master":
                return "ok", {"object":{"sha":head}}
            if url == RAW + head + "/jsm.json":
                return "ok", {"sites":sites,"spider":"./jar/spider.jar;md5;"+md5}
            return "ok", {"sha":blob,"size":len(data)}
        before = copy.deepcopy((registry, policy, deps))
        new, nd, outputs, result = plan(registry, policy, deps, meta, lambda url:("ok",data))
        self.assertEqual(result["status"], "partial_hold")
        self.assertIn("new ext origin requires review", result["blocked_sites"]["guazi"])
        self.assertEqual(result["held_dependencies"], ["qist-spider"])
        self.assertEqual((registry,policy,deps),before)
        self.assertEqual(outputs["preview.json"]["spider"],build(registry,policy,deps)["preview.json"]["spider"])
        self.assertEqual(len(outputs["preview.json"]["sites"]),len(build(registry,policy,deps)["preview.json"]["sites"]))
        self.assertIn("hongguo",result["affected_sites"])
        self.assertIn(head,next(x["api"] for x in outputs["preview.json"]["sites"] if x["key"] == "hongguo"))
        self.assertNotIn("ext",next(x for x in outputs["preview.json"]["sites"] if x["key"] == "guazi"))
        approved = copy.deepcopy(policy)
        approved["maintenance"]["approved_ext_origins"] = {"guazi":ext["site"]}
        new, nd, outputs, result = plan(registry, approved, deps, meta, lambda url:("ok",data))
        self.assertEqual(result["status"],"updated")
        self.assertEqual(next(x["ext"] for x in outputs["preview.json"]["sites"] if x["key"] == "guazi"),ext)
        self.assertIn(head,outputs["preview.json"]["spider"])
        self.assertEqual(result["blocked_sites"], {})

    def test_follow_upstream_pins_and_preserves_feedback(self):
        from follow_upstream import plan, RAW, API, PATHS
        registry, policy, deps = (read(p) for p in
            ("config/registry.json","config/policy.json","config/dependencies.json"))
        head = "a" * 40
        data = b"new dependency fixture"
        md5 = hashlib.md5(data, usedforsecurity=False).hexdigest()
        blob = hashlib.sha1(("blob " + str(len(data)) + "\0").encode() + data).hexdigest()
        sites = []
        for s in registry["sites"]:
            if s["status"] not in ("trial","trial_verified"):
                continue
            entry = copy.deepcopy(s["trial_entry"])
            entry["key"] = s["upstream_key"]
            if s.get("dependency_id") == "qist-python":
                entry["api"] = "./" + PATHS["qist-python"]
            sites.append(entry)
        def meta(url):
            if url == API + "git/ref/heads/master":
                return "ok", {"object":{"sha":head}}
            if url == RAW + head + "/jsm.json":
                return "ok", {"sites":sites,"spider":"./jar/spider.jar;md5;"+md5}
            return "ok", {"sha":blob,"size":len(data)}
        new, nd, outputs, result = plan(registry, policy, deps, meta, lambda url:("ok",data))
        self.assertEqual(result["status"],"updated")
        self.assertEqual(len(outputs["preview.json"]["sites"]),len(build(registry,policy,deps)["preview.json"]["sites"]))
        self.assertIn(head,outputs["preview.json"]["spider"])
        for old, current in zip(registry["sites"],new["sites"]):
            self.assertEqual(old["playback_feedback"],current["playback_feedback"])
            if old["status"] == "isolated":
                self.assertEqual(old,current)
            elif old.get("dependency_id"):
                self.assertTrue(current["release_retest_required"])
                self.assertEqual(current["release_ref"],head)

    def test_fetch_bytes_token_scoped_to_api_github(self):
        import os, socket, http.client
        from unittest import mock
        from health import fetch_bytes

        seen_headers = []
        class FakeResp:
            status = 200
            def read(self, n):
                return b"{}"
            def getheader(self, name, default=None):
                return default
        class FakeConn:
            def __init__(self, *args, **kwargs):
                self._create_connection = None
            def request(self, method, path, headers=None):
                seen_headers.append(dict(headers or {}))
            def getresponse(self):
                return FakeResp()
            def close(self):
                pass

        addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 443))]
        with mock.patch.dict(os.environ, {"GH_TOKEN": "secret-test-token"}, clear=False):
            os.environ.pop("GITHUB_TOKEN", None)
            with mock.patch("socket.getaddrinfo", return_value=addr), \
                 mock.patch.object(http.client, "HTTPSConnection", FakeConn):
                state1, data1 = fetch_bytes("https://api.github.com/repos/qist/tvbox/git/ref/heads/master")
                state2, data2 = fetch_bytes("https://raw.githubusercontent.com/qist/tvbox/master/jsm.json")
        self.assertEqual((state1, data1), ("ok", b"{}"))
        self.assertEqual((state2, data2), ("ok", b"{}"))
        self.assertEqual(seen_headers[0].get("Authorization"), "Bearer secret-test-token")
        self.assertEqual(seen_headers[0].get("Accept"), "application/vnd.github+json")
        self.assertNotIn("Authorization", seen_headers[1])
        self.assertEqual(seen_headers[1].get("Accept"), "application/json,text/plain")

    def test_fetch_bytes_api_github_falls_back_to_anonymous_on_403(self):
        import os, socket, http.client
        from unittest import mock
        from health import fetch_bytes

        seen_headers = []
        responses = [
            (403, b'{"message":"Forbidden"}'),
            (200, b'{"ok":true}'),
        ]
        class FakeResp:
            def __init__(self, status, body):
                self.status = status
                self._body = body
            def read(self, n):
                return self._body
            def getheader(self, name, default=None):
                return "59" if name == "X-RateLimit-Remaining" else default
        class FakeConn:
            def __init__(self, *args, **kwargs):
                self._create_connection = None
                self._resp = None
            def request(self, method, path, headers=None):
                seen_headers.append(dict(headers or {}))
                status, body = responses[len(seen_headers) - 1]
                self._resp = FakeResp(status, body)
            def getresponse(self):
                return self._resp
            def close(self):
                pass

        addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 443))]
        with mock.patch.dict(os.environ, {"GH_TOKEN": "repo-scoped-token"}, clear=False):
            os.environ.pop("GITHUB_TOKEN", None)
            with mock.patch("socket.getaddrinfo", return_value=addr), \
                 mock.patch.object(http.client, "HTTPSConnection", FakeConn):
                state, data = fetch_bytes("https://api.github.com/repos/qist/tvbox/git/ref/heads/master")
        self.assertEqual((state, data), ("ok", b'{"ok":true}'))
        self.assertEqual(len(seen_headers), 2)
        self.assertEqual(seen_headers[0].get("Authorization"), "Bearer repo-scoped-token")
        self.assertNotIn("Authorization", seen_headers[1])

    def test_fetch_bytes_rejects_nonpublic_ips(self):
        import socket
        from unittest import mock
        from health import fetch_bytes

        for ip in ("127.0.0.1", "169.254.169.254", "10.0.0.1", "198.18.0.150"):
            addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]
            with self.subTest(ip=ip), mock.patch("socket.getaddrinfo", return_value=addr):
                with self.assertRaisesRegex(ValueError, "nonpublic address"):
                    fetch_bytes("https://api.github.com/repos/qist/tvbox/git/ref/heads/master")

    def test_fetch_bytes_falls_back_across_vetted_ips(self):
        import socket, http.client
        from unittest import mock
        from health import fetch_bytes

        attempted_ips = []
        class FakeResp:
            status = 200
            def read(self, n):
                return b"{}"
        class FakeConn:
            def __init__(self, host, port=443, **kwargs):
                self.host = host
                self._create_connection = None
            def request(self, method, path, headers=None):
                self._create_connection((self.host, 443), 12, None)
            def getresponse(self):
                return FakeResp()
            def close(self):
                pass

        def fake_create_connection(address, timeout=None, source_address=None):
            attempted_ips.append(address[0])
            if len(attempted_ips) == 1:
                raise OSError("reset")
            return object()

        addrs = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
        ]
        with mock.patch("socket.getaddrinfo", return_value=addrs), \
             mock.patch("socket.create_connection", side_effect=fake_create_connection), \
             mock.patch.object(http.client, "HTTPSConnection", FakeConn):
            state, data = fetch_bytes("https://raw.githubusercontent.com/qist/tvbox/master/jsm.json")
        self.assertEqual((state, data), ("ok", b"{}"))
        self.assertEqual(attempted_ips, ["1.1.1.1", "8.8.8.8"])

    def test_follow_upstream_missing_key_holds_and_isolated_unblocks(self):
        from follow_upstream import plan, RAW, API, PATHS
        registry, policy, deps = (read(p) for p in
            ("config/registry.json", "config/policy.json", "config/dependencies.json"))
        head = "b" * 40
        data = b"new dependency fixture 2"
        md5 = hashlib.md5(data, usedforsecurity=False).hexdigest()
        blob = hashlib.sha1(("blob " + str(len(data)) + "\0").encode() + data).hexdigest()

        def build_upstream_sites(reg):
            sites = []
            for s in reg["sites"]:
                if s["status"] not in ("trial", "trial_verified"):
                    continue
                if s["upstream_key"] == "懂片":
                    continue
                entry = copy.deepcopy(s["trial_entry"])
                entry["key"] = s["upstream_key"]
                if s.get("dependency_id") == "qist-python":
                    entry["api"] = "./" + PATHS["qist-python"]
                sites.append(entry)
            return sites

        def make_meta(sites):
            def meta(url):
                if url == API + "git/ref/heads/master":
                    return "ok", {"object": {"sha": head}}
                if url == RAW + head + "/jsm.json":
                    return "ok", {"sites": sites, "spider": "./jar/spider.jar;md5;" + md5}
                return "ok", {"sha": blob, "size": len(data)}
            return meta

        # Case 1: dongpian is trial_verified and upstream omits 懂片 -> partial_hold on qist-spider
        reg_with_dongpian = copy.deepcopy(registry)
        for s in reg_with_dongpian["sites"]:
            if s["id"] == "dongpian":
                s["status"] = "trial_verified"
                s["playback_verified"] = True
                s["release_ref"] = next(d["url"].split("/")[5] for d in deps["trial_dependencies"] if d["id"] == "qist-spider")
                for k in ("health_managed", "reenable_requires_user_retest", "isolation_reason", "isolation_observation"):
                    s.pop(k, None)
        _, _, _, res_held = plan(reg_with_dongpian, policy, deps, make_meta(build_upstream_sites(reg_with_dongpian)), lambda url: ("ok", data))
        self.assertEqual(res_held["status"], "partial_hold")
        self.assertEqual(res_held["held_dependencies"], ["qist-spider"])
        self.assertIn("dongpian", res_held["blocked_sites"])

        # Case 2: real registry has dongpian isolated -> remaining qist-spider sites update cleanly
        _, _, outputs_ok, res_ok = plan(registry, policy, deps, make_meta(build_upstream_sites(registry)), lambda url: ("ok", data))
        self.assertEqual(res_ok["status"], "updated")
        self.assertEqual(res_ok["held_dependencies"], [])
        self.assertEqual(res_ok["blocked_sites"], {})
        self.assertIn(head, outputs_ok["preview.json"]["spider"])

    def test_maintenance_snapshot_surfaces_manual_isolation_reasons(self):
        registry, policy, deps, upstreams, old = (read(p) for p in
            ("config/registry.json", "config/policy.json", "config/dependencies.json", "config/upstreams.json", "reports/health.json"))
        snap = maintenance_snapshot(
            registry, policy, deps, upstreams, old, mode="health",
            dep_getter=lambda url: ("unknown", None),
            json_getter=lambda url: ("unknown", None),
        )
        manual_ids = {i["id"] for i in snap["maintenance"]["issues"] if i["scope"] == "manual_isolation"}
        self.assertIn("guazi", manual_ids)
        self.assertIn("dongpian", manual_ids)
        self.assertNotIn("changzhang", manual_ids)

if __name__ == "__main__":
    unittest.main(verbosity=2)

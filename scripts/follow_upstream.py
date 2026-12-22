"""Synchronize only existing trial sites from one immutable qist commit.
External bytes are checked, never executed. No formal promotion or auto-admission.
"""
import copy
import hashlib
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit
from sync import build, read, validate_trial_ext, ROOT
from health import fetch_bytes, fetch_json, safe_fetch, frozen_guard, save, day

API = "https://api.github.com/repos/qist/tvbox/"
RAW = "https://raw.githubusercontent.com/qist/tvbox/"
PATHS = {"qist-spider": "jar/spider.jar", "qist-python": "py/红果短剧.py"}
FIELDS = ("searchable", "quickSearch", "filterable", "changeable", "playerType", "genre", "ext")

def need(ok, reason):
    if not ok:
        raise ValueError(reason)

def get_json(url, getter):
    state, data = safe_fetch(url, getter)
    need(state == "ok" and isinstance(data, dict), "upstream metadata unavailable")
    return data

def plan(registry, policy, deps, json_getter=fetch_json, bytes_getter=fetch_bytes):
    frozen_guard(registry, policy)
    need(policy["maintenance"].get("automatic_dependency_updates") is True, "updates disabled")
    new = copy.deepcopy(registry)
    nd = copy.deepcopy(deps)
    head = get_json(API + "git/ref/heads/master", json_getter).get("object", {}).get("sha", "")
    need(isinstance(head, str) and re.fullmatch(r"[a-f0-9]{40}", head), "invalid commit")
    config = get_json(RAW + head + "/jsm.json", json_getter)
    need(isinstance(config.get("sites"), list), "invalid sites")
    spider = config.get("spider", "")
    match = re.fullmatch(r"\./jar/spider\.jar;md5;([a-fA-F0-9]{32})", spider) if isinstance(spider, str) else None
    need(match is not None, "unexpected spider path")
    md5 = match.group(1).lower()
    depmap = {d["id"]: d for d in nd["trial_dependencies"]}
    need(set(depmap) == set(PATHS), "unexpected dependency set")
    changed_deps = set()
    for key, path in PATHS.items():
        enc = quote(path, safe="/")
        url = RAW + head + "/" + enc
        meta = get_json(API + "contents/" + enc + "?ref=" + head, json_getter)
        status, data = bytes_getter(url)
        need(status == "ok" and isinstance(data, bytes) and len(data) > 0, "dependency download failed")
        blob = hashlib.sha1(("blob " + str(len(data)) + "\0").encode() + data).hexdigest()
        digest = hashlib.sha256(data).hexdigest()
        need(meta.get("sha") == blob and meta.get("size") == len(data), "dependency Git blob mismatch")
        if key == "qist-spider":
            need(hashlib.md5(data, usedforsecurity=False).hexdigest() == md5, "upstream MD5 mismatch")
        d = depmap[key]
        if d.get("sha256") != digest:
            changed_deps.add(key)
        if d.get("sha256") != digest or d.get("url", "").split(";md5;")[0] != url:
            d.update(url=url + (";md5;" + md5 if key == "qist-spider" else ""),
                     git_blob=blob, sha256=digest, size=len(data), review="unverified",
                     integrity_baseline={"source":"pinned_upstream_git_blob", "verified_on":day()})
            if key == "qist-spider":
                d["upstream_md5"] = md5
    by_key = {}
    for item in config["sites"]:
        if isinstance(item, dict) and isinstance(item.get("key"), str):
            by_key.setdefault(item["key"], []).append(item)
    updated = []
    blocked = {}
    planned = {}
    blocked_deps = set()
    for s in new["sites"]:
        if s["status"] not in ("trial", "trial_verified"):
            continue
        dep = s.get("dependency_id")
        try:
            matches = by_key.get(s["upstream_key"], [])
            need(len(matches) == 1, "missing or duplicate retained upstream key")
            remote = matches[0]
            need(remote.get("type") == s["type"], "upstream type changed")
            entry = copy.deepcopy(s["trial_entry"])
            api = remote.get("api")
            if dep == "qist-python":
                need(api == "./" + PATHS[dep], "unexpected Python script path")
                api = depmap[dep]["url"]
            elif dep == "qist-spider":
                need(isinstance(api, str) and re.fullmatch(r"csp_[A-Za-z0-9_]+", api), "invalid spider API")
            else:
                need(isinstance(api, str) and urlsplit(api).hostname == urlsplit(s["api"]).hostname, "direct API host changed")
            entry["api"] = api
            for field in FIELDS:
                if field in remote:
                    value = remote[field]
                    if field == "ext":
                        validate_trial_ext(value, s, policy)
                        if value != entry.get("ext"):
                            approved = policy["maintenance"].get("approved_ext_origins", {}).get(s["id"], [])
                            origins = value["site"] if isinstance(value, dict) else [value]
                            need(all(origin in approved for origin in origins), "new ext origin requires review")
                    elif field == "genre":
                        need(isinstance(value,str) and len(value) <= 80, "invalid genre")
                    else:
                        need(type(value) is int and 0 <= value <= 10, "invalid site flag")
                    entry[field] = value
                else:
                    entry.pop(field, None)
            planned[s["id"]] = entry
        except (ValueError, TypeError, KeyError) as exc:
            blocked[s["id"]] = str(exc)[:200]
            if dep:
                blocked_deps.add(dep)
    # A global dependency is a compatibility unit: never mix old entry pins with
    # a newly pinned shared JAR. Other dependency groups remain independent.
    for i, dep in enumerate(nd["trial_dependencies"]):
        if dep["id"] in blocked_deps:
            nd["trial_dependencies"][i] = copy.deepcopy(next(d for d in deps["trial_dependencies"] if d["id"] == dep["id"]))
    for s in new["sites"]:
        if s["status"] not in ("trial", "trial_verified"):
            continue
        dep = s.get("dependency_id")
        if s["id"] in blocked:
            continue
        if dep in blocked_deps:
            blocked[s["id"]] = "shared dependency held: " + dep
            continue
        entry = planned[s["id"]]
        if entry != s["trial_entry"] or dep in changed_deps:
            s["release_retest_required"] = True
            updated.append(s["id"])
        if dep or entry != s["trial_entry"]:
            s["release_ref"] = head
        s["api"] = entry["api"]
        s["trial_entry"] = entry
    outputs = build(new, policy, nd)
    # Never change the set or order of visible nodes.
    prior = build(registry, policy, deps)
    need([x["key"] for x in outputs["preview.json"]["sites"]] ==
         [x["key"] for x in prior["preview.json"]["sites"]], "roster changed")
    need(outputs["tvbox.json"] == prior["tvbox.json"], "formal config changed")
    return new, nd, outputs, {"status":"partial_hold" if blocked else ("updated" if updated else "checked"),
                              "upstream_ref":head, "blocked_sites":blocked,
                              "held_dependencies":sorted(blocked_deps),
                              "affected_sites":updated, "device_playback":"not_tested", "security_review":"unverified"}

def main():
    registry, policy, deps = (read(p) for p in ("config/registry.json", "config/policy.json", "config/dependencies.json"))
    report = read("reports/health.json")
    try:
        new, nd, outputs, result = plan(registry, policy, deps)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        report["upstream_sync"] = {"status":"held_last_config", "reason":str(exc)[:200], "checked_on":day()}
        save("reports/health.json", report)
        print("Upstream update held; previous configuration retained")
        return
    if new != registry or nd != deps:
        to_write = {
            "config/registry.json": new,
            "config/dependencies.json": nd,
        }
        for path, obj in outputs.items():
            if obj != read(path):
                to_write[path] = obj
        with tempfile.TemporaryDirectory(dir=ROOT) as stage:
            for path, data in to_write.items():
                target = Path(stage) / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            for path in to_write:
                (Path(stage) / path).replace(ROOT / path)
    result["checked_on"] = day()
    report["upstream_sync"] = result
    report["release_retest_required"] = [s["id"] for s in new["sites"] if s.get("release_retest_required")]
    save("reports/health.json", report)
    print("Validated pinned upstream synchronization; device playback not tested")

if __name__ == "__main__":
    main()

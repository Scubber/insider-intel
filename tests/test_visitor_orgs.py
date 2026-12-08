"""Contracts for scripts/visitor_orgs.py and the digest's Visiting organisations section.

No network in tests: lookups are injected. The load-bearing guarantees are
the classifier (an ISP's registrant never becomes an "organisation"; a proxy
vendor is a proxy; a corporate PTR names the firm), the cache (one lookup
per address, TTL-governed), and the public-log line (counts only).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vo = _load("visitor_orgs")
td = _load("traffic_digest")

NOW = dt.datetime(2026, 12, 8, 12, 0, tzinfo=dt.UTC)


def _rdap(registrant, netname="NET-1", roles=("registrant",), country="US"):
    return {
        "name": netname,
        "country": country,
        "startAddress": "203.0.113.0",
        "endAddress": "203.0.113.255",
        "entities": [
            {"roles": ["abuse"], "vcardArray": ["vcard", [["fn", {}, "text", "Abuse Desk"]]]},
            {"roles": list(roles), "vcardArray": ["vcard", [["fn", {}, "text", registrant]]]},
        ],
    }


def test_parse_rdap_prefers_registrant_over_abuse() -> None:
    parsed = vo.parse_rdap(_rdap("Acme Insurance Co", "ACME-NET"))
    assert parsed["registrant"] == "Acme Insurance Co"
    assert parsed["netname"] == "ACME-NET" and parsed["country"] == "US"
    assert parsed["range"] == "203.0.113.0-203.0.113.255"
    assert vo.parse_rdap({}) == {
        "netname": "",
        "registrant": "",
        "org_handle": "",
        "country": "",
        "range": "",
    }


def test_ptr_domain() -> None:
    assert vo.ptr_domain("gw1.corp.acme-insurance.com") == "acme-insurance.com"
    assert vo.ptr_domain("fw.lon.bigbank.co.uk") == "bigbank.co.uk"
    assert vo.ptr_domain("host") == "host"


def test_classifier_rules() -> None:
    org = {"registrant": "Acme Insurance Co", "netname": "ACME-NET", "asn_org": "Lumen", "ptr": ""}
    assert vo.classify(org)[0:2] == ("organisation", "Acme Insurance Co")
    isp = {
        "registrant": "Comcast Cable Communications",
        "netname": "CABLE-POOL",
        "asn_org": "Comcast Cable Communications",
        "ptr": "c-1-2-3-4.hsd1.pa.comcast.net",
    }
    assert vo.classify(isp)[0] == "consumer ISP"
    proxy = {"registrant": "Zscaler, Inc.", "netname": "ZSCALER", "asn_org": "Zscaler", "ptr": ""}
    assert vo.classify(proxy)[0:2] == ("corporate proxy", "Zscaler, Inc.")
    host = {
        "registrant": "",
        "netname": "AMAZON-02",
        "asn_org": "Amazon.com, Inc.",
        "ptr": "ec2-1-2-3-4.compute-1.amazonaws.com",
    }
    assert vo.classify(host)[0] == "hosting / VPN"
    # A customer pool inside an ISP never becomes an organisation.
    pool = {
        "registrant": "Private Customer",
        "netname": "DYNAMIC-POOL",
        "asn_org": "Vodafone",
        "ptr": "",
    }
    assert vo.classify(pool)[0] == "consumer ISP"
    # A corporate PTR names the firm when the registry is silent.
    ptr_only = {"registrant": "", "netname": "", "asn_org": "Lumen", "ptr": "gw.acme-insurance.com"}
    assert vo.classify(ptr_only) == ("organisation", "acme-insurance.com", ["reverse DNS"])
    assert vo.classify({"error": "URLError"})[0] == "unresolved"


def test_resolve_uses_cache_and_caps_lookups() -> None:
    calls = []

    def fake_ptr(ip):
        calls.append(("ptr", ip))
        return "gw.acme-insurance.com" if ip == "203.0.113.5" else ""

    def fake_rdap(ip):
        calls.append(("rdap", ip))
        return _rdap("Acme Insurance Co")

    cache = {
        "198.51.100.9": {
            "looked_up_at": "2026-12-01T00:00:00Z",
            "registrant": "Old Corp",
            "error": "",
        },
        "198.51.100.10": {
            "looked_up_at": "2025-01-01T00:00:00Z",
            "registrant": "Stale",
            "error": "",
        },
    }
    stats = vo.resolve(
        ["203.0.113.5", "198.51.100.9", "198.51.100.10", "10.0.0.1", "192.0.2.77"],
        cache,
        now=NOW,
        max_lookups=2,
        ptr=fake_ptr,
        rdap=fake_rdap,
        pause=0,
    )
    assert stats == {"looked_up": 2, "cached": 1, "deferred": 1, "skipped_non_public": 1}
    assert cache["203.0.113.5"]["registrant"] == "Acme Insurance Co"
    assert cache["203.0.113.5"]["ptr"] == "gw.acme-insurance.com"
    assert "192.0.2.77" in cache  # never-seen addresses go first
    assert cache["198.51.100.10"]["registrant"] == "Stale"  # stale refresh deferred past the cap
    assert cache["198.51.100.9"]["registrant"] == "Old Corp"  # fresh entry untouched
    again = vo.resolve(["198.51.100.10"], cache, now=NOW, ptr=fake_ptr, rdap=fake_rdap, pause=0)
    assert again == {"looked_up": 1}
    assert cache["198.51.100.10"]["registrant"] == "Acme Insurance Co"  # refreshed next run

    # A failed lookup is cached with an error and retried after the short TTL.
    def bad_rdap(ip):
        raise OSError("boom")

    cache2 = {}
    vo.resolve(["192.0.2.1"], cache2, now=NOW, ptr=lambda ip: "", rdap=bad_rdap, pause=0)
    assert cache2["192.0.2.1"]["error"] == "OSError"
    assert vo._fresh(cache2["192.0.2.1"], NOW + dt.timedelta(days=vo.ERROR_TTL_DAYS + 1)) is False


def _entry(ts, ip, path, ua="Mozilla/5.0 (Windows) Chrome/129"):
    return {
        "timestamp": ts,
        "httpRequest": {"remoteIp": ip, "requestUrl": f"https://api.x{path}", "userAgent": ua},
    }


def test_activity_and_aggregate_from_logs_and_csv(tmp_path: Path) -> None:
    entries = [
        _entry("2026-12-01T10:00:00Z", "203.0.113.5", "/health"),
        _entry("2026-12-01T10:00:01Z", "203.0.113.5", "/evidence/ledger"),
        _entry("2026-12-02T10:00:00Z", "203.0.113.5", "/health"),
        _entry("2026-12-02T10:00:00Z", "203.0.113.6", "/health"),
        _entry("2026-12-02T10:00:00Z", "198.51.100.9", "/health"),
        _entry("2026-12-02T11:00:00Z", "192.0.2.150", "/health", ua="UptimeRobot/2.0"),
    ]
    activity = vo.activity_from_entries(entries)
    csv_path = tmp_path / "traffic-log.csv"
    csv_path.write_text(
        "timestamp,src_ip,country,city,net_org,net_class,method,path,query,status,latency,resp_bytes,protocol,user_agent,referer\n"
        "2026-11-20T09:00:00Z,203.0.113.5,US,,Lumen,business,GET,/health,,200,,,h2,Mozilla/5.0,\n"
        "2026-11-20T09:00:01Z,203.0.113.5,US,,Lumen,business,GET,/tooling,,200,,,h2,Mozilla/5.0,\n"
        "2026-11-21T09:00:00Z,192.0.2.150,,,,,GET,/health,,200,,,HTTP/2,UptimeRobot/2.0,\n",
        encoding="utf-8",
    )
    vo.activity_from_csv(str(csv_path), activity)
    assert activity["203.0.113.5"]["views"] == 3
    assert (
        activity["203.0.113.5"]["first"] == "2026-11-20"
        and activity["203.0.113.5"]["last"] == "2026-12-02"
    )
    assert activity["203.0.113.5"]["surfaces"] == {"EVIDENCE": 1, "TOOLING": 1}
    assert "192.0.2.150" not in activity  # bot UA never counts
    cache = {
        "203.0.113.5": {
            "registrant": "Acme Insurance Co",
            "netname": "ACME-NET",
            "asn_org": "Lumen",
            "ptr": "",
            "country": "US",
        },
        "203.0.113.6": {
            "registrant": "Acme Insurance Co",
            "netname": "ACME-NET",
            "asn_org": "Lumen",
            "ptr": "",
            "country": "US",
        },
        "198.51.100.9": {
            "registrant": "Zscaler, Inc.",
            "netname": "ZSCALER",
            "asn_org": "Zscaler",
            "ptr": "",
        },
    }
    section = vo.aggregate(activity, cache)
    assert section["addresses_with_views"] == 3
    assert section["kinds"] == {"organisation": 2, "corporate proxy": 1}
    org = section["orgs"][0]
    assert org["name"] == "Acme Insurance Co" and org["visits"] == 4 and org["addresses"] == 2
    assert org["days"] == 3 and org["first"] == "2026-11-20" and org["last"] == "2026-12-02"
    assert org["surfaces"][0] in ("EVIDENCE", "TOOLING")
    assert section["proxies"][0]["name"] == "Zscaler, Inc."
    md = "\n".join(vo.render_markdown(section))
    assert "| **Acme Insurance Co** | US | 4 | 2 | 3 | 2026-11-20 | 2026-12-02 |" in md
    assert "| Zscaler, Inc. | 1 | 1 |" in md and "### How to read this" in md
    line = vo.summary_line(section, {"looked_up": 0, "cached": 3})
    assert "Acme" not in line and "Zscaler" not in line and "203.0.113" not in line
    assert "1 organisations" in line and "1 proxy services" in line


def test_digest_renders_orgs_section_and_keeps_log_counts_only() -> None:
    as_of = dt.date(2026, 12, 7)
    entries = [
        _entry("2026-12-02T10:00:00Z", "203.0.113.5", "/health"),
        _entry("2026-12-02T10:00:01Z", "203.0.113.5", "/evidence/ledger"),
        _entry("2026-12-03T10:00:00Z", "203.0.113.5", "/health"),
    ]
    geo, asn = td.load_geo(None), td.load_asn(None)
    fresh, detail = td.parse_entries(entries, geo, asn)
    covered = {(as_of - dt.timedelta(days=i)).isoformat() for i in range(33)}
    merged = td.merge_history({}, fresh, covered)
    cur_w, _ = td.windows("weekly", as_of)
    activity = td.window_activity(detail, cur_w)
    assert activity["203.0.113.5"]["views"] == 2 and activity["203.0.113.5"]["surfaces"] == {
        "EVIDENCE": 1
    }
    cache = {
        "203.0.113.5": {
            "registrant": "Acme Insurance Co",
            "netname": "ACME-NET",
            "asn_org": "",
            "ptr": "",
            "country": "US",
        }
    }
    orgs = vo.aggregate(activity, cache)
    d = td.build_digest(
        period="weekly",
        as_of=as_of,
        days=merged,
        detail=detail,
        log_days=covered,
        generated_at="2026-12-07T14:00:00Z",
        orgs=orgs,
    )
    md, page = td.render_markdown(d), td.render_html(d)
    assert "## Visiting organisations" in md and "Acme Insurance Co" in md
    assert "Visiting organisations" in page and "Acme Insurance Co" in page
    line = td.summary_line(d)
    assert "orgs 1 named, 0 proxy services" in line and "Acme" not in line
    # Without a cache the section is absent and nothing else changes.
    d0 = td.build_digest(
        period="weekly",
        as_of=as_of,
        days=merged,
        detail=detail,
        log_days=covered,
        generated_at="2026-12-07T14:00:00Z",
    )
    assert "Visiting organisations" not in td.render_markdown(d0)


def test_cli_round_trip_without_network(tmp_path: Path, monkeypatch) -> None:
    req = tmp_path / "requests.json"
    req.write_text(
        json.dumps([_entry("2026-12-02T10:00:00Z", "203.0.113.5", "/health")]), encoding="utf-8"
    )
    cache = tmp_path / "cache.json"
    cache.write_text(
        json.dumps(
            {
                "schema": 1,
                "entries": {
                    "203.0.113.5": {
                        "looked_up_at": "2026-12-07T00:00:00Z",
                        "registrant": "Acme Insurance Co",
                        "netname": "ACME-NET",
                        "asn_org": "",
                        "ptr": "",
                        "error": "",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        vo, "ptr_lookup", lambda ip, timeout=3.0: (_ for _ in ()).throw(AssertionError("network"))
    )
    monkeypatch.setattr(
        vo, "rdap_lookup", lambda ip, timeout=12.0: (_ for _ in ()).throw(AssertionError("network"))
    )
    rc = vo.main(
        [
            "--requests",
            str(req),
            "--cache",
            str(cache),
            "--out-md",
            str(tmp_path / "o.md"),
            "--out-json",
            str(tmp_path / "o.json"),
        ]
    )
    assert rc == 0
    out = json.loads((tmp_path / "o.json").read_text())
    assert out["orgs"][0]["name"] == "Acme Insurance Co" and out["stats"] == {"cached": 1}
    assert json.loads(cache.read_text())["schema"] == vo.CACHE_SCHEMA


def test_workflows_carry_the_cache_and_name_no_address() -> None:
    root = Path(__file__).resolve().parent.parent
    digest = (root / ".github" / "workflows" / "traffic-digest.yml").read_text()
    assert "visitor-org-cache.json" in digest and "--org-cache" in digest
    backfill = (root / ".github" / "workflows" / "visitor-orgs-backfill.yml").read_text()
    assert "scripts/visitor_orgs.py" in backfill and "traffic-history/" in backfill
    for secret in ("TRAFFIC_DIGEST_TO", "TRAFFIC_DIGEST_SMTP_USER", "TRAFFIC_DIGEST_SMTP_PASSWORD"):
        assert f"secrets.{secret}" in backfill
    assert "@gmail" not in backfill and "@gmail" not in digest

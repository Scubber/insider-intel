"""Visiting organisations: resolve human visitors' network addresses to the
organisation that registered the address block (stdlib only).

The daily traffic-report and the emailed digest already classify each
visitor's network from the offline DB-IP ASN table (business range, consumer
ISP, hosting). That is the autonomous-system owner, which is coarse: a
company inside a telecom's address space reads as the telecom. This module
adds two free, keyless signals per address and a cache so each address is
asked once:

- reverse DNS (the PTR record): a corporate gateway hostname names the firm;
- RDAP, the registries' JSON WHOIS (via the rdap.org bootstrap, which
  redirects to ARIN / RIPE / APNIC / LACNIC / AFRINIC): the registrant of the
  smallest block that holds the address, which is the firm that leased it.

It then sorts every address into one of: organisation (a named, non-ISP,
non-hosting registrant), corporate proxy (Zscaler, Netskope and the like:
a company network was behind it, but which company stays hidden),
consumer ISP, hosting / VPN, or unresolved.

Privacy contract: this names organisations, never people, and its output
goes only to the operator's private email and the private bucket. The
public job log gets ``summary_line()``: counts alone. No address, hostname
or organisation name is ever printed there (tests/test_visitor_orgs.py).
For visitors in the EU an IP address is personal data; that is one more
reason this stays off the site.

Usage (standalone / backfill):
  visitor_orgs.py --requests requests.json [--csv traffic-log.csv ...]
                  --cache visitor-org-cache.json [--asn dbip-asn.csv]
                  --out-md orgs.md --out-json orgs.json [--max-lookups 400]
The digest calls the same functions with ``--org-cache`` (scripts/traffic_digest.py).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import importlib.util
import ipaddress
import json
import re
import socket
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

_DIGEST_PATH = Path(__file__).resolve().parent / "traffic_digest.py"
_spec = importlib.util.spec_from_file_location("traffic_digest_core", _DIGEST_PATH)
_td = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_td)

BOT_RE = _td.BOT_RE
HOSTING_RE = _td.HOSTING_RE
ISP_RE = _td.ISP_RE
surface_for = _td.surface_for

CACHE_SCHEMA = 1
SUCCESS_TTL_DAYS = 180
ERROR_TTL_DAYS = 14
RDAP_BOOTSTRAP = "https://rdap.org/ip/"
USER_AGENT = "insider-intel-traffic-digest (rdap lookup; operator analytics)"

# Vendors whose address ranges carry a company's web traffic. Which company
# stays hidden; that a company network was behind it does not.
PROXY_RE = re.compile(
    r"zscaler|netskope|iboss|prisma ?access|palo alto|menlo security|forcepoint|"
    r"symantec|broadcom|cisco umbrella|opendns|cato networks|perimeter ?81|"
    r"check ?point|skyhigh|mcafee|cloudflare warp|zenarmor|lumen edge",
    re.I,
)
# Registrant or block names that describe a customer pool, not a company.
GENERIC_RE = re.compile(
    r"\b(customer|customers|private customer|dynamic|dhcp|pool|nat|residential|"
    r"broadband|dsl|cable|mobile|wireless|subscriber|allocated to|assigned to|"
    r"non-portable|infrastructure)\b",
    re.I,
)
# Public-suffix-ish second levels where the registrable domain is three labels.
_SECOND_LEVELS = {"co", "com", "org", "net", "ac", "gov", "edu", "ne", "or", "go"}


# ---------------------------------------------------------------------------
# Lookups (network); both are injectable for tests
# ---------------------------------------------------------------------------


def ptr_lookup(ip: str, timeout: float = 3.0) -> str:
    old = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout)
    try:
        return socket.gethostbyaddr(ip)[0].rstrip(".").lower()
    except (OSError, ValueError):
        return ""
    finally:
        socket.setdefaulttimeout(old)


def rdap_lookup(ip: str, timeout: float = 12.0) -> dict:
    req = urllib.request.Request(
        RDAP_BOOTSTRAP + ip,
        headers={"Accept": "application/rdap+json, application/json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https host
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _vcard_value(vcard: list, key: str) -> str:
    try:
        for item in vcard[1]:
            if isinstance(item, list) and len(item) >= 4 and str(item[0]).lower() == key:
                val = item[3]
                return " ".join(str(v) for v in val) if isinstance(val, list) else str(val)
    except (IndexError, TypeError):
        pass
    return ""


def parse_rdap(doc: dict) -> dict:
    """The few fields the classifier needs, from any RIR's RDAP response."""
    out = {"netname": "", "registrant": "", "org_handle": "", "country": "", "range": ""}
    if not isinstance(doc, dict):
        return out
    out["netname"] = str(doc.get("name") or "").strip()
    out["country"] = str(doc.get("country") or "").strip().upper()
    start, end = doc.get("startAddress"), doc.get("endAddress")
    if start and end:
        out["range"] = f"{start}-{end}"
    best, best_rank = "", 99
    for ent in doc.get("entities") or []:
        if not isinstance(ent, dict):
            continue
        roles = [str(r).lower() for r in (ent.get("roles") or [])]
        if roles and set(roles) <= {"abuse", "noc", "technical"}:
            continue
        rank = 0 if "registrant" in roles else (1 if "administrative" in roles else 2)
        fn = _vcard_value(ent.get("vcardArray") or [], "fn") or _vcard_value(
            ent.get("vcardArray") or [], "org"
        )
        if fn and rank < best_rank:
            best, best_rank = fn.strip(), rank
            out["org_handle"] = str(ent.get("handle") or "")
    out["registrant"] = best
    return out


def ptr_domain(hostname: str) -> str:
    labels = [x for x in hostname.lower().split(".") if x]
    if len(labels) < 2:
        return hostname.lower()
    if len(labels) >= 3 and labels[-2] in _SECOND_LEVELS and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------


def load_cache(path: str | None) -> dict:
    if not path or not Path(path).exists():
        return {}
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    entries = raw.get("entries") if isinstance(raw, dict) else None
    return entries if isinstance(entries, dict) else {}


def dump_cache(entries: dict, generated_at: str) -> dict:
    return {
        "schema": CACHE_SCHEMA,
        "generated_at": generated_at,
        "note": "per-address PTR + RDAP results; private bucket only; retry after TTL",
        "entries": dict(sorted(entries.items())),
    }


def _fresh(entry: dict, now: dt.datetime) -> bool:
    try:
        at = dt.datetime.fromisoformat(str(entry.get("looked_up_at")).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    ttl = ERROR_TTL_DAYS if entry.get("error") else SUCCESS_TTL_DAYS
    return (now - at) < dt.timedelta(days=ttl)


_NON_PUBLIC = [
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/128",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
]


def _is_public(ip: str) -> bool:
    """Routable on the public internet. Explicit list on purpose: newer Pythons
    flag the documentation ranges (192.0.2/24 etc.) as private, and tests use them."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return not any(a in n for n in _NON_PUBLIC)


def resolve(
    ips,
    cache: dict,
    *,
    asn_org=None,
    now: dt.datetime | None = None,
    max_lookups: int = 400,
    ptr=ptr_lookup,
    rdap=rdap_lookup,
    pause: float = 0.3,
) -> dict:
    """Fill ``cache`` for every public address in ``ips``; returns counts."""
    now = now or dt.datetime.now(dt.UTC)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    stats = Counter()
    # Caller order is priority order (most active first). Addresses never seen
    # are looked up before stale ones are refreshed, so a cap lands on refreshes.
    ordered, seen = [], set()
    for ip in ips:
        if ip not in seen:
            seen.add(ip)
            ordered.append(ip)
    queue = []
    for ip in ordered:
        if not _is_public(ip):
            stats["skipped_non_public"] += 1
            continue
        entry = cache.get(ip)
        if isinstance(entry, dict) and _fresh(entry, now):
            stats["cached"] += 1
            continue
        queue.append((1 if isinstance(entry, dict) else 0, ip))
    queue.sort(key=lambda t: t[0])  # stable: never-seen first, then stale, caller order within
    for _, ip in queue:
        if stats["looked_up"] >= max_lookups:
            stats["deferred"] += 1
            continue
        stats["looked_up"] += 1
        rec = {"looked_up_at": stamp, "ptr": "", "error": ""}
        rec["ptr"] = ptr(ip) or ""
        try:
            rec.update(parse_rdap(rdap(ip)))
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as exc:
            rec["error"] = type(exc).__name__
        if asn_org is not None:
            rec["asn_org"] = asn_org(ip) or ""
        cache[ip] = rec
        if pause:
            time.sleep(pause)
    return dict(stats)


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def classify(entry: dict) -> tuple[str, str, list[str]]:
    """(kind, display name, evidence) for one cached address record."""
    registrant = str(entry.get("registrant") or "").strip()
    netname = str(entry.get("netname") or "").strip()
    asn_org = str(entry.get("asn_org") or "").strip()
    ptr = str(entry.get("ptr") or "").strip()
    blob = " ".join([registrant, netname, asn_org, ptr])
    evidence = []
    if PROXY_RE.search(blob):
        name = registrant or asn_org or netname
        return "corporate proxy", name[:60], ["proxy vendor range"]
    if HOSTING_RE.search(blob) and not (registrant and not HOSTING_RE.search(registrant)):
        return "hosting / VPN", (asn_org or registrant or netname)[:60], ["hosting range"]
    org_like = (
        bool(registrant) and not ISP_RE.search(registrant) and not GENERIC_RE.search(registrant)
    )
    netname_generic = not netname or GENERIC_RE.search(netname) or ISP_RE.search(netname)
    if org_like and registrant.lower() != asn_org.lower():
        evidence.append("registry registrant")
        if ptr and not ISP_RE.search(ptr):
            evidence.append("reverse DNS")
        return "organisation", registrant[:60], evidence
    if ptr and not ISP_RE.search(ptr) and not HOSTING_RE.search(ptr):
        dom = ptr_domain(ptr)
        if dom and not GENERIC_RE.search(dom):
            return "organisation", dom, ["reverse DNS"]
    if not netname_generic and not ISP_RE.search(netname):
        return "organisation", netname[:60], ["registry block name"]
    if ISP_RE.search(blob) or asn_org:
        return "consumer ISP", (asn_org or registrant or netname)[:60], ["ISP range"]
    if entry.get("error"):
        return "unresolved", "", ["lookup failed"]
    return "unresolved", "", []


# ---------------------------------------------------------------------------
# Events → per-address activity
# ---------------------------------------------------------------------------


def _new_activity() -> dict:
    return {"views": 0, "days": set(), "surfaces": Counter(), "first": "", "last": ""}


def activity_from_entries(entries, activity: dict | None = None) -> dict:
    """Cloud Logging JSON entries → per-address human activity."""
    activity = activity if activity is not None else defaultdict(_new_activity)
    for e in entries:
        req = e.get("httpRequest") or {}
        ip = req.get("remoteIp") or ""
        if not ip:
            continue
        path = urlparse(req.get("requestUrl") or "").path
        ua = req.get("userAgent") or ""
        ts = str(e.get("timestamp") or "")
        _note(activity, ip, path, ua, ts)
    return activity


def activity_from_csv(path: str, activity: dict | None = None) -> dict:
    """traffic-report.yml's per-request CSV → per-address human activity."""
    activity = activity if activity is not None else defaultdict(_new_activity)
    with open(path, newline="", encoding="utf-8", errors="replace") as fh:
        for row in csv.DictReader(fh):
            ip = (row.get("src_ip") or "").strip()
            if not ip:
                continue
            _note(
                activity,
                ip,
                row.get("path") or "",
                row.get("user_agent") or "",
                row.get("timestamp") or "",
            )
    return activity


def _note(activity: dict, ip: str, path: str, ua: str, ts: str) -> None:
    is_bot = bool(BOT_RE.search(ua)) or not ua
    if is_bot:
        return
    act = activity[ip]
    day = ts[:10]
    if path == "/health":
        act["views"] += 1
        if len(day) == 10:
            act["days"].add(day)
            act["first"] = min(act["first"] or day, day)
            act["last"] = max(act["last"], day)
    else:
        s = surface_for(path)
        if s != "other":
            act["surfaces"][s] += 1


# ---------------------------------------------------------------------------
# Aggregation + rendering
# ---------------------------------------------------------------------------


def aggregate(activity: dict, cache: dict) -> dict:
    """Group visiting addresses by resolved organisation."""
    groups: dict[tuple[str, str], dict] = {}
    kinds = Counter()
    for ip, act in activity.items():
        if act["views"] < 1 or not _is_public(ip):
            continue
        entry = cache.get(ip) or {}
        kind, name, evidence = classify(entry)
        kinds[kind] += 1
        if kind not in ("organisation", "corporate proxy"):
            continue
        key = (kind, name.lower())
        g = groups.setdefault(
            key,
            {
                "kind": kind,
                "name": name,
                "visits": 0,
                "addresses": 0,
                "days": set(),
                "first": "",
                "last": "",
                "surfaces": Counter(),
                "evidence": set(),
                "country": entry.get("country") or "",
            },
        )
        g["visits"] += act["views"]
        g["addresses"] += 1
        g["days"] |= act["days"]
        g["first"] = min(g["first"] or act["first"], act["first"]) if act["first"] else g["first"]
        g["last"] = max(g["last"], act["last"])
        g["surfaces"].update(act["surfaces"])
        g["evidence"] |= set(evidence)
    rows = []
    for g in groups.values():
        rows.append(
            {
                "kind": g["kind"],
                "name": g["name"],
                "visits": g["visits"],
                "addresses": g["addresses"],
                "days": len(g["days"]),
                "first": g["first"],
                "last": g["last"],
                "surfaces": [s for s, _ in g["surfaces"].most_common(3)],
                "evidence": sorted(g["evidence"]),
                "country": g["country"],
            }
        )
    rows.sort(key=lambda r: (r["kind"] != "organisation", -r["visits"], r["name"]))
    return {
        "addresses_with_views": sum(kinds.values()),
        "kinds": dict(kinds),
        "orgs": [r for r in rows if r["kind"] == "organisation"],
        "proxies": [r for r in rows if r["kind"] == "corporate proxy"],
    }


ORG_NOTE = (
    "An organisation is named when the registry's registrant for the address block, or a "
    "reverse-DNS hostname, names a firm that is not an ISP or a hosting provider. A corporate "
    "proxy row means a company network sat behind a Zscaler-type service; which company is not "
    "knowable. Phones, home broadband and cloud proxies stay anonymous. Presence of a network, "
    "never a person; private email and bucket only."
)


EVIDENCE_LABEL = {
    "registry registrant": "registry",
    "reverse DNS": "DNS",
    "registry block name": "block name",
    "proxy vendor range": "proxy range",
}


def _cell(text) -> str:
    return str(text or "").replace("|", "/").strip() or "—"


def render_markdown(section: dict, *, title: str = "Visiting organisations") -> list[str]:
    """Markdown with pipe tables (scripts/markdown_mail.py renders them as HTML)."""
    k = section["kinds"]
    L = [f"## {title}", ""]
    L += [
        "| What the addresses resolved to | Addresses |",
        "|---|---:|",
        f"| Named organisation | {k.get('organisation', 0)} "
        f"({len(section['orgs'])} organisations) |",
        f"| Corporate proxy service | {k.get('corporate proxy', 0)} |",
        f"| Consumer ISP (home, mobile, small office) | {k.get('consumer ISP', 0)} |",
        f"| Hosting or VPN | {k.get('hosting / VPN', 0)} |",
        f"| Unresolved | {k.get('unresolved', 0)} |",
        f"| **All visiting addresses** | **{section['addresses_with_views']}** |",
        "",
        "### Named organisations",
        "",
    ]
    if section["orgs"]:
        L += [
            "| Organisation | Country | Visits | Addresses | Days seen | First seen "
            "| Last seen | Pages read | How we know |",
            "|---|---|---:|---:|---:|---|---|---|---|",
        ]
        for r in section["orgs"]:
            L.append(
                f"| **{_cell(r['name'])}** | {_cell(r['country'])} | {r['visits']} | "
                f"{r['addresses']} | "
                f"{r['days']} | {_cell(r['first'])} | {_cell(r['last'])} | "
                f"{_cell(', '.join(r['surfaces']))} | "
                f"{_cell(', '.join(EVIDENCE_LABEL.get(e, e) for e in r['evidence']))} |"
            )
    else:
        L.append("No address resolved to a named organisation in this period.")
    L += ["", "### Corporate proxy services", ""]
    if section["proxies"]:
        L += ["| Service | Visits | Addresses |", "|---|---:|---:|"]
        for r in section["proxies"]:
            L.append(f"| {_cell(r['name'])} | {r['visits']} | {r['addresses']} |")
        L.append("")
        L.append(
            "A company network sat behind each of these. "
            "Which company is not knowable from the address."
        )
    else:
        L.append("None seen.")
    L += [
        "",
        "### How to read this",
        "",
        "- **Named organisation**: the registry's registrant for the address block, or a "
        "reverse-DNS hostname, names a firm that is not an ISP or a hosting provider. It is the "
        "network the visit came from, never a person.",
        "- **Visits** are page loads; **Addresses** are distinct network addresses; **Days seen** "
        "counts days with at least one visit.",
        "- **Pages read** are the product surfaces the API served to that organisation's "
        "addresses.",
        "- **How we know**: registry = the regional registry's record; DNS = reverse-DNS hostname; "
        "block name = the registry's name for the address block.",
        "- Phones, home broadband and cloud proxies stay anonymous. This report goes to the "
        "private email and bucket only.",
    ]
    return L


def summary_line(section: dict, stats: dict | None = None) -> str:
    k = section["kinds"]
    s = stats or {}
    return (
        f"visitor orgs: {section['addresses_with_views']} addresses · "
        f"{len(section['orgs'])} organisations ({k.get('organisation', 0)} addresses) · "
        f"{len(section['proxies'])} proxy services · {k.get('consumer ISP', 0)} isp · "
        f"{k.get('hosting / VPN', 0)} hosting · {k.get('unresolved', 0)} unresolved · "
        f"lookups {s.get('looked_up', 0)} new, {s.get('cached', 0)} cached, "
        f"{s.get('deferred', 0)} deferred"
    )


# ---------------------------------------------------------------------------
# CLI (standalone / backfill)
# ---------------------------------------------------------------------------


def _parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--requests", action="append", default=[], help="Cloud Logging JSON (repeatable)"
    )
    ap.add_argument("--csv", action="append", default=[], help="traffic-log.csv (repeatable)")
    ap.add_argument("--cache", required=True, help="visitor-org-cache.json to read and rewrite")
    ap.add_argument("--asn", help="DB-IP ASN-lite CSV")
    ap.add_argument("--max-lookups", type=int, default=400)
    ap.add_argument("--title", default="Visiting organisations")
    ap.add_argument("--out-md", required=True)
    ap.add_argument("--out-json", required=True)
    return ap.parse_args(argv)


def main(argv=None) -> int:
    a = _parse_args(argv)
    activity: dict = defaultdict(_new_activity)
    sources = 0
    for p in a.requests:
        activity_from_entries(json.loads(Path(p).read_text(encoding="utf-8")), activity)
        sources += 1
    for p in a.csv:
        activity_from_csv(p, activity)
        sources += 1
    asn_db = _td.load_asn(a.asn) if a.asn else None
    asn_org = (lambda ip: asn_db.lookup(ip)[0]) if asn_db else None
    cache = load_cache(a.cache)
    now = dt.datetime.now(dt.UTC)
    by_activity = sorted(
        (ip for ip, act in activity.items() if act["views"] > 0),
        key=lambda ip: -activity[ip]["views"],
    )
    stats = resolve(by_activity, cache, asn_org=asn_org, now=now, max_lookups=a.max_lookups)
    section = aggregate(activity, cache)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    seen_days = sorted({d for act in activity.values() for d in act["days"]})
    span = f"{seen_days[0]} to {seen_days[-1]}" if seen_days else "no dated visits"
    md = [
        f"# insider-intel {a.title.lower()}",
        "",
        f"Generated {stamp}. Visits from {span}, read from {sources} log source(s). "
        f"Lookups this run: {stats.get('looked_up', 0)} new, {stats.get('cached', 0)} from cache"
        + (f", {stats['deferred']} deferred to the next run" if stats.get("deferred") else "")
        + ".",
        "",
    ]
    md += render_markdown(section, title=a.title)
    Path(a.out_md).write_text("\n".join(md) + "\n", encoding="utf-8")
    Path(a.out_json).write_text(
        json.dumps(
            {"generated_at": stamp, "sources": sources, "stats": stats, **section}, indent=1
        ),
        encoding="utf-8",
    )
    Path(a.cache).write_text(json.dumps(dump_cache(cache, stamp), indent=1), encoding="utf-8")
    print(summary_line(section, stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())

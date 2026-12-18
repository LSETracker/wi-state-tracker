"""One-time data probe for the WI State Tracker.

Fetches a few sample pages from public Wisconsin sources, honors robots.txt,
and writes what it finds to probe-output/ so we can design the real pipeline.
Read-only. Does not scrape anything robots.txt disallows.
"""
import json, os, time, urllib.request, urllib.robotparser, urllib.error
from urllib.parse import urlparse

UA = "WI-State-Tracker-probe (contact: lsetracker@yahoo.com)"
OUT = "probe-output"
os.makedirs(OUT, exist_ok=True)

TARGETS = [
    ("bill_ab105", "https://docs.legis.wisconsin.gov/2025/proposals/reg/asm/bill/ab105.json"),
    ("assembly_votes_list", "https://docs.legis.wisconsin.gov/2025/related/votes/assembly.json"),
    ("assembly_vote_34", "https://docs.legis.wisconsin.gov/2025/related/votes/assembly/av0034.json"),
    ("senate_votes_list", "https://docs.legis.wisconsin.gov/2025/related/votes/senate.json"),
    ("jfc_committee", "https://docs.legis.wisconsin.gov/2025/committees/joint/2920.json"),
    ("jfc_2023_motions", "https://docs.legis.wisconsin.gov/document/committee/2640.json"),
    ("assembly_committees", "https://docs.legis.wisconsin.gov/2025/committees/assembly.json"),
    ("assembly_legislators", "https://docs.legis.wisconsin.gov/2025/legislators/assembly.json"),
    ("acts_2025", "https://docs.legis.wisconsin.gov/2025/related/acts.json"),
    ("openbook_home", "https://openbook.wi.gov/Default.aspx"),
]

robots = {}
def allowed(url):
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": UA})
            txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
            rp.parse(txt.splitlines())
            robots[base] = (rp, "ok")
        except Exception as e:
            robots[base] = (None, f"robots.txt unreadable: {e}")
    rp, note = robots[base]
    if rp is None:
        return True, note
    return rp.can_fetch(UA, url), note

def keys_of(obj, depth=0):
    if isinstance(obj, dict):
        return {k: (keys_of(v, depth + 1) if depth < 1 else type(v).__name__) for k, v in list(obj.items())[:40]}
    if isinstance(obj, list):
        return [f"list of {len(obj)}", keys_of(obj[0], depth + 1) if obj else None]
    return type(obj).__name__

lines = ["# Probe summary", ""]
for name, url in TARGETS:
    ok, note = allowed(url)
    if not ok:
        lines.append(f"- **{name}**: SKIPPED, robots.txt disallows ({url})")
        continue
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,text/html"})
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            ctype = r.headers.get("Content-Type", "")
            code = r.status
    except urllib.error.HTTPError as e:
        lines.append(f"- **{name}**: HTTP {e.code} ({url})")
        time.sleep(2); continue
    except Exception as e:
        lines.append(f"- **{name}**: ERROR {e} ({url})")
        time.sleep(2); continue
    ext = "json" if "json" in ctype or url.endswith(".json") else "html"
    with open(f"{OUT}/{name}.{ext}", "wb") as f:
        f.write(body[:3_000_000])
    lines.append(f"- **{name}**: HTTP {code}, {len(body)} bytes, {ctype} ({url})")
    if ext == "json":
        try:
            lines.append("  - structure: `" + json.dumps(keys_of(json.loads(body)))[:1500] + "`")
        except Exception as e:
            lines.append(f"  - not valid JSON: {e}")
    else:
        text = body.decode("utf-8", "replace").lower()
        hits = [w for w in ("csv", "download", "export", "api", "xlsx") if w in text]
        lines.append(f"  - page mentions: {hits}")
    time.sleep(2)

with open(f"{OUT}/SUMMARY.md", "w") as f:
    f.write("\n".join(lines) + "\n")
print("\n".join(lines))


# ---- Self-check: parse the per-member vote table inside a roll call JSON ----
from html.parser import HTMLParser

class VoteTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.cur, self.cell, self.cls = [], None, None, ""
    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cur = []
        elif tag in ("td", "th") and self.cur is not None:
            self.cell, self.cls = "", dict(attrs).get("class", "") or ""
    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cur is not None and self.cell is not None:
            self.cur.append((self.cell.strip(), self.cls))
            self.cell = None
        elif tag == "tr" and self.cur is not None:
            self.rows.append(self.cur)
            self.cur = None

def check_vote(path):
    try:
        data = json.load(open(path))
    except Exception as e:
        return [f"- vote table check: could not read {path}: {e}"]
    vt = VoteTable()
    vt.feed(data.get("html_content", ""))
    col_counts, members = {}, []
    for row in vt.rows:
        idx = next((i for i, (_, c) in enumerate(row) if "name" in c), None)
        if idx is None:
            continue
        marks = [t for t, _ in row[:idx]]
        name = row[idx][0]
        party = row[idx + 1][0] if idx + 1 < len(row) else ""
        for i, m in enumerate(marks):
            if m:
                col_counts[i] = col_counts.get(i, 0) + 1
        members.append((name, party, marks))
    out = ["", "## Vote table self-check (assembly vote 34)",
           f"- summary line from JSON: `{data.get('content', '')[:200]}`",
           f"- members parsed: {len(members)}",
           f"- marks per column (column index: count): {col_counts}",
           f"- sample rows: {members[:5]}"]
    return out

vote_file = f"{OUT}/assembly_vote_34.json"
if os.path.exists(vote_file):
    extra = check_vote(vote_file)
    with open(f"{OUT}/SUMMARY.md", "a") as f:
        f.write("\n".join(extra) + "\n")
    print("\n".join(extra))

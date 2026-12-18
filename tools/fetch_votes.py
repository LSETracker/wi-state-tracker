"""Collect Wisconsin Legislature roll-call votes from docs.legis.wisconsin.gov.

Read-only. Honors robots.txt, identifies itself, waits between requests, retries
temporary errors, and keeps what it already collected so reruns are small.
Writes:
  data/votes/<id>.json     one file per roll call, with every member's vote
  data/votes-<session>.json  compact list for the site, newest first
  data/index.json          sessions available and counts
  data/status.json         when it ran and any problems
"""
import json, os, re, sys, time, urllib.request, urllib.robotparser, urllib.error
from datetime import datetime, timezone
from urllib.parse import urlparse
from bs4 import BeautifulSoup

BASE = "https://docs.legis.wisconsin.gov"
UA = "WI-State-Tracker (contact: lsetracker@yahoo.com)"
SESSIONS = [2025, 2023]
HOUSES = ["assembly", "senate"]
PREFIX = {"assembly": "av", "senate": "sv"}
DELAY = 2.5
REFRESH_LAST = 5
DATA = "data"
PARSER = {"assembly": 1, "senate": 2}
MAX_MINUTES = float(os.environ.get("MAX_MINUTES", "100"))
START = time.time()

_robots = {}
errors = []


def allowed(url):
    p = urlparse(url)
    base = p.scheme + "://" + p.netloc
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": UA})
            txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
            rp.parse(txt.splitlines())
            _robots[base] = rp
        except Exception:
            _robots[base] = None
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(UA, url)


class Halt(Exception):
    pass


fails_in_a_row = 0
MAX_FAILS = 6
pauses = 0
MAX_PAUSES = 2
PAUSE_SECONDS = 600


def get_json(url):
    global fails_in_a_row, pauses
    if not allowed(url):
        errors.append("robots.txt disallows " + url)
        return None
    last = ""
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=25) as r:
                data = json.loads(r.read())
            fails_in_a_row = 0
            time.sleep(DELAY)
            return data
        except urllib.error.HTTPError as e:
            if e.code == 404:
                fails_in_a_row = 0
                time.sleep(DELAY)
                return None
            try:
                body = e.read(200).decode("utf-8", "replace").replace("\n", " ").strip()
            except Exception:
                body = ""
            last = "HTTP %s retry-after=%s server=%s body=%s" % (e.code, e.headers.get("Retry-After"), e.headers.get("Server"), body)
        except Exception as e:
            last = type(e).__name__ + ": " + str(e)[:150]
        time.sleep(5)
    errors.append("failed (%s): %s" % (last, url))
    fails_in_a_row += 1
    if fails_in_a_row >= MAX_FAILS:
        if pauses < MAX_PAUSES:
            pauses += 1
            errors.append("server not answering, pausing %d minutes (pause %d of %d)" % (PAUSE_SECONDS // 60, pauses, MAX_PAUSES))
            print(errors[-1], flush=True)
            time.sleep(PAUSE_SECONDS)
            fails_in_a_row = 0
        else:
            errors.append("stopped early: the server kept refusing us after %d pauses" % MAX_PAUSES)
            raise Halt()
    return None


def num(pattern, text):
    m = re.search(pattern, text)
    return int(m.group(1)) if m else None



def load_roster(session, house):
    """Map LAST NAME (upper case) to party letter for one chamber, cached on disk."""
    path = "%s/roster-%d-%s.json" % (DATA, session, house)
    if os.path.exists(path):
        return json.load(open(path))
    lst = get_json("%s/%d/legislators/%s.json" % (BASE, session, house))
    roster = {}
    if lst:
        for kid in lst.get("children") or []:
            pid = kid.rsplit("/", 1)[-1]
            rec = get_json(BASE + kid + ".json")
            if not rec:
                continue
            for r in rec.get("related_legislators") or []:
                if str(r.get("profile_id")) == pid:
                    nm = re.sub(r"^(Senator|Representative)\s+", "", r.get("name") or "").strip().upper()
                    pt = (r.get("party") or "")[:1].upper()
                    roster[nm] = "" if nm in roster else pt
    if roster:
        json.dump(roster, open(path, "w"), indent=0)
    return roster


def parse_senate_names(soup, roster):
    """Senate pages list last names under AYES / NAYS / NOT VOTING headings."""
    members = []
    codes = (("AYES", "A"), ("NAYS", "N"), ("NOES", "N"), ("NOT VOTING", "NV"))
    for td in soup.find_all("td", class_="vote-count"):
        label = td.get_text(" ", strip=True).upper()
        code = next((c for k, c in codes if label.startswith(k)), None)
        nxt = td.find_next_sibling("td")
        if not code or not nxt:
            continue
        for cell in nxt.select("table.senate-names td"):
            name = cell.get_text(" ", strip=True)
            if name:
                members.append([name.title(), roster.get(name.upper(), ""), code])
    return members


def parse_vote(v, session, house, roster=None):
    html = v.get("html_content") or ""
    soup = BeautifulSoup(html, "html.parser")
    for s in soup("style"):
        s.decompose()
    flat = re.sub(r"\s+", " ", soup.get_text(" "))

    ayes = num(r"AYES\s*-\s*(\d+)", flat)
    noes = num(r"(?:NAYS|NOES)\s*-\s*(\d+)", flat)
    nv = num(r"NOT VOTING\s*-\s*(\d+)", flat)
    paired = num(r"PAIRED\s*-\s*(\d+)", flat)

    label, author, title, question = "", "", "", v.get("status") or ""
    for p in soup.find_all("p"):
        t = p.get_text(" ")
        if p.find("b") and ("BY " in t or p.find("b").get_text(strip=True)):
            lines = [x.strip() for x in p.get_text("\n").split("\n") if x.strip()]
            if len(lines) >= 2 and p.find("b"):
                label = lines[0]
                bi = next((i for i, x in enumerate(lines) if x.startswith("BY ")), None)
                question = lines[-1] if lines[-1] != label else question
                if bi is not None:
                    author = lines[bi][3:].strip()
                    title = " ".join(lines[bi + 1:-1])
                else:
                    title = " ".join(lines[1:-1])
                break

    date_iso = None
    m = re.search(r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+([A-Z][a-z]+ \d{1,2}, \d{4})", flat)
    if m:
        ds = m.group(1)
        tm = re.search(r"(\d{1,2}:\d{2} [AP]M)", flat[m.end():])
        try:
            if tm:
                date_iso = datetime.strptime(ds + " " + tm.group(1), "%B %d, %Y %I:%M %p").strftime("%Y-%m-%dT%H:%M")
            else:
                date_iso = datetime.strptime(ds, "%B %d, %Y").strftime("%Y-%m-%d")
        except ValueError:
            date_iso = None

    members = []
    table = soup.find("table")
    labels = ["A", "N", "NV"]
    if soup.find("td", class_="vote-count"):
        members = parse_senate_names(soup, roster or {})
    elif table:
        ths = [th.get_text(strip=True) for th in table.find_all("th")]
        if len(ths) >= 3 and all(ths[i] for i in range(3)):
            labels = ths[:3]
        for c in table.find_all("td", class_="name"):
            prev = [x.get_text(strip=True) for x in c.find_previous_siblings("td")][:3][::-1]
            if len(prev) < 3:
                continue
            nxt = c.find_next_sibling("td")
            party = nxt.get_text(strip=True) if nxt else ""
            if len(party) > 2:
                party = ""
            vote = None
            for lab, mk in zip(labels, prev):
                if mk:
                    vote = lab
            members.append([c.get_text(strip=True).title(), party, vote or "?"])

    vmap = {"A": "aye", "N": "no", "NV": "nv"}
    tally = {}
    party = {}
    for name, pt, vt in members:
        k = vmap.get(vt, "other")
        tally[k] = tally.get(k, 0) + 1
        d = party.setdefault(pt or "?", {"aye": 0, "no": 0, "nv": 0})
        if k in d:
            d[k] += 1
    ok = (tally.get("aye", 0) == ayes and tally.get("no", 0) == noes and tally.get("nv", 0) == (nv or 0)) if ayes is not None else False

    pi = v.get("proposal_info") or {}
    rel = (v.get("related_to") or [None])[0]
    num_ = v.get("number")
    vid = "%s-%s-%s" % (session, house, num_)
    return {
        "id": vid,
        "session": session,
        "house": house.title(),
        "number": num_,
        "bill": pi.get("name") or label.replace(" ", ""),
        "label": label,
        "author": author.title(),
        "title": title.capitalize() if title.isupper() else title,
        "question": question.title(),
        "date": date_iso,
        "posted": (v.get("modify_date") or "")[:10],
        "ayes": ayes, "noes": noes, "nv": nv, "paired": paired,
        "party": party,
        "ok": ok,
        "bill_url": (BASE + "/document/" + rel) if rel else None,
        "source": "%s/%s/related/votes/%s/%s%04d" % (BASE, session, house, PREFIX[house], int(num_ or 0)),
        "parser": PARSER[house],
        "members": members,
    }


fetched = 0


def run_sessions(only):
    global fetched
    for session in SESSIONS:
        if only and str(session) not in only:
            continue
        for house in HOUSES:
            roster = load_roster(session, house) if house == "senate" else None
            lst = get_json("%s/%d/related/votes/%s.json" % (BASE, session, house))
            if not lst:
                continue
            kids = lst.get("children") or []
            for idx, path in enumerate(kids):
                n = path.rsplit("/", 1)[-1][2:]
                vid = "%d-%s-%d" % (session, house, int(n))
                fpath = "%s/votes/%s.json" % (DATA, vid)
                recent = idx >= len(kids) - REFRESH_LAST
                if os.path.exists(fpath) and not recent:
                    try:
                        if json.load(open(fpath)).get("parser", 1) >= PARSER[house]:
                            continue
                    except Exception:
                        pass
                if time.time() - START > MAX_MINUTES * 60:
                    if not errors or errors[-1] != "time budget reached, rerun to continue":
                        errors.append("time budget reached, rerun to continue")
                    continue
                v = get_json(BASE + path + ".json")
                if not v:
                    continue
                rec = parse_vote(v, session, house, roster)
                json.dump(rec, open(fpath, "w"), separators=(",", ":"))
                fetched += 1
                if fetched % 50 == 0:
                    print("fetched", fetched, "so far", flush=True)


def finish():
    """Build the site's lists from the per-vote files on disk, so partial runs never lose data."""
    by_session = {}
    for name in sorted(os.listdir(DATA + "/votes")):
        if not name.endswith(".json"):
            continue
        r = json.load(open(DATA + "/votes/" + name))
        by_session.setdefault(r["session"], []).append({k: r[k] for k in r if k != "members"})
    summary = {}
    for session, slim in by_session.items():
        slim.sort(key=lambda r: ((r.get("date") or r.get("posted") or ""), r["house"], r["number"] or 0), reverse=True)
        json.dump({"session": session, "votes": slim}, open("%s/votes-%d.json" % (DATA, session), "w"), separators=(",", ":"))
        summary[str(session)] = {"votes": len(slim), "count_mismatch": sum(1 for r in slim if not r["ok"])}
        print("session", session, summary[str(session)], flush=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if summary:
        json.dump({"updated": now, "sessions": summary}, open(DATA + "/index.json", "w"), indent=1)
    json.dump({"updated": now, "fetched_this_run": fetched, "problems": errors[:50]}, open(DATA + "/status.json", "w"), indent=1)
    print("done. fetched", fetched, "problems", len(errors))
    for e in errors[:20]:
        print(e)


def main():
    os.makedirs(DATA + "/votes", exist_ok=True)
    only = sys.argv[1:]  # optional: limit e.g. "2025"
    try:
        run_sessions(only)
    except Halt:
        pass
    finish()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Export the project's CSVs into the data files the static site reads.

Reads only (never writes) the uploaded dossier files and the consolidated layer:
  ../../Nvidia scandals events.csv, ../../Nvidia scandals themes.csv
  ../../consolidated/proposed-events-combined.csv, edges-combined.csv,
  do-not-draw.csv, contradictions.csv, actors-new.csv
plus the site's own hand-kept files in ../data-src/ (actor groups, aliases).

Writes only into ../data/:
  data.js            window.NV_DATA = {...}  (what index.html loads; works from file:// too)
  *.json             the same pieces as plain JSON, for reuse
  build-report.json  rules check: what was excluded and why

Run:  python3 site/build/export_data.py      (from the project folder)
  or: python3 build/export_data.py --root /path/to/project-files   (from a repo holding only the site)
Re-run it whenever the consolidated layer is rebuilt.

Hard rules enforced here (the page enforces nothing on its own):
  * edges with status 'withdrawn' are never exported as drawable
  * any edge between a pair on the do-not-draw list is never exported as drawable
  * the optional 'shared events' layer never links a do-not-draw pair, in any form
  * dollar amounts are passed through one by one with their kind; nothing is summed
  * the two men named Chang stay separate (checked, build fails if merged)
"""
import csv, json, re, sys, os, datetime
from collections import defaultdict, Counter

import argparse
HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
_ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
_ap.add_argument("--root", default=os.path.dirname(SITE),
                 help="project folder holding 'Nvidia scandals events.csv' and consolidated/ (default: the folder above site/)")
ROOT = os.path.abspath(_ap.parse_args().root)
CONS = os.path.join(ROOT, "consolidated")
SRC = os.path.join(SITE, "data-src")
OUT = os.path.join(SITE, "data")

GRADES = ["DOC", "REP", "INF", "SPEC"]


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def split_list(s):
    return [x.strip() for x in (s or "").split(";") if x.strip()]


report = {"warnings": [], "excluded_edges": [], "do_not_draw_resolution": [],
          "aliases_used": Counter(), "amounts": []}


def warn(msg):
    report["warnings"].append(msg)
    print("WARNING:", msg, file=sys.stderr)


# ---------------------------------------------------------------- actors
groups_rows = read_csv(os.path.join(SRC, "actor-groups.csv"))
actor_meta = {r["actor"]: r for r in groups_rows}
alias = {r["as_written"]: r["node"] for r in read_csv(os.path.join(SRC, "aliases.csv"))}
new_actor_notes = {}
p = os.path.join(CONS, "actors-new.csv")
if os.path.exists(p):
    for r in read_csv(p):
        if r.get("note"):
            new_actor_notes[r["actor"]] = r["note"]


def read_opt(name):
    p = os.path.join(SRC, name)
    return read_csv(p) if os.path.exists(p) else []


display = {r["id"]: r["label"] for r in read_opt("display-names.csv")}
sentences = {r["edge_id"]: r["sentence"] for r in read_opt("edge-sentences.csv")}
glossary = [{"term": r["term"], "meaning": r["meaning"]} for r in read_opt("glossary.csv")]

# Public wording (hand-kept). The public page shows these; the original research
# wording stays in each record's "research" field, which the page never displays.
public_ev = {r["id"]: r for r in read_opt("public-events.csv")}
public_cx = {r["cx_id"]: r for r in read_opt("public-contradictions.csv")}
public_edge_note = {r["edge_id"]: r["note"] for r in read_opt("public-edge-notes.csv")}
public_family = {r["entity"]: r for r in read_opt("public-family.csv")}

# Source lines: research shorthand turned into plain words. Applied only when a
# record has no hand-written public source.
_SRC_RULES = [
    (re.compile(r"\s*\(original report gap #\d+\)"), ""),
    (re.compile(r"\s*[;,]?\s*\((?:via )?original report\)"), ""),
    (re.compile(r"\s*;\s*original report\b"), ""),
    (re.compile(r"^\s*Reporting summarized in original report\s*$"), "News reports (outlet not recorded in our research file)"),
    (re.compile(r"^\s*Reporting\s*$"), "News reports (outlet not recorded in our research file)"),
    (re.compile(r"^\s*Reporting\s*;\s*"), "News reports; "),
    (re.compile(r"\s*\[(?:DOC|REP|INF|SPEC)[^\]]*\]"), ""),
    (re.compile(r"\bLongscribe\s+(\d+:\d\d)(?:-\d+:\d\d)?"), r"machine transcript of the hearing video (Longscribe), at \1"),
    (re.compile(r"\bCBS\s+(\d{1,2}:\d\d)(?:-\d{1,2}:\d\d)?\s*([ap])m\b"), r"CBS live blog (\1 \2.m.)"),
    (re.compile(r"\bTechPolicy\.Press auto-generated transcript\b"), "TechPolicy.Press automatic transcript"),
    (re.compile(r"¶¶\s*"), "paragraphs "), (re.compile(r"¶\s*"), "paragraph "),
    (re.compile(r"\(Doc\. (\d+)\)"), r"(court document \1)"),
    (re.compile(r"\bWSJ\b"), "The Wall Street Journal"), (re.compile(r"\bNYT\b"), "The New York Times"),
    (re.compile(r"\bFT\b"), "Financial Times"), (re.compile(r"\bWaPo\b"), "The Washington Post"),
    (re.compile(r"\bSCMP\b"), "South China Morning Post"), (re.compile(r"\bOCA\b"), "OpenClassActions"),
    (re.compile(r"\bFR (\d{4}-\d+)"), r"Federal Register \1"),
]


_OUTLETS = [(re.compile(r"\bWSJ\b"), "The Wall Street Journal"), (re.compile(r"\bNYT\b"), "The New York Times"),
            (re.compile(r"\bWaPo\b"), "The Washington Post"), (re.compile(r"\bSCMP\b"), "South China Morning Post")]


def plain_outlets(s):
    """Spell out newspaper abbreviations in text that has no hand-written public version."""
    for rx, rep in _OUTLETS:
        s = rx.sub(rep, s or "")
    return re.sub(r"\b([Tt]he) The (Wall|New|Washington)", r"\1 \2", s)


def plain_source(s):
    s = s or ""
    for rx, rep in _SRC_RULES:
        s = rx.sub(rep, s)
    return re.sub(r"\s{2,}", " ", s).strip(" ;,")


def canon(name):
    name = name.strip()
    if name in alias:
        report["aliases_used"][f"{name} -> {alias[name]}"] += 1
        return alias[name]
    return name


# ---------------------------------------------------------------- themes
themes = [{"id": r["theme_id"], "name": r["theme_name"], "definition": r["definition"]}
          for r in read_csv(os.path.join(ROOT, "Nvidia scandals themes.csv"))]
# themes used by newer rows but not in the uploaded themes file get plain names from data-src
_tids = {t["id"] for t in themes}
themes += [{"id": r["theme_id"], "name": r["theme_name"], "definition": r["definition"]}
           for r in read_opt("theme-names.csv") if r["theme_id"] not in _tids]

# ---------------------------------------------------------------- events
def norm_grade(g):
    g = (g or "").strip().upper()
    if g not in GRADES:
        warn(f"unknown grade {g!r}")
    return g


def make_event(r, origin, key=None):
    amt = None
    raw_amt = (r.get("amount_usd_billions") or "").strip()
    if raw_amt:
        kind = (r.get("amount_kind") or "").strip()
        amt = {"usd_billions": float(raw_amt), "kind": kind or None}
        report["amounts"].append({"id": r["id"], "usd_billions": float(raw_amt),
                                  "kind": kind or "not stated in source row"})
    pub = public_ev.get(key or r["id"], {})
    if amt is not None and pub.get("amount_kind"):
        amt["research_kind"] = amt["kind"]
        amt["kind"] = pub["amount_kind"]
    raw_contested = (r.get("contested", "").strip().upper() == "Y")
    label = (pub.get("label") or "").strip()
    if raw_contested and not label:
        warn(f"event {r['id']} is marked contested but has no label in data-src/public-events.csv")
        label = "contested"
    return {
        "id": r["id"], "date": r["date"], "precision": r.get("date_precision", ""),
        "thread": r.get("thread", ""), "type": r.get("event_type", ""),
        "title": pub.get("title") or plain_outlets(r["title"]), "desc": pub.get("text") or plain_outlets(r["description"]),
        "label": label, "label_text": pub.get("label_text", ""), "label_cx": pub.get("cx", ""),
        "research": {"title": r["title"], "desc": r["description"], "source": r.get("source", ""),
                     "contested": raw_contested, "source_thread": r.get("source_thread", ""),
                     "proposal_type": r.get("proposal_type", ""), "flag": r.get("consolidation_flag", ""),
                     "note": r.get("thread_note", ""), "from": origin},
        "actors": [canon(a) for a in split_list(r["actors"])],
        "actors_as_written": split_list(r["actors"]),
        "themes": split_list(r["themes"]), "amount": amt,
        "grade": norm_grade(r["confidence"]),
        "contested": label == "contested", "caveat": label == "caveat",
        "source": pub.get("source") or plain_source(r.get("source", "")), "url": r.get("source_url", ""),
        "origin": origin,
        "modifies": r.get("modifies_id", ""),
        "related": split_list(r.get("related_ids", "")),
        "status": r.get("status", "") or ("dossier" if origin == "dossier" else "active"),
        "superseded_by": r.get("superseded_by", ""),
    }


events = {}
for r in read_csv(os.path.join(ROOT, "Nvidia scandals events.csv")):
    events[r["id"]] = make_event(r, "dossier")

upgrades = {}  # proposals that reuse an existing E id
for r in read_csv(os.path.join(CONS, "proposed-events-combined.csv")):
    if r["id"] in events and events[r["id"]]["origin"] == "dossier":
        # a newer source for a row in the original file; its public wording is keyed "<id>~upgrade"
        upgrades[r["id"]] = make_event(r, "proposed", key=r["id"] + "~upgrade")
        continue
    ev = make_event(r, "proposed")
    if ev["id"] in events:
        warn(f"duplicate proposed id {ev['id']}")
    events[ev["id"]] = ev

# extra thread folders not yet in the consolidated layer (read-only)
for extra in ():  # every thread folder now flows through consolidated/
    ep = os.path.join(ROOT, extra)
    if os.path.exists(ep):
        for r in read_csv(ep):
            r.setdefault("source_thread", extra.split("/")[0])
            r["source_thread"] = r.get("source_thread") or extra.split("/")[0]
            ev = make_event(r, "proposed")
            if ev["id"] in events:
                warn(f"duplicate id {ev['id']} in {extra}")
                continue
            events[ev["id"]] = ev

for eid, up in upgrades.items():
    events[eid]["proposed_upgrade"] = up
for ev in list(events.values()):
    m = ev.get("modifies")
    if m and m in events and m != ev["id"]:
        events[m].setdefault("modified_by", []).append(ev["id"])

_tids = {t["id"] for t in themes}
for _t in sorted({t for ev in events.values() for t in ev["themes"]} - _tids):
    warn(f"theme {_t} has no name in data-src/theme-names.csv")

# ---------------------------------------------------------------- nodes
event_count = Counter()
for ev in events.values():
    if ev["status"] == "superseded":
        continue
    for a in set(ev["actors"]):
        event_count[a] += 1

edges_raw = read_csv(os.path.join(CONS, "edges-combined.csv"))
edge_names = set()
for e in edges_raw:
    for side in ("source", "target"):
        for n in split_list(e[side]):
            edge_names.add(canon(n))

all_names = set(event_count) | edge_names
nodes = {}
for n in sorted(all_names):
    meta = actor_meta.get(n)
    if not meta:
        warn(f"actor not in data-src/actor-groups.csv, grouped as 'other': {n}")
        meta = {"group": "other", "kind": "", "note": ""}
    note = meta.get("note") or new_actor_notes.get(n, "")
    nodes[n] = {"id": n, "group": meta["group"], "kind": meta.get("kind", ""),
                "label": display.get(n, n),
                "note": meta.get("public_note") or note, "research_note": note,
                "events": event_count.get(n, 0), "not_drawn": []}

# Two-Changs check: only one person named Chang is a node, and it is the SDNY co-defendant.
changs = [n for n in nodes if re.search(r"\bChang\b", n) and nodes[n]["kind"] == "person"]
if changs != ["Steven Chang"]:
    sys.exit(f"RULE FAILURE: person nodes named Chang = {changs}; expected only Steven Chang (SDNY)")

# ---------------------------------------------------------------- do-not-draw
server_maker_companies = [n for n, m in nodes.items() if m["group"] == "server_makers" and m["kind"] == "company"]
DND_PHRASES = {
    "HIT": ["Harbin Institute of Technology"],
    "any server maker": server_maker_companies,
    "Russian or Iranian weapons": ["Russia (armed forces)", "Russia", "Iran", "IRGC", "Houthis"],
    "Malaysia": [], "Singapore data centers": [],
    "Malaysia / Singapore data centers": ["Megaspeed International", "Speedmatrix", "Swiftdata", "DayOne"],
    "Jetson modules in weapons": ["Nvidia Jetson Orin (product)", "Leetop"],
    "Kistenmacher case": ["Mark Kistenmacher"],
    "Bihan case": ["Withida Bihan"],
    "PLA": [], "Kang Wei data centers": ["Kang Wei"],
}
# phrases that describe something narrower than the node (a relation, not the whole pair)
DND_QUALIFIED_PHRASES = {"Kang Wei data centers", "Jetson modules in weapons"}


def resolve_side(text):
    """Return (nodes, qualified). qualified=True when the text narrows the relation
    (a parenthetical that isn't part of a node name, or a phrase that isn't a node)."""
    t = text.strip()
    if canon(t) in nodes:
        return [canon(t)], False
    if t in DND_PHRASES:
        return list(DND_PHRASES[t]), t in DND_QUALIFIED_PHRASES
    stripped = re.sub(r"\s*\([^)]*\)", "", t).strip()
    qualified = stripped != t
    if canon(stripped) in nodes:
        return [canon(stripped)], qualified
    if stripped in DND_PHRASES:
        return list(DND_PHRASES[stripped]), qualified
    out = []
    for part in re.split(r"\s*/\s*|;", stripped):
        part = part.strip()
        if not part:
            continue
        if canon(part) in nodes:
            out.append(canon(part))
        elif part in DND_PHRASES:
            out.extend(DND_PHRASES[part])
            if part in DND_QUALIFIED_PHRASES:
                qualified = True
        else:
            qualified = True  # part is a description, not a node
    return out, qualified


dnd_rows = read_csv(os.path.join(CONS, "do-not-draw.csv"))
dnd_class = {(r["source"], r["target"]): r for r in read_opt("dnd-classes.csv")}
lead_pairs = {}      # frozenset -> plain text: known but not proven; never a solid line, only the opt-in leads layer
pair_block = {}      # frozenset -> reason: blocks drawn edges AND shared-event links
coevent_block = {}   # frozenset -> reason: blocks shared-event links only
dnd_out = []
for i, r in enumerate(dnd_rows):
    s_nodes, s_q = resolve_side(r["source"])
    t_nodes, t_q = resolve_side(r["target"])
    cls = dnd_class.get((r["source"], r["target"]))
    if not cls:
        warn(f"do-not-draw row not classified in data-src/dnd-classes.csv, treated as ruled out: {r['source']} -> {r['target']}")
        cls = {"class": "ruled_out", "plain": r["why"]}
    level = "note only (no node on one side)"
    if s_nodes and t_nodes:
        level = "relation-level" if (s_q or t_q) else "pair-level"
    for a in s_nodes:
        for b in t_nodes:
            if a == b:
                continue
            k = frozenset((a, b))
            if level == "pair-level" and cls["class"] == "ruled_out":
                pair_block[k] = r["why"]
            elif level == "pair-level":
                lead_pairs[k] = cls["plain"]
            coevent_block[k] = r["why"]
    for n in set(s_nodes + t_nodes):
        nodes[n]["not_drawn"].append(i)
    row = {"i": i, "source": r["source"], "target": r["target"], "why": r["why"],
           "origin": r["origin"], "level": level, "source_nodes": s_nodes, "target_nodes": t_nodes,
           "class": cls["class"], "plain": cls["plain"]}
    dnd_out.append(row)
    report["do_not_draw_resolution"].append(row)

# ---------------------------------------------------------------- edges
id_re = re.compile(r"^[A-Z]{1,2}\d{3}$")
edges = []
excluded = []
unproven = []
for e in edges_raw:
    for s_raw in split_list(e["source"]):
        for t_raw in split_list(e["target"]):
            s, t = canon(s_raw), canon(t_raw)
            basis = split_list(e["basis"])
            rec = {
                "id": e["edge_id"] if (len(split_list(e["source"])) == 1 and len(split_list(e["target"])) == 1)
                else f'{e["edge_id"]}-{t.replace(" ", "")}',
                "source": s, "target": t,
                "as_written": f'{s_raw} -> {t_raw}' if (s != s_raw or t != t_raw) else "",
                "relation": e["relation"].replace("_", " "), "class": e["edge_class"],
                "start": e["start"], "end": e["end"], "grade": norm_grade(e["confidence"]),
                "basis_ids": [b for b in basis if id_re.match(b) and b in events],
                "basis_text": [plain_source(b) for b in basis if not (id_re.match(b) and b in events)],
                "status": e["status"], "origin": e["origin"],
                "note": public_edge_note.get(e["edge_id"], e["note"]), "research_note": e["note"],
                "contested": "contested" in e["status"],
                "dashed_by_origin": e["status"] == "proposed_dashed",
            }
            rec["sentence"] = sentences.get(rec["id"]) or sentences.get(e["edge_id"]) or ""
            if not rec["sentence"]:
                warn(f"no plain sentence for edge {rec['id']} in data-src/edge-sentences.csv")
            why = None
            if e["status"] == "withdrawn":
                why = "Withdrawn: " + (public_edge_note.get(e["edge_id"]) or (e["note"].split("WITHDRAWN:")[-1].strip() if "WITHDRAWN:" in e["note"] else e["note"]))
            elif frozenset((s, t)) in pair_block:
                why = "Ruled out: " + pair_block[frozenset((s, t))]
            if not why and frozenset((s, t)) in lead_pairs:
                rec["missing"] = lead_pairs[frozenset((s, t))]
                rec["unproven"] = True
                unproven.append(rec)
                continue
            if why:
                rec["excluded_reason"] = why
                excluded.append(rec)
                report["excluded_edges"].append({"id": rec["id"], "source": s, "target": t,
                                                 "relation": rec["relation"], "why": why})
            else:
                edges.append(rec)

# hand-written leads (known, not proven)
for r in read_opt("unproven-links.csv"):
    s, t = canon(r["source"]), canon(r["target"])
    for n in (s, t):
        if n not in nodes:
            sys.exit(f"unproven-links.csv names unknown actor {n}")
    if frozenset((s, t)) in pair_block:
        sys.exit(f"RULE FAILURE: lead {r['id']} {s} -> {t} is on the ruled-out list")
    basis = split_list(r["basis"])
    unproven.append({"id": r["id"], "source": s, "target": t, "sentence": r["sentence"], "missing": r["missing"],
                     "relation": "unproven lead", "class": "lead", "start": "", "end": "",
                     "grade": max((events[b]["grade"] for b in basis if b in events), key=GRADES.index, default="REP"),
                     "basis_ids": [b for b in basis if b in events], "basis_text": [b for b in basis if b not in events],
                     "status": "unproven", "origin": "site/data-src/unproven-links.csv", "note": "", "as_written": "",
                     "contested": False, "unproven": True})
for u in unproven:
    assert frozenset((u["source"], u["target"])) not in pair_block, u["id"]

# final guard: nothing drawable touches a pair-level block
for ed in edges:
    assert frozenset((ed["source"], ed["target"])) not in pair_block, ed["id"]

# ---------------------------------------------------------------- shared-event pairs (optional layer)
co = defaultdict(list)
blocked_co = Counter()
for ev in events.values():
    if ev["status"] in ("superseded", "debunk_log"):
        continue
    # background rows (everyday chips, household stakes) explain context; they never link actors
    if ev["thread"] in ("HOOKS", "STAKES"):
        continue
    acts = sorted(set(ev["actors"]))
    for i in range(len(acts)):
        for j in range(i + 1, len(acts)):
            k = frozenset((acts[i], acts[j]))
            if k in coevent_block or k in pair_block:
                blocked_co[" + ".join(sorted(k))] += 1
                continue
            co[(acts[i], acts[j])].append(ev["id"])
coevents = [{"a": a, "b": b, "events": ids} for (a, b), ids in sorted(co.items())]
report["shared_event_pairs_blocked"] = dict(blocked_co)

# ---------------------------------------------------------------- contradictions
cx = []
for r in read_csv(os.path.join(CONS, "contradictions.csv")):
    sides = [s for s in (r["side_a"], r["side_b"], r.get("side_c", "")) if s and s.strip()]
    st = r["status"]
    st_kind = ("resolved" if st.upper().startswith("RESOLVED") else
               "corrected" if "correct" in st.lower() and not st.lower().startswith("open") else
               "internal error" if "internal" in st.lower() else "open")
    pub = public_cx.get(r["cx_id"])
    if pub:
        psides = [x for x in (pub["side_a"], pub["side_b"], pub.get("side_c", "")) if x and x.strip()]
    else:
        warn(f"contradiction {r['cx_id']} has no public wording in data-src/public-contradictions.csv")
    cx.append({"id": r["cx_id"], "topic": pub["topic"] if pub else r["topic"],
               "sides": psides if pub else sides,
               "related": [x for x in split_list(r["related_ids"])],
               "status": pub["status"] if pub else st, "status_kind": st_kind,
               "public": not (pub and pub.get("visibility") == "research-only"),
               "research": {"topic": r["topic"], "sides": sides, "status": st, "origin": r["origin"]}})

# ---------------------------------------------------------------- write
# front door (hand-kept wording); every id it names must exist and be drawable
front = None
fp = os.path.join(SRC, "front-door.json")
if os.path.exists(fp):
    front = json.load(open(fp, encoding="utf-8"))
    edge_ids = {e["id"] for e in edges} | {u["id"] for u in unproven}
    cx_ids = {c["id"] for c in cx}
    for st in front.get("stakes", []):
        for i in st.get("events", []):
            if i not in events: warn(f"front door: unknown event {i}")
    for st in front.get("stakes", []):
        for i in st.get("note_events", []) + (st.get("callout") or {}).get("events", []):
            if i not in events: warn(f"front door: unknown event {i}")
    for g in (front.get("chips") or {}).get("groups", []):
        for it in g["items"]:
            for i in it.get("events", []):
                if i not in events: warn(f"front door chips: unknown event {i}")
    for q in front.get("questions", []):
        for stp in q["steps"]:
            for i in stp.get("events", []):
                if i not in events: warn(f"front door {q['id']}: unknown event {i}")
            for n in stp.get("nodes", []):
                if n not in nodes: warn(f"front door {q['id']}: unknown actor {n}")
            for i in stp.get("edges", []):
                if i not in edge_ids: warn(f"front door {q['id']}: edge {i} is not drawable")
            for i in stp.get("cx", []):
                if i not in cx_ids: warn(f"front door {q['id']}: unknown contradiction {i}")

# Trump family business ties: a reference table, tracked even where there is no Nvidia link.
# Never drawn as map lines from here (the drawable family edges come from trump/proposed-edges.csv).
family = []
_fp = os.path.join(ROOT, "trump/family-entities.csv")
if os.path.exists(_fp):
    for r in read_csv(_fp):
        f = {k: (r.get(k) or "").strip() for k in ("entity", "family_member", "role", "sector", "nvidia_link", "nvidia_link_type", "federal_action_reported", "confidence", "source", "source_url", "notes")}
        pf = public_family.get(f["entity"], {})
        f["research"] = {"source": f["source"], "notes": f["notes"]}
        if pf.get("notes"): f["notes"] = pf["notes"]
        f["source"] = pf.get("source") or plain_source(f["source"])
        family.append(f)
ev_list = sorted(events.values(), key=lambda e: (e["date"], e["id"]))
dates = [e["date"] for e in ev_list if e["date"]]
groups = [
    {"id": "nvidia", "name": "Nvidia, board & products"},
    {"id": "washington", "name": "Washington (executive & Congress)"},
    {"id": "courts", "name": "US courts & state officials"},
    {"id": "beijing", "name": "Beijing (PRC state bodies)"},
    {"id": "china_org", "name": "Chinese companies, labs & universities"},
    {"id": "intermediaries", "name": "Intermediaries & their owners"},
    {"id": "foreign_gov", "name": "Other governments & militaries"},
    {"id": "server_makers", "name": "Server & board makers"},
    {"id": "litigants", "name": "Litigants & lawyers"},
    {"id": "market", "name": "Customers, investors, firms & media"},
    {"id": "other", "name": "Not yet grouped"},
]
data = {
    "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    "date_range": [min(dates), max(dates)],
    "grades": GRADES, "groups": groups, "themes": themes,
    "family": family,
    "nodes": list(nodes.values()), "edges": edges, "excluded_edges": excluded, "unproven": unproven,
    "coevents": coevents, "events": ev_list, "contradictions": cx,
    "do_not_draw": dnd_out, "glossary": glossary, "front": front,
}
report["aliases_used"] = dict(report["aliases_used"])
report["counts"] = {
    "events_total": len(ev_list),
    "events_dossier": sum(1 for e in ev_list if e["origin"] == "dossier"),
    "events_proposed": sum(1 for e in ev_list if e["origin"] == "proposed"),
    "proposed_upgrades_attached_to_dossier_rows": len(upgrades),
    "nodes": len(nodes), "edges_drawable": len(edges), "edges_excluded": len(excluded), "unproven_leads": len(unproven),
    "shared_event_pairs": len(coevents), "contradictions": len(cx), "do_not_draw_rows": len(dnd_out),
}
data["report"] = report

# Public-safe text: the site is published, so local file paths and the editor's
# name (from internal working notes) are replaced before anything is written.
_SCRUB = [
    (re.compile(r"/mnt/project-files/uploads/hearth/\s*\((?:Stephanie's|[^,()]*?)\s*(?:SDNY\s+)?uploads?,\s*"), "Court docket copy ("),
    (re.compile(r"/mnt/project-files/[^\s\"')]*"), "project file"),
    (re.compile(r"\bStephanie's\b"), "the editor's"),
    (re.compile(r"\bStephanie\b"), "the editor"),
]
def _scrub(v):
    if isinstance(v, str):
        for rx, rep in _SCRUB:
            v = rx.sub(rep, v)
        return v
    if isinstance(v, list):
        return [_scrub(x) for x in v]
    if isinstance(v, dict):
        return {k: _scrub(x) for k, x in v.items()}
    return v
data = _scrub(data)
report = data["report"]

os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, "data.js"), "w", encoding="utf-8") as f:
    f.write("/* Generated by build/export_data.py. Do not edit by hand. */\n")
    f.write("window.NV_DATA = ")
    json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    f.write(";\n")
for key in ("nodes", "edges", "excluded_edges", "unproven", "events", "contradictions", "do_not_draw", "coevents", "themes", "family"):
    with open(os.path.join(OUT, f"{key.replace('_', '-')}.json"), "w", encoding="utf-8") as f:
        json.dump(data[key], f, ensure_ascii=False, indent=1)
with open(os.path.join(OUT, "build-report.json"), "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=1)

print(json.dumps(report["counts"], indent=1))
print(f"{len(report['warnings'])} warnings; {len(excluded)} edges excluded from drawing")

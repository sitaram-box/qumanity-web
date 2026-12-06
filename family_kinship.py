"""Kinship engine (2026-12-02, Family Tree overhaul Step 2): ONE walk of the family graph from the
signed-in viewer's own node, giving every reachable person a PATH (how they are related) and every
reachable unit a viewer-relative NAME ("My Parents", "Spouse's Parents", "Paternal Grandparents").

Replaces family_core._relationship_bucket()'s fixed, per-person, 3-hop bucket walk (10-30 queries
for EACH person or group shown) with a single breadth-first walk per request whose result every
display call site shares -- so a Profile Card's "Father" and a unit card's "My Parents" can never
disagree, and a screen with many cards costs a fixed handful of queries, not one walk per card.

The graph (read-only -- this module never writes anything):
  - A person is a family_nodes row. A unit is a family_groups row (a couple: husband_node_id,
    wife_node_id). A person's BIRTH unit is the earliest unit they are a plain (non-founder) member
    of in family_group_nodes -- the exact rule family_core._find_parents_group_for_node() uses --
    falling back to the husband_/wife_parent_group_id column of a unit they found.
  - Three moves: P (up to a parent: a founder of the person's birth unit), C (down to a child: a
    plain member of a unit the person founds, whose own birth unit IS that unit), S (across to a
    spouse: the other founder of a unit the person founds).

Path rules (what keeps labels honest rather than clever):
  - A path is [S] P* C* [S] [P]: an optional spouse step first (the spouse's side of the family),
    then straight up, then straight down, then an optional spouse step (a relative's husband/wife),
    and -- only after that trailing spouse step -- one optional P (a sibling's or child's in-laws).
  - Never P right after S except as that final in-law step, and never S right after P: a parent's
    spouse in a DIFFERENT unit is never guessed to be a step-parent (the tree can hold two
    unreconciled units for the same person -- see family_core.link_node_to_user()).
  - Turning from up to down (P then C) only goes back down through the SAME unit the walk came up
    through: siblings, uncles and cousins are full-blood only; a parent's children from a different
    unit are not labelled (same unreconciled-duplicate reason as above).
  - Limits: at most MAX_UP generations up, MAX_DOWN generations below the viewer, MAX_STEPS moves.
  - Shortest path wins; ties prefer fewer spouse steps (blood first), then the father's side.

Labels are English only for now (owner decision 2026-12-02); every label also comes with a
structured `relation` dict so a later Hindi layer (Chacha, Bua, Mama, Mausi...) can render its own
words from the same facts. family_groups.name (the stored surname-code name) is never shown to a
signed-in member any more -- it stays the internal/admin label only.
"""
from __future__ import annotations

MAX_UP = 4      # great-great-grandparents
MAX_DOWN = 3    # great-grandchildren
MAX_STEPS = 6

_CHUNK = 400    # stay well under SQLite's 999-parameter limit


def _chunks(items):
    items = list(items)
    for i in range(0, len(items), _CHUNK):
        yield items[i:i + _CHUNK]


class _Graph:
    """Lazily loaded slice of the family graph -- only the nodes/units the walk actually reaches,
    fetched in batches per BFS level (never the whole table, never one query per person)."""

    def __init__(self, conn):
        self.conn = conn
        self.units = {}            # group_id -> row dict
        self.node_units = {}       # node_id -> [(group_id, added_at)] from family_group_nodes
        self.founded = {}          # node_id -> [group_id] units this node founds
        self.unit_members = {}     # group_id -> [node_id] from family_group_nodes
        self.gender = {}           # node_id -> 'male'|'female'|'both'|None (live users.gender once claimed)
        self.first_name = {}       # node_id -> first name (live users.name once claimed)
        self._loaded_nodes = set()

    def _load_units(self, group_ids):
        missing = [g for g in group_ids if g and g not in self.units]
        for chunk in _chunks(missing):
            marks = ",".join("?" * len(chunk))
            for r in self.conn.execute(f"SELECT * FROM family_groups WHERE id IN ({marks})", chunk):
                self.units[r["id"]] = dict(r)

    def load_nodes(self, node_ids):
        todo = [n for n in node_ids if n and n not in self._loaded_nodes]
        if not todo:
            return
        self._loaded_nodes.update(todo)
        for n in todo:
            self.node_units.setdefault(n, [])
            self.founded.setdefault(n, [])
        for chunk in _chunks(todo):
            marks = ",".join("?" * len(chunk))
            for r in self.conn.execute(
                f"""SELECT fn.id, fn.gender AS node_gender, fn.display_name, fn.claimed_user_id,
                           u.gender AS user_gender, u.name AS user_name
                    FROM family_nodes fn LEFT JOIN users u ON u.id = fn.claimed_user_id
                    WHERE fn.id IN ({marks})""", chunk,
            ):
                self.gender[r["id"]] = (r["user_gender"] if r["claimed_user_id"] else None) or r["node_gender"]
                name = (r["user_name"] if r["claimed_user_id"] and r["user_name"] else r["display_name"]) or ""
                self.first_name[r["id"]] = name.split()[0] if name.split() else ""
            for r in self.conn.execute(
                f"SELECT group_id, node_id, added_at FROM family_group_nodes WHERE node_id IN ({marks})", chunk,
            ):
                self.node_units[r["node_id"]].append((r["group_id"], r["added_at"] or ""))
            for r in self.conn.execute(
                f"SELECT * FROM family_groups WHERE husband_node_id IN ({marks}) OR wife_node_id IN ({marks})",
                chunk + chunk,
            ):
                self.units[r["id"]] = dict(r)
                for col in ("husband_node_id", "wife_node_id"):
                    if r[col] in self.founded and r["id"] not in self.founded[r[col]]:
                        self.founded[r[col]].append(r["id"])
        self._load_units({g for n in todo for g, _ in self.node_units[n]})
        # Parent-group columns of founded units -- the fallback birth-unit source below.
        self._load_units({self.units[g][c] for n in todo for g in self.founded[n]
                          for c in ("husband_parent_group_id", "wife_parent_group_id")})

    def load_unit_members(self, group_ids):
        missing = [g for g in group_ids if g and g not in self.unit_members]
        for g in missing:
            self.unit_members[g] = []
        for chunk in _chunks(missing):
            marks = ",".join("?" * len(chunk))
            for r in self.conn.execute(
                f"SELECT group_id, node_id FROM family_group_nodes WHERE group_id IN ({marks})", chunk,
            ):
                self.unit_members[r["group_id"]].append(r["node_id"])
        self._load_units(missing)

    def founders(self, group_id):
        u = self.units.get(group_id)
        return (u["husband_node_id"], u["wife_node_id"]) if u else (None, None)

    def birth_unit(self, node_id):
        """Same rule as family_core._find_parents_group_for_node(): the earliest-added unit this
        node is a plain (non-founder) member of; else a founded unit's parent-group column."""
        candidates = sorted(
            (added_at, gid) for gid, added_at in self.node_units.get(node_id, [])
            if gid in self.units and node_id not in self.founders(gid)
        )
        if candidates:
            return candidates[0][1]
        for gid in self.founded.get(node_id, []):
            u = self.units[gid]
            col = "husband_parent_group_id" if u["husband_node_id"] == node_id else "wife_parent_group_id"
            if u[col] and u[col] in self.units and u[col] != gid:
                return u[col]
        return None


# ---- The walk ----------------------------------------------------------------------------------
# A step is a tuple (move, node_id, unit_id, slot): move 'P'|'C'|'S'; node_id = who it reaches;
# unit_id = the unit it went through; slot = 'father'|'mother' for P, 'active'|'former' for S.

def _counts(path):
    ups = sum(1 for s in path if s[0] == "P")
    downs = sum(1 for s in path if s[0] == "C")
    return ups, downs


def _shape(path):
    """'lead' (S first), 'blood', 'trail' (ends with a non-leading S), 'inlaw' (trail + one P)."""
    if any(s[0] == "S" for s in path[1:]):
        last_s = max(i for i, s in enumerate(path) if s[0] == "S")
        return "inlaw" if last_s < len(path) - 1 else "trail"
    return "lead" if path and path[0][0] == "S" else "blood"


def _next_moves(g, node_id, path):
    """Allowed (step) tuples from node_id given the path that reached it."""
    shape = _shape(path)
    if shape == "inlaw" or len(path) >= MAX_STEPS:
        return []
    ups, downs = _counts(path)
    last = path[-1][0] if path else None
    out = []

    # P: never after any C; never after a trailing spouse step except the single in-law P.
    can_p = downs == 0 and ups < MAX_UP and shape in ("blood", "lead")
    if shape == "trail" and last == "S":
        can_p = True  # sibling's/child's in-laws: exactly one P, then the path is closed
    if can_p:
        bu = g.birth_unit(node_id)
        if bu:
            h, w = g.founders(bu)
            for slot, parent in (("father", h), ("mother", w)):
                if parent:
                    out.append(("P", parent, bu, slot))

    # C: not after a trailing spouse step; never deeper than MAX_DOWN below the viewer.
    if shape in ("blood", "lead") and (downs + 1 - ups) <= MAX_DOWN:
        if last == "P":
            via_units = [path[-1][2]]  # turn back down through the SAME unit only (full blood)
        else:
            via_units = list(g.founded.get(node_id, []))
        for gid in via_units:
            h, w = g.founders(gid)
            for child in g.unit_members.get(gid, []):
                if child in (h, w):
                    continue
                if g.birth_unit(child) == gid:
                    out.append(("C", child, gid, None))

    # S: from the viewer (any marriage, flagged former if not active), or once at the end of a
    # blood path that last went DOWN (a relative's spouse) -- never right after a P.
    if not path or (shape == "blood" and last == "C"):
        for gid in g.founded.get(node_id, []):
            u = g.units[gid]
            if not path and u["marriage_status"] != "active":
                slot = "former"
            elif u["marriage_status"] != "active":
                continue
            else:
                slot = "active"
            other = u["wife_node_id"] if u["husband_node_id"] == node_id else u["husband_node_id"]
            if other:
                out.append(("S", other, gid, slot))
    return out


def _path_allowed(path):
    """True if every step of `path` is one _next_moves() could have taken -- the same shape rules
    and limits, checked on a path built outside the walk (_infer_from_links())."""
    for i, step in enumerate(path):
        prefix = path[:i]
        shape = _shape(prefix)
        if shape == "inlaw" or len(prefix) >= MAX_STEPS:
            return False
        ups, downs = _counts(prefix)
        last = prefix[-1][0] if prefix else None
        move = step[0]
        if move == "P":
            ok = (downs == 0 and ups < MAX_UP and shape in ("blood", "lead")) or (shape == "trail" and last == "S")
        elif move == "C":
            ok = shape in ("blood", "lead") and (downs + 1 - ups) <= MAX_DOWN
            if ok and last == "P":
                ok = prefix[-1][2] == step[2]   # full blood: back down through the same unit
        else:
            ok = not prefix or (shape == "blood" and last == "C")
        if not ok:
            return False
    return True


def _path_key(path):
    """Tie-break among equal-length paths: fewer spouse steps, then father's side first, then
    stable ids so the result never depends on query order."""
    return (
        sum(1 for s in path if s[0] == "S"),
        tuple(0 if s[3] in ("father", "active") else 1 for s in path),
        tuple(s[1] for s in path),
    )


class Kinship:
    """Result of one walk for one viewer. Build with kinship_for(conn, viewer_user_id)."""

    def __init__(self, conn, viewer_user_id, lang=None):
        self.conn = conn
        self.viewer_user_id = viewer_user_id
        # Names come out in this language (localization Step 7): the request's own language when
        # built inside a request, English otherwise. English uses the labels below unchanged.
        self.lang = lang or _request_lang()
        self.g = _Graph(conn)
        row = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (viewer_user_id,)).fetchone()
        self.self_node = row["id"] if row else None
        self.paths = {}
        self.inferred = set()      # nodes whose path came from _infer_from_links(), not the walk
        self._unit_labels = None
        if self.self_node:
            self.paths = {self.self_node: ()}
            frontier = [self.self_node]
            while frontier:                       # walk, then resume it from whatever the
                self._walk(frontier)              # parent-group links reach (bounded: every
                frontier = self._infer_from_links()  # round adds new people, the limits cap it)

    def _walk(self, frontier):
        g = self.g
        while frontier:
            g.load_nodes(frontier)
            # Units whose children a C move may read: units the frontier founds, plus the unit a
            # path just came UP through (the full-blood turnaround).
            needed = set()
            for n in frontier:
                needed.update(g.founded.get(n, []))
                p = self.paths[n]
                if p and p[-1][0] == "P":
                    needed.add(p[-1][2])
            g.load_unit_members(needed)
            g.load_nodes({c for gid in needed for c in g.unit_members.get(gid, [])})
            best = {}
            for n in frontier:
                path = self.paths[n]
                for step in _next_moves(g, n, path):
                    target = step[1]
                    if target in self.paths:
                        continue
                    cand = path + (step,)
                    if target not in best or _path_key(cand) < _path_key(best[target]):
                        best[target] = cand
            self.paths.update(best)
            frontier = sorted(best)

    def _infer_from_links(self):
        """Fallback (2026-12-02, owner request): a unit the walk can't reach because a person's
        BIRTH-unit membership is missing or points elsewhere -- e.g. the father is a plain member
        of some other unit first, so family_group_nodes says his birth unit is that one -- is
        still named from the unit-to-unit links family_groups itself holds:
          - up: a reached unit's husband_parent_group_id / wife_parent_group_id is that founder's
            parents' unit, so its founders are reached by one more P (father/mother) step --
            "Paternal Grandparents" from "My Parents", never "Ramkishor and Santara's Family";
          - down: a unit whose husband_/wife_parent_group_id points at a reached unit has that
            founder as a C step from it, and (next round) their spouse one S further.
        Each new path must still obey the walk's own rules and limits (_path_allowed()), so a guess
        is never a relation the walk itself would refuse; shortest path wins, the walk's own
        tie-break applies, and a person the walk DID reach is never overridden. Returns the newly
        reached nodes, from which __init__ resumes the ordinary walk (so an uncle's unmarried son,
        linked only by membership, is reached too), then calls this again until nothing new is
        found. Nodes reached this way are listed in self.inferred."""
        g = self.g
        cols = (("husband_parent_group_id", "husband_node_id", "father"),
                ("wife_parent_group_id", "wife_node_id", "mother"))
        reached = {gid for gid, u in g.units.items()
                   if u["husband_node_id"] in self.paths or u["wife_node_id"] in self.paths}
        if not reached:
            return []
        g._load_units({g.units[r][c] for r in reached for c, _, _ in cols})
        for chunk in _chunks(reached):
            marks = ",".join("?" * len(chunk))
            for r in self.conn.execute(
                f"SELECT * FROM family_groups WHERE husband_parent_group_id IN ({marks}) OR wife_parent_group_id IN ({marks})",
                chunk + chunk,
            ):
                g.units.setdefault(r["id"], dict(r))
        cands = {}

        def offer(path):
            target = path[-1][1]
            if not target or target in self.paths or not _path_allowed(path):
                return
            if target not in cands or (len(path), _path_key(path)) < (len(cands[target]), _path_key(cands[target])):
                cands[target] = path

        for gid, u in list(g.units.items()):
            for col, fcol, _slot in cols:
                founder, pg = u[fcol], u[col]
                # Up: the founder's parents' unit, by this unit's own link to it.
                if founder in self.paths and pg and pg != gid and pg in g.units:
                    ph, pw = g.founders(pg)
                    for parent, pslot in ((ph, "father"), (pw, "mother")):
                        if parent:
                            offer(self.paths[founder] + (("P", parent, pg, pslot),))
                # Down: this unit's founder is a child of the reached unit it links to.
                if pg in reached and pg != gid and founder:
                    h, w = g.founders(pg)
                    for parent in (h, w):
                        if parent in self.paths:
                            offer(self.paths[parent] + (("C", founder, pg, None),))
            # Across: the spouse of a founder this fallback reached in an earlier round.
            if u["marriage_status"] == "active":
                for a, b in ((u["husband_node_id"], u["wife_node_id"]), (u["wife_node_id"], u["husband_node_id"])):
                    if a in self.inferred and b:
                        offer(self.paths[a] + (("S", b, gid, "active"),))
        if not cands:
            return []
        g.load_nodes(cands)
        self.paths.update(cands)
        self.inferred.update(cands)
        self._unit_labels = None
        return sorted(cands)

    # ---- People ----

    def relation(self, node_id):
        """Structured relation for one person, or None (the viewer themself, no node yet, or not
        reachable within the limits)."""
        path = self.paths.get(node_id)
        if not path:
            return None
        return {**_describe(self, path), "inferred": node_id in self.inferred}

    def person_label(self, node_id):
        rel = self.relation(node_id)
        if not rel:
            return None
        if self.lang != "en":
            import family_kinship_i18n
            return family_kinship_i18n.person_label(self, self.paths[node_id], self.lang)
        return rel["label"]

    # ---- Units ----

    def unit_labels(self):
        """{group_id: label} for every unit with at least one reachable founder, with duplicate
        labels told apart by a first name ("My Brother's Family (Mohit)")."""
        if self._unit_labels is not None:
            return self._unit_labels
        raw = {}
        anchor = {}
        unit_ids = {gid for gid, u in self.g.units.items()
                    if u["husband_node_id"] in self.paths or u["wife_node_id"] in self.paths}
        for gid in unit_ids:
            label, anchor_node = self._unit_label_raw(gid)
            if label:
                raw[gid] = label
                anchor[gid] = anchor_node
        counts = {}
        for label in raw.values():
            counts[label] = counts.get(label, 0) + 1
        out = {}
        for gid, label in raw.items():
            if counts[label] > 1:
                name = self.g.first_name.get(anchor[gid]) or ""
                out[gid] = f"{label} ({name})" if name else label
            else:
                out[gid] = label
        self._unit_labels = out
        return out

    def unit_label(self, group_id):
        return self.unit_labels().get(group_id)

    def _unit_label_raw(self, gid):
        h, w = self.g.founders(gid)
        if self.self_node and self.self_node in (h, w):
            other = w if h == self.self_node else h
            if self.lang != "en":
                import family_kinship_i18n
                return family_kinship_i18n.unit_label(self, (), self.lang, is_self=True), other
            return "My Family", other
        best = None
        for f in (h, w):
            if f in self.paths:
                p = self.paths[f]
                key = (sum(1 for s in p if s[0] == "S"), len(p), 0 if f == h else 1)
                if best is None or key < best[0]:
                    best = (key, f)
        if not best:
            return None, None
        founder = best[1]
        path = self.paths[founder]
        rel = _describe(self, path)
        # The name that tells two same-labelled units apart: the blood relative the label is
        # ABOUT ("Son's In-laws (Rohit)", not the in-law's own name), else the founder.
        anchor = founder
        if rel["key"].startswith("in_laws_of_") and len(path) >= 3:
            anchor = path[-3][1]
        elif rel["key"].startswith("spouse_of_") and len(path) >= 2:
            anchor = path[-2][1]
        if self.lang != "en":
            import family_kinship_i18n
            return family_kinship_i18n.unit_label(self, path, self.lang), anchor
        return _unit_phrase(rel), anchor


# ---- Labels --------------------------------------------------------------------------------------

# (generations up, generations down) of a blood path -> (key, male, female, neutral, uses_side)
_BLOOD = {
    (1, 0): ("parent", "Father", "Mother", "Parent", False),
    (2, 0): ("grandparent", "Grandfather", "Grandmother", "Grandparent", True),
    (3, 0): ("great_grandparent", "Great-Grandfather", "Great-Grandmother", "Great-Grandparent", True),
    (4, 0): ("great_great_grandparent", "Great-Great-Grandfather", "Great-Great-Grandmother", "Great-Great-Grandparent", True),
    (0, 1): ("child", "Son", "Daughter", "Child", False),
    (0, 2): ("grandchild", "Grandson", "Granddaughter", "Grandchild", False),
    (0, 3): ("great_grandchild", "Great-Grandson", "Great-Granddaughter", "Great-Grandchild", False),
    (1, 1): ("sibling", "Brother", "Sister", "Sibling", False),
    (1, 2): ("niece_nephew", "Nephew", "Niece", "Nephew/Niece", False),
    (1, 3): ("grandniece_grandnephew", "Grandnephew", "Grandniece", "Grandnephew/Grandniece", False),
    (2, 1): ("uncle_aunt", "Uncle", "Aunt", "Uncle/Aunt", True),
    (2, 2): ("cousin", "Cousin", "Cousin", "Cousin", True),
    (2, 3): ("cousin_child", "Cousin's Son", "Cousin's Daughter", "Cousin's Child", True),
    (3, 1): ("great_uncle_aunt", "Great-Uncle", "Great-Aunt", "Great-Uncle/Aunt", True),
    (3, 2): ("parent_cousin", "Parent's Cousin", "Parent's Cousin", "Parent's Cousin", True),
    (3, 3): ("second_cousin", "Second Cousin", "Second Cousin", "Second Cousin", True),
}


def _gendered(gender, male, female, neutral):
    return male if gender == "male" else female if gender == "female" else neutral


def _spouse_word(kin, spouse_node, former=False):
    """'Wife'/'Husband' from the spouse's own gender; failing that, inferred from the VIEWER's
    gender (owner decision 2026-12-02); failing both, the neutral 'Spouse'."""
    g = kin.g.gender.get(spouse_node)
    if g not in ("male", "female"):
        viewer_g = kin.g.gender.get(kin.self_node)
        g = {"male": "female", "female": "male"}.get(viewer_g)
    word = _gendered(g, "Husband", "Wife", "Spouse")
    return f"Former {word}" if former else word


def _blood(kin, steps):
    """Relation dict for a pure P*C* path (steps non-empty), or an 'extended' one."""
    ups = sum(1 for s in steps if s[0] == "P")
    downs = sum(1 for s in steps if s[0] == "C")
    target = steps[-1][1]
    gender = kin.g.gender.get(target)
    entry = _BLOOD.get((ups, downs))
    side = None
    if steps[0][0] == "P":
        side = "paternal" if steps[0][3] == "father" else "maternal"
    if not entry:
        return {"key": "extended", "side": None, "gender": gender, "label": "Relative", "ups": ups, "downs": downs}
    key, male, female, neutral, uses_side = entry
    word = _gendered(gender, male, female, neutral)
    label = f"{side.capitalize()} {word}" if uses_side and side else word
    return {"key": key, "side": side if uses_side else None, "gender": gender, "label": label,
            "word": word, "ups": ups, "downs": downs}


def _describe(kin, path):
    shape = _shape(path)
    target = path[-1][1]
    gender = kin.g.gender.get(target)
    base = {"via_spouse": False, "spouse_word": None, "of_relative": None, "path": "".join(s[0] for s in path)}

    if shape == "lead":
        spouse_step = path[0]
        former = spouse_step[3] == "former"
        sw = _spouse_word(kin, spouse_step[1], former)
        if len(path) == 1:
            return {**base, "key": "former_spouse" if former else "spouse", "side": None, "gender": gender,
                    "label": sw, "spouse_word": sw}
        rest = _blood(kin, path[1:])
        special = {
            "parent": _gendered(gender, "Father-in-law", "Mother-in-law", "Parent-in-law"),
            "sibling": _gendered(gender, "Brother-in-law", "Sister-in-law", "Sibling-in-law"),
        }
        label = special.get(rest["key"]) if not former else None
        if not label:
            label = f"{sw}'s {rest['label']}"
        return {**base, **rest, "key": "in_law_" + rest["key"], "label": label, "via_spouse": True, "spouse_word": sw}

    if shape == "blood":
        return {**base, **_blood(kin, path)}

    if shape == "trail":
        rel = _blood(kin, path[:-1])
        spouse_of = _gendered(gender, "Husband", "Wife", "Spouse")
        special = {
            "child": _gendered(gender, "Son-in-law", "Daughter-in-law", "Child-in-law"),
            "sibling": _gendered(gender, "Brother-in-law", "Sister-in-law", "Sibling-in-law"),
        }
        label = special.get(rel["key"]) or f"{rel['label']}'s {spouse_of}"
        return {**base, "key": "spouse_of_" + rel["key"], "side": rel.get("side"), "gender": gender,
                "label": label, "of_relative": rel}

    # inlaw: [blood ...] S P -- a relative's spouse's parent
    rel = _blood(kin, path[:-2])
    word = _gendered(gender, "Father-in-law", "Mother-in-law", "Parent-in-law")
    return {**base, "key": "in_laws_of_" + rel["key"], "side": rel.get("side"), "gender": gender,
            "label": f"{rel.get('word', rel['label'])}'s {word}", "of_relative": rel}


def _unit_phrase(rel):
    """Unit name from the relation of its closest founder."""
    key = rel["key"]
    side = (rel.get("side") or "").capitalize()
    groups = {"parent": "Parents", "grandparent": "Grandparents", "great_grandparent": "Great-Grandparents",
              "great_great_grandparent": "Great-Great-Grandparents"}

    if key in ("spouse", "former_spouse"):
        return "My Family"
    if key.startswith("in_law_"):
        inner = key[len("in_law_"):]
        sw = rel["spouse_word"]
        if inner in groups:
            return f"{sw}'s {side + ' ' if side else ''}{groups[inner]}"
        if inner == "extended":
            return f"{sw}'s Relatives"
        return f"{rel['label']}'s Family"          # "Brother-in-law's Family", "Wife's Paternal Uncle's Family"
    if key.startswith("in_laws_of_"):
        of = rel["of_relative"]
        return f"{of.get('word', of['label'])}'s In-laws"
    if key.startswith("spouse_of_"):
        of = rel["of_relative"]
        return f"{of['label']}'s Family" if of["key"] != "extended" else "Extended Family"
    if key in groups:
        if key == "parent":
            return "My Parents"
        return f"{side} {groups[key]}" if side else groups[key]
    if key == "extended":
        return "Extended Family"
    if rel.get("side"):
        return f"{rel['label']}'s Family"          # "Paternal Uncle's Family", "Maternal Cousin's Family"
    return f"My {rel['label']}'s Family"           # "My Brother's Family", "My Son's Family"


def _request_lang():
    """g.lang inside a request (app._set_request_language), else English."""
    try:
        from flask import g, has_request_context
        if has_request_context():
            return getattr(g, "lang", None) or "en"
    except ImportError:
        pass
    return "en"


def kinship_for(conn, viewer_user_id, lang=None):
    return Kinship(conn, viewer_user_id, lang)


def fallback_unit_name(conn, group_id, lang=None):
    """A unit nobody in the viewer's walk reaches (or a viewer with no node yet): the founders'
    FIRST names ("Pardeep and Neelam's Family"), never the stored surname code."""
    row = conn.execute(
        """SELECT COALESCE(hu.name, h.display_name) AS h_name, COALESCE(wu.name, w.display_name) AS w_name
           FROM family_groups fg
           LEFT JOIN family_nodes h ON h.id = fg.husband_node_id LEFT JOIN users hu ON hu.id = h.claimed_user_id
           LEFT JOIN family_nodes w ON w.id = fg.wife_node_id LEFT JOIN users wu ON wu.id = w.claimed_user_id
           WHERE fg.id = ?""", (group_id,),
    ).fetchone()
    if not row:
        return None
    firsts = [n.split()[0] for n in (row["h_name"], row["w_name"]) if n and n.split()]
    lang = lang or _request_lang()
    if lang != "en":
        import family_kinship_i18n
        return family_kinship_i18n.names_family(lang, firsts)
    if not firsts:
        return "Family Group"
    return f"{' and '.join(firsts)}'s Family"

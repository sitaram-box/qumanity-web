"""Kinship names in the viewer's own language (localization plan Step 7, Family Tree).

family_kinship builds English names ("Paternal Grandmother", "Wife's Brother", "My Son's Family").
English is not a good source for other languages: Hindi has one word where English has a phrase
(दादी, साला, भाभी, चचेरा भाई) and needs facts English drops (a cousin through father's brother
is चचेरा, through father's sister फुफेरा). So this module names a relation from the kinship PATH
itself, with catalog keys in area "family":

    family.kin.<term>             one word for one relation, e.g. family.kin.cousin.paternal.m.f
                                  = "Paternal Cousin" (a female cousin through a male uncle).
    family.kin.pattern.*          how two names join ("{owner}'s {rel}"), per target gender, so a
                                  language can agree का / की / के with the right noun.
    family.unit.*                 unit (couple) names: "My Family", "{owner}'s Family"...

A value may hold a second form after "|": the form used when the word OWNS something
(Hindi oblique: "बेटा|बेटे" gives "मेरे बेटे का परिवार"). English never needs it.

Codes: g = m | f | n (target's gender), via = m | f | n (gender of the person the line runs
through: the uncle/aunt for a cousin, the sibling for a nephew, the child for a grandchild).
English text is unchanged: for English the caller keeps family_kinship's own labels.
"""
from __future__ import annotations

import i18n_core

SIDES = ("paternal", "maternal")
GS = ("m", "f", "n")

# (ups, downs) -> (term, uses side, uses via, index of the "via" node in the path or None)
_BLOOD = {
    (1, 0): ("parent", False, None),
    (2, 0): ("grandparent", True, None),
    (3, 0): ("great_grandparent", True, None),
    (4, 0): ("great_great_grandparent", True, None),
    (0, 1): ("child", False, None),
    (0, 2): ("grandchild", False, 0),
    (0, 3): ("great_grandchild", False, None),
    (1, 1): ("sibling", False, None),
    (1, 2): ("niece_nephew", False, 1),
    (1, 3): ("grandniece_grandnephew", False, None),
    (2, 1): ("uncle_aunt", True, None),
    (2, 2): ("cousin", True, 2),
    (2, 3): ("cousin_child", True, None),
    (3, 1): ("great_uncle_aunt", True, None),
    (3, 2): ("parent_cousin", True, None),
    (3, 3): ("second_cousin", True, None),
}

# English for every term (m, f, n), the same words family_kinship uses.
_EN = {
    "parent": ("Father", "Mother", "Parent"),
    "grandparent": ("Grandfather", "Grandmother", "Grandparent"),
    "great_grandparent": ("Great-Grandfather", "Great-Grandmother", "Great-Grandparent"),
    "great_great_grandparent": ("Great-Great-Grandfather", "Great-Great-Grandmother", "Great-Great-Grandparent"),
    "child": ("Son", "Daughter", "Child"),
    "grandchild": ("Grandson", "Granddaughter", "Grandchild"),
    "great_grandchild": ("Great-Grandson", "Great-Granddaughter", "Great-Grandchild"),
    "sibling": ("Brother", "Sister", "Sibling"),
    "niece_nephew": ("Nephew", "Niece", "Nephew/Niece"),
    "grandniece_grandnephew": ("Grandnephew", "Grandniece", "Grandnephew/Grandniece"),
    "uncle_aunt": ("Uncle", "Aunt", "Uncle/Aunt"),
    "cousin": ("Cousin", "Cousin", "Cousin"),
    "cousin_child": ("Cousin's Son", "Cousin's Daughter", "Cousin's Child"),
    "great_uncle_aunt": ("Great-Uncle", "Great-Aunt", "Great-Uncle/Aunt"),
    "parent_cousin": ("Parent's Cousin", "Parent's Cousin", "Parent's Cousin"),
    "second_cousin": ("Second Cousin", "Second Cousin", "Second Cousin"),
    "spouse": ("Husband", "Wife", "Spouse"),
    "former_spouse": ("Former Husband", "Former Wife", "Former Spouse"),
    "parent_in_law": ("Father-in-law", "Mother-in-law", "Parent-in-law"),
    "child_in_law": ("Son-in-law", "Daughter-in-law", "Child-in-law"),
    "co_parent_in_law": ("Child's Father-in-law", "Child's Mother-in-law", "Child's Parent-in-law"),
}
_SPOUSE_SIDE = {"m": "Husband's", "f": "Wife's", "n": "Spouse's"}
_VIA = {"m": "Brother's", "f": "Sister's", "n": "Sibling's"}
_THROUGH = {"grandchild": {"m": "a son", "f": "a daughter", "n": "a child"},
            "niece_nephew": {"m": "a brother", "f": "a sister", "n": "a sibling"},
            "cousin": {"m": "an uncle", "f": "an aunt", "n": "an uncle or aunt"}}
_VIA_UNCLE = {"m": "Uncle's", "f": "Aunt's", "n": "Uncle/Aunt's"}

_GROUPS = {"parent": "Parents", "grandparent": "Grandparents", "great_grandparent": "Great-Grandparents",
           "great_great_grandparent": "Great-Great-Grandparents"}


def _g(gender):
    return "m" if gender == "male" else "f" if gender == "female" else "n"


def _build_keys() -> dict:
    """{key: English} for every key this module can ask for (the extractor adds them to the catalog)."""
    keys = {}
    for term, (m, f, n) in _EN.items():
        words = dict(zip(GS, (m, f, n)))
        entry = next((e for e in _BLOOD.values() if e[0] == term), None)
        uses_side = bool(entry and entry[1])
        via_idx = entry[2] if entry else None
        for g in GS:
            if uses_side:
                for side in SIDES:
                    if via_idx is not None:
                        for via in GS:
                            keys[f"family.kin.{term}.{side}.{via}.{g}"] = f"{side.capitalize()} {words[g]} (through {_THROUGH[term][via]})"
                    else:
                        keys[f"family.kin.{term}.{side}.{g}"] = f"{side.capitalize()} {words[g]}"
            elif via_idx is not None:
                for via in GS:
                    keys[f"family.kin.{term}.{via}.{g}"] = f"{words[g]} (through {_THROUGH[term][via]})"
            else:
                keys[f"family.kin.{term}.{g}"] = words[g]
    for sw in GS:
        for g in GS:
            keys[f"family.kin.sibling_in_law.{sw}.{g}"] = f"{_SPOUSE_SIDE[sw]} {_EN['sibling'][GS.index(g)]}"
            keys[f"family.kin.sibling_spouse.{sw}.{g}"] = f"{_VIA[sw]} {_EN['spouse'][GS.index(g)]}"
    for side in SIDES:
        for via in ("m", "f"):
            for g in GS:
                keys[f"family.kin.uncle_aunt_spouse.{side}.{via}.{g}"] = (
                    f"{side.capitalize()} {_VIA_UNCLE[via]} {_EN['spouse'][GS.index(g)]}")
    keys["family.kin.relative"] = "Relative"
    for g in GS:
        keys[f"family.kin.pattern.of.{g}"] = "{owner}'s {rel}"
    keys["family.unit.mine"] = "My Family"
    keys["family.unit.my_parents"] = "My Parents"
    keys["family.unit.extended"] = "Extended Family"
    keys["family.unit.of"] = "{owner}'s Family"
    keys["family.unit.my_of"] = "My {rel}'s Family"
    keys["family.unit.relatives_of"] = "{owner}'s Relatives"
    keys["family.unit.in_laws_of"] = "{owner}'s In-laws"
    keys["family.unit.group_of"] = "{owner}'s {group}"
    keys["family.unit.names_one"] = "{a}'s Family"
    keys["family.unit.names_two"] = "{a} and {b}'s Family"
    keys["family.unit.group"] = "Family Group"
    for key, word in _GROUPS.items():
        keys[f"family.unit.group.{key}"] = word
        if key != "parent":
            for side in SIDES:
                keys[f"family.unit.group.{key}.{side}"] = f"{side.capitalize()} {word}"
    return keys


KEYS = _build_keys()


class _Namer:
    """Names relations for one language. Each method returns (word, owner_form, gender code)."""

    def __init__(self, kin, lang):
        self.kin, self.lang = kin, lang

    def text(self, key, **values):
        return i18n_core.t(self.lang, key, KEYS.get(key, key), **values)

    def word(self, key):
        """(plain form, owner form) of a term key."""
        raw = self.text(key)
        plain, _, owner = raw.partition("|")
        return plain, owner or plain

    def gender(self, node):
        return _g(self.kin.g.gender.get(node))

    def blood(self, steps):
        ups = sum(1 for s in steps if s[0] == "P")
        downs = sum(1 for s in steps if s[0] == "C")
        target = steps[-1][1]
        g = self.gender(target)
        entry = _BLOOD.get((ups, downs))
        if not entry:
            plain, owner = self.word("family.kin.relative")
            return {"term": "extended", "plain": plain, "owner": owner, "g": g, "side": None}
        term, uses_side, via_idx = entry
        side = None
        if steps[0][0] == "P":
            side = "paternal" if steps[0][3] == "father" else "maternal"
        parts = [term]
        if uses_side and side:
            parts.append(side)
        elif uses_side:
            parts.append("paternal")   # never happens: a sided term always starts with P
        if via_idx is not None:
            parts.append(self.gender(steps[via_idx][1]))
        parts.append(g)
        plain, owner = self.word("family.kin." + ".".join(parts))
        return {"term": term, "plain": plain, "owner": owner, "g": g, "side": side if uses_side else None,
                "via": self.gender(steps[via_idx][1]) if via_idx is not None else None}

    def of(self, owner, rel_plain, g):
        return self.text(f"family.kin.pattern.of.{g}", owner=owner, rel=rel_plain)

    def relation(self, path):
        """{"plain", "owner", "g", "term", "side", "kind"} for a non-empty path."""
        shape = _shape(path)
        target = path[-1][1]
        g = self.gender(target)
        if shape == "lead":
            s = path[0]
            former = s[3] == "former"
            sw_g = self.gender(s[1])
            if sw_g == "n":   # same rule as family_kinship._spouse_word: from the viewer's gender
                sw_g = {"m": "f", "f": "m"}.get(self.gender(self.kin.self_node), "n")
            sw_plain, sw_owner = self.word(f"family.kin.{'former_spouse' if former else 'spouse'}.{sw_g}")
            if len(path) == 1:
                return {"plain": sw_plain, "owner": sw_owner, "g": g, "kind": "spouse", "sw": sw_owner}
            rest = self.blood(path[1:])
            if not former and rest["term"] == "parent":
                plain, owner = self.word(f"family.kin.parent_in_law.{g}")
            elif not former and rest["term"] == "sibling":
                plain, owner = self.word(f"family.kin.sibling_in_law.{sw_g}.{g}")
            else:
                plain = self.of(sw_owner, rest["plain"], g)
                owner = self.of(sw_owner, rest["owner"], g)
            return {"plain": plain, "owner": owner, "g": g, "kind": "in_law", "sw": sw_owner, "rest": rest}
        if shape == "blood":
            rel = self.blood(path)
            return {**rel, "kind": "blood"}
        if shape == "trail":
            rel = self.blood(path[:-1])
            if rel["term"] == "child":
                plain, owner = self.word(f"family.kin.child_in_law.{g}")
            elif rel["term"] == "sibling":
                plain, owner = self.word(f"family.kin.sibling_spouse.{rel['g']}.{g}")
            elif rel["term"] == "uncle_aunt" and rel["g"] in ("m", "f"):
                plain, owner = self.word(f"family.kin.uncle_aunt_spouse.{rel['side']}.{rel['g']}.{g}")
            else:
                sp_plain, sp_owner = self.word(f"family.kin.spouse.{g}")
                plain, owner = self.of(rel["owner"], sp_plain, g), self.of(rel["owner"], sp_owner, g)
            return {"plain": plain, "owner": owner, "g": g, "kind": "spouse_of", "of": rel}
        rel = self.blood(path[:-2])
        if rel["term"] == "child":
            plain, owner = self.word(f"family.kin.co_parent_in_law.{g}")
        else:
            pl_plain, pl_owner = self.word(f"family.kin.parent_in_law.{g}")
            plain, owner = self.of(rel["owner"], pl_plain, g), self.of(rel["owner"], pl_owner, g)
        return {"plain": plain, "owner": owner, "g": g, "kind": "in_laws_of", "of": rel}

    def unit(self, path):
        """Unit name from the path to its closest founder (mirrors family_kinship._unit_phrase)."""
        rel = self.relation(path)
        kind = rel["kind"]
        if kind == "spouse":
            return self.text("family.unit.mine")
        if kind == "in_law":
            rest = rel["rest"]
            if rest["term"] in _GROUPS:
                gkey = f"family.unit.group.{rest['term']}" + (f".{rest['side']}" if rest.get("side") else "")
                return self.text("family.unit.group_of", owner=rel["sw"], group=self.text(gkey))
            if rest["term"] == "extended":
                return self.text("family.unit.relatives_of", owner=rel["sw"])
            return self.text("family.unit.of", owner=rel["owner"])
        if kind == "in_laws_of":
            return self.text("family.unit.in_laws_of", owner=rel["of"]["owner"])
        if kind == "spouse_of":
            if rel["of"]["term"] == "extended":
                return self.text("family.unit.extended")
            return self.text("family.unit.of", owner=rel["of"]["owner"])
        if rel["term"] in _GROUPS:
            if rel["term"] == "parent":
                return self.text("family.unit.my_parents")
            return self.text(f"family.unit.group.{rel['term']}" + (f".{rel['side']}" if rel.get("side") else ""))
        if rel["term"] == "extended":
            return self.text("family.unit.extended")
        if rel.get("side"):
            return self.text("family.unit.of", owner=rel["owner"])
        return self.text("family.unit.my_of", rel=rel["owner"])


def _shape(path):
    import family_kinship
    return family_kinship._shape(path)


def person_label(kin, path, lang):
    return _Namer(kin, lang).relation(path)["plain"]


def unit_label(kin, path, lang, is_self=False):
    namer = _Namer(kin, lang)
    return namer.text("family.unit.mine") if is_self else namer.unit(path)


def names_family(lang, firsts):
    if not firsts:
        return i18n_core.t(lang, "family.unit.group", KEYS["family.unit.group"])
    if len(firsts) == 1:
        return i18n_core.t(lang, "family.unit.names_one", KEYS["family.unit.names_one"], a=firsts[0])
    return i18n_core.t(lang, "family.unit.names_two", KEYS["family.unit.names_two"], a=firsts[0], b=firsts[1])

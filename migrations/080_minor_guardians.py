"""Members under 18: guardian links (owner policy 24 Dec 2026; minor_core.py).
  minor_guardians          -- a minor's guardian (an elder aged 25+): invite, accept, council
                              confirmation where needed, end.
  family_unilateral_links  -- Family Tree links one member made for another without that member
                              agreeing (family_core.link_node_to_user), from now on. Links made
                              before this migration can't be told apart, so they count as
                              unverified for guardianship.
  minor_policy_meta        -- when that tracking started (family_link_tracking_since).
Additive only; nothing existing changes.
"""
from __future__ import annotations

import minor_core


def run(conn) -> None:
    minor_core.ensure_guardian_tables(conn)
    print("    minor_guardians, family_unilateral_links and minor_policy_meta ready.")

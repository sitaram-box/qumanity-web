# Phase D batch evidence: the 29 remaining states (2026-12-19)

READ-ONLY evidence. No ops list, no targets decided, nothing applied. Decisions come per state after the
owner reviews the village check (Tier 1 first).

Covered elsewhere: Rajasthan, Tamil Nadu, Uttar Pradesh, Odisha, Bihar, West Bengal (Phase D done),
Haryana (Phases B/C), Delhi (parked at f3152e0 until Table III). 6 + Haryana + Delhi + 29 = 37 state ids
in the master = India's 36 states/UTs, because the master keeps CS.DN and CS.DD apart (LGD: one UT, code 38).

## Sources
- Our side: the derived file static/data/india_districts_tehsils.json at 548b134 (post-West Bengal). For
  all 29 states it is identical to the 14 Dec step 1 audit (the builder asserts this per state), so these
  states have not changed since step 1.
- LGD: official dump of 2026-12-08 (districts, sub-districts, villages), same as every earlier state.
- Seat data: step 1 assembly-constituency to sub-district overlap (ac_top_subdistricts).

## Layout (one folder per state, run order = folder number)
```
batch/NN_<state>/<state>_districts_evidence.csv         KEEP / ADD (proposed next free id) / RETIRE + crosswalk_to
batch/NN_<state>/<state>_tehsils_evidence.csv           KEEP / MOVE / MERGE (twin) / RETIRE-SEAT / VILLAGE CHECK / HAND CHECK
batch/NN_<state>/<state>_lgd_subdistricts_missing.csv   LGD sub-districts no tehsil of ours matches (Phase E)
batch/NN_<state>/<state>_lgd_villages.csv.gz            LGD villages of the state (gzip; the runner reads it as is)
batch/_counts.json                                      per-state counts (the runner checks against them)
batch/_missing_vs_step1.csv                             every sub-district where the missing list differs from step 1, and why
batch/_village_check_runner.py                          shared read-only village check
```
Matching (same as the Odisha/Bihar/WB builders): exact normalized name, space-free name, LGD admin
suffix dropped (Circle, ADC, HQ, SDO, EAC, Tehsil, Taluk, Mandal, Block, Rural/Urban: mostly Arunachal),
the step 1 audit's single-name match, then LOOSE transliteration kept inside our district's LGD district
or a district split from it (for a retiring district: only where its exact matches lie). Every non-exact
match says so in the note column: 284 LOOSE, 191 admin-suffix, 10 step 1. The village check confirms or rejects them.

## Per-state counts
| # | Tier | State | Districts ours/LGD | keep/add/retire (LS) | Tehsils ours/LGD | keep | move | twin | seat retire (+target by hand) | village check | hand | LGD subs missing (step 1) | missing villages | LGD villages |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 01 | 1 | CS.LD Lakshadweep | 1/1 | 1/0/0 (0) | 10/10 | 10 | 0 | 0 | 0 (+0) | 0 | 0 | 0 (0) | 0 | 27 |
| 02 | 1 | CS.AN Andaman and Nicobar Islands | 1/3 | 0/3/1 (0) | 13/9 | 0 | 9 | 1 | 0 (+0) | 3 | 0 | 0 (0) | 0 | 559 |
| 03 | 1 | CS.CH Chandigarh | 1/1 | 1/0/0 (0) | 3/1 | 0 | 0 | 0 | 0 (+0) | 3 | 0 | 1 (1) | 0 | 0 |
| 04 | 1 | CS.DN Dadra and Nagar Haveli | 1/1 | 1/0/0 (0) | 2/1 | 0 | 0 | 0 | 0 (+0) | 2 | 0 | 1 (3) | 70 | 70 |
| 05 | 1 | CS.DD Daman and Diu | 1/2 | 0/2/1 (0) | 2/2 | 0 | 2 | 0 | 0 (+0) | 0 | 0 | 0 (1) | 0 | 31 |
| 06 | 1 | CS.PY Puducherry | 3/2 | 1/1/2 (0) | 33/8 | 5 | 1 | 2 | 3 (+0) | 22 | 0 | 2 (3) | 33 | 129 |
| 07 | 1 | CS.LA Ladakh | 1/8 | 1/7/0 (0) | 15/32 | 3 | 11 | 0 | 0 (+0) | 1 | 0 | 18 (19) | 80 | 248 |
| 08 | 1 | WS.GA Goa | 2/3 | 2/1/0 (0) | 40/12 | 4 | 3 | 0 | 5 (+0) | 28 | 0 | 5 (5) | 233 | 429 |
| 09 | 1 | CS.SK Sikkim | 1/6 | 0/6/1 (1) | 32/19 | 0 | 1 | 0 | 0 (+0) | 30 | 1 | 18 (18) | 429 | 485 |
| 10 | 2 | NS.HP Himachal Pradesh | 4/12 | 4/8/0 (0) | 146/193 | 57 | 57 | 6 | 14 (+0) | 8 | 4 | 79 (76) | 5,648 | 21,595 |
| 11 | 2 | NS.UT Uttarakhand | 5/13 | 3/10/2 (2) | 98/129 | 14 | 64 | 2 | 14 (+1) | 0 | 3 | 51 (52) | 4,877 | 17,343 |
| 12 | 2 | NS.PB Punjab | 13/23 | 10/13/3 (3) | 127/97 | 37 | 44 | 3 | 28 (+5) | 10 | 0 | 16 (16) | 1,806 | 13,014 |
| 13 | 2 | SS.KL Kerala | 20/14 | 14/0/6 (5) | 141/78 | 33 | 28 | 0 | 4 (+2) | 74 | 0 | 17 (14) | 397 | 1,666 |
| 14 | 2 | CS.TR Tripura | 2/8 | 0/8/2 (2) | 83/23 | 0 | 18 | 0 | 23 (+11) | 30 | 1 | 5 (5) | 204 | 898 |
| 15 | 2 | CS.MI Mizoram | 1/11 | 0/11/1 (1) | 51/28 | 0 | 10 | 2 | 22 (+1) | 16 | 0 | 18 (18) | 571 | 887 |
| 16 | 2 | CS.ME Meghalaya | 2/12 | 0/12/2 (2) | 68/56 | 0 | 37 | 0 | 16 (+9) | 6 | 0 | 19 (20) | 1,861 | 7,200 |
| 17 | 2 | CS.MN Manipur | 2/16 | 0/16/2 (2) | 82/65 | 0 | 37 | 1 | 35 (+0) | 9 | 0 | 28 (28) | 1,437 | 3,850 |
| 18 | 2 | CS.NL Nagaland | 3/17 | 2/15/1 (1) | 143/120 | 9 | 98 | 4 | 19 (+0) | 10 | 3 | 13 (12) | 104 | 1,570 |
| 19 | 2 | CS.AR Arunachal Pradesh | 2/27 | 0/27/2 (2) | 211/209 | 0 | 172 | 3 | 19 (+1) | 16 | 0 | 37 (66) | 814 | 5,491 |
| 20 | 2 | CS.JK Jammu and Kashmir | 5/20 | 4/16/1 (0) | 93/208 | 19 | 48 | 0 | 0 (+1) | 19 | 6 | 141 (141) | 3,479 | 6,879 |
| 21 | 2 | ES.JH Jharkhand | 14/24 | 10/14/4 (4) | 228/264 | 45 | 93 | 0 | 3 (+3) | 84 | 0 | 126 (121) | 14,393 | 32,737 |
| 22 | 2 | WS.CT Chhattisgarh | 11/33 | 9/24/2 (1) | 178/252 | 49 | 101 | 6 | 15 (+1) | 4 | 2 | 102 (104) | 6,423 | 20,650 |
| 23 | 3 | CS.AS Assam | 14/35 | 9/26/5 (3) | 215/161 | 42 | 90 | 11 | 24 (+0) | 28 | 20 | 29 (16) | 3,905 | 29,521 |
| 24 | 3 | SS.KA Karnataka | 28/31 | 24/7/4 (1) | 240/240 | 118 | 50 | 2 | 2 (+13) | 55 | 0 | 72 (76) | 6,046 | 30,775 |
| 25 | 3 | WS.GJ Gujarat | 26/34 | 23/11/3 (3) | 289/309 | 142 | 86 | 20 | 21 (+9) | 8 | 3 | 81 (84) | 2,937 | 19,201 |
| 26 | 3 | WS.MP Madhya Pradesh | 29/55 | 28/27/1 (1) | 402/445 | 170 | 159 | 14 | 24 (+12) | 14 | 9 | 116 (112) | 9,110 | 57,502 |
| 27 | 3 | SS.TS Telangana | 17/33 | 12/21/5 (5) | 471/621 | 127 | 294 | 5 | 10 (+0) | 34 | 1 | 200 (200) | 2,741 | 11,450 |
| 28 | 3 | SS.AP Andhra Pradesh | 25/28 | 12/16/13 (12) | 669/688 | 155 | 469 | 6 | 2 (+0) | 37 | 0 | 64 (60) | 1,308 | 17,957 |
| 29 | 3 | WS.MH Maharashtra | 48/36 | 27/9/21 (21) | 498/358 | 183 | 154 | 19 | 81 (+9) | 46 | 6 | 21 (13) | 2,317 | 44,931 |

Totals: districts 283 ours / 509 LGD (311 add, 85 retire); tehsils 4583 ours / 4638 LGD;
1222 keep, 2136 move, 107 twin, 384 seat retire (+78 by hand), 597 village check, 59 hand;
1280 LGD sub-districts missing (71,223 villages) against 1284 in step 1; 347,095 LGD villages.
Our village counts are not in the repo (master only on the Mac and prod): the runner prints them per state.

Missing vs step 1: the totals agree (1,280 vs 1,284) but 206 individual sub-districts differ; each is in
_missing_vs_step1.csv. Main causes: Arunachal 29 fewer (admin-suffix names like "Tawang Hq" now match);
Assam +13, Maharashtra +8, Telangana 27 in / 27 out, AP +4 (step 1 counted ambiguous name matches as
covered; this pass leaves them to the village check); DN/DD (step 1 listed the joint UT's 3 sub-districts
under both).

## Tiers and run order
- Tier 1 (01-09), back to back: CS.LD, CS.AN, CS.CH, CS.DN, CS.DD, CS.PY, CS.LA, WS.GA, CS.SK.
  Small, but Goa (28), Puducherry (22) and Sikkim (30) are almost all assembly seats holding villages,
  so their village checks carry the decisions.
- Tier 2 (10-22), in sequence: NS.HP, NS.UT, NS.PB, SS.KL, CS.TR, CS.MI, CS.ME, CS.MN, CS.NL, CS.AR, CS.JK, ES.JH, WS.CT.
- Tier 3 (23-29), one at a time: CS.AS, SS.KA, WS.GJ, WS.MP, SS.TS, SS.AP, WS.MH.
Ops, dry run and apply stay one state at a time (own crosswalk digest and STOP gates), as for the first six.

## Patterns (from the evidence; the village check will confirm)
- Lok Sabha districts retiring: 19 states, largest Maharashtra 21 and Andhra Pradesh 12. Successor = LGD
  district holding most of its tehsils' villages; by hand where no tehsil matched (Mumbai North East /
  South Central -> Mumbai Suburban proposed, Bangalore North/Central/South -> Bengaluru Urban proposed).
- Seat-made states (most "tehsils" are assembly seats): Goa, Puducherry, Sikkim, Kerala, Tripura, Mizoram,
  Manipur, Meghalaya. Seats WITH villages go to VILLAGE CHECK (Odisha F4 rule is the natural default).
- Empty seats whose target needs a hand check (mostly urban, no AC village data; WB/Delhi-like): Tripura 11, Meghalaya 9, Karnataka 13 (Bengaluru),
  Madhya Pradesh 12, Gujarat 9, Maharashtra 9, Punjab 5.
- Missing LGD sub-districts (Phase E): big in Telangana 200, Jammu and Kashmir 141, Jharkhand 126,
  Madhya Pradesh 116, Chhattisgarh 102, Gujarat 81, Himachal 79, Karnataka 72.
- Twins (two of our tehsils on one LGD sub-district): 107, mostly the same tehsil listed under a Lok Sabha
  district and its revenue district (Gujarat 20, Maharashtra 19, MP 14, Assam 11). The runner's twins
  section shows whether their villages are copies.
- Police-station units (Odisha-like): none by name. The runner flags any state where under 70% of villages
  are HOME.
- Spelling variants: Telangana (palle/pally etc.), AP, Karnataka, the Northeast: all LOOSE matches noted.

## One-offs (noted, not solved)
- CS.CH Chandigarh: 3 tehsils (SDM Central/East/South) vs LGD 1 sub-district (Chandigarh) with 0 villages.
- CS.PY Puducherry: LGD has 2 districts (Puducherry, Karaikal); Mahe and Yanam are sub-districts of
  Puducherry district. Our CS.PY.2 Mahe and CS.PY.3 Yanam districts each hold one "Taluk" tehsil that twins
  CS.PY.1.1D Mahe / CS.PY.1.1E Yanam; Karaikal would be added (CS.PY.4). Ozhukarai Taluk = LGD Oulgaret.
- CS.DN / CS.DD: LGD UT 38 has 3 districts. CS.DN.1 = Dadra And Nagar Haveli (keep, 1 sub-district, 70
  villages; our 2 tehsils Dadra / Nagar Haveli go to village check). CS.DD.1 Daman and Diu has no LGD
  equivalent: Daman and Diu become districts (CS.DD.2, CS.DD.3) and our 2 tehsils move into them. No merge
  of DN with DD.
- CS.LD Lakshadweep: already correct (1 district, 10 tehsils = LGD). Expected no-op.
- CS.AN: our single UT-wide district has no LGD equivalent; LGD has 3 districts. Successor by villages is
  Nicobars; alternative for the owner: keep CS.AN.1 as South Andamans (Port Blair).
- CS.LA: CS.LA.1 Ladakh = LGD "Leh Ladakh"; 7 districts to add.
- CS.SK: "Sangha" (non-territorial monastic seat) is HAND CHECK.

## How to run the village check (Mac, read-only)
```
cd ~/Desktop/Qumanity_DPG && git pull
python3 india-geo-audit/phaseD/batch/_village_check_runner.py ~/Desktop/0_Earth/Qumanity_Master.json --tier 1
#   or: --state CS.PY [--state WS.GA ...]   or: --all      (--out DIR, default /tmp/qm_batch_check)
cat /tmp/qm_batch_check/_index.txt
cat /tmp/qm_batch_check/CS.LD/CS.LD_summary.txt     # one per state
```
Exit 0 = all states ran; exit 2 = at least one STOP (master differs from the evidence, or the LGD
extract differs from _counts.json); that state's summary says why and nothing is decided from it.

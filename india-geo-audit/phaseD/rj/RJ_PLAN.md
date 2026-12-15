# Phase D: first state (2026-12-15), plan and evidence, read-only

## Which state goes first: Rajasthan. Delhi waits for the ward table.

The Delhi Gazette notification of 25 Dec 2025 sets up the 13 districts and 39 sub-divisions.
- It makes them co-terminous with the 12 MCD zones plus the NDMC and Cantonment areas.
- It defines each sub-division for general administration by MCD wards, in its Table III.
- Table II lists only the revenue villages (LGD has 353 of them in Delhi).

Neither LGD nor the published table maps an assembly seat, or a colony, to a sub-division.

Our Delhi now has 7 districts and 70 tehsils. Every tehsil is an assembly seat, and all 189 duplicate colonies are already merged.
- 38 of the tehsils share a name with a sub-division (Karol Bagh, Model Town, Burari…). Even those need not be co-terminous, because a seat's colonies can sit in more than one sub-division.
- 32 match no sub-division at all: Moti Nagar, Rajinder Nagar, Kasturba Nagar, R K Puram, Greater Kailash, Timarpur, Seemapuri, Rohtas Nagar, Seelampur, Ghonda, Babarpur, Mustafabad, Rithala, Sultanpur Majra, Mangol Puri, Madipur, Hari Nagar, Tilak Nagar, Uttam Nagar, Okhla, Trilokpuri, Kondli, Laxmi Nagar, Krishna Nagar, Palam, Ambedkar Nagar, Sangam Vihar, Tughlakabad, Tri Nagar, Wazirpur, Matia Mahal and Ballimaran.

Placing colonies into the 39 sub-divisions therefore needs Table III (ward to sub-division) plus a colony-to-ward list. That is the ward table, and it is needed for every Delhi tehsil, not only the 24 spacing pairs. Converting only the districts does not work either: each district is defined as a set of sub-divisions.

Delhi Phase D, once Table III is in hand:
- 7 Lok Sabha districts retire into 13 districts, with crosswalk rows. CS.DL.7 Chandni Chowk goes to Old Delhi; the targets of the others are decided by where most of their colonies land.
- 39 sub-divisions are created, or kept where one of our tehsils already corresponds.
- 70 seat tehsils retire into their sub-divisions.
- Colonies reparent with their ids unchanged.
- Tri Nagar CS.DL.7.4 retires into Shalimar Bagh and stays findable as an alternative name.

Source: [revenue.delhi.gov.in notification 268793](https://revenue.delhi.gov.in/sites/default/files/revenue/generic_multiple_files/268793_list.pdf).

## Rajasthan evidence: master as in Step 1 (Rajasthan unchanged since), LGD dump of 2026-12-08

Files in this folder:
- rj_districts_evidence.csv (45 rows)
- rj_tehsils_evidence.csv (290 rows)
- rj_lgd_subdistricts_missing.csv (180 rows)

### Districts: ours 25, LGD 41

| Verdict | Count | Detail |
|---|---|---|
| KEEP | 21 | Same name as the LGD district; id kept |
| ADD | 20 | New ids NS.RJ.1A–2D (alphabetical): Balotra, Baran, Beawar, Bundi, Deeg, Dholpur, Didwana-Kuchaman, Dungarpur, Hanumangarh, Jaisalmer, Jhalawar, Karauli, Khairthal-Tijara, Kotputli-Behror, Phalodi, Pratapgarh, Salumbar, Sawai Madhopur, Sirohi, Tonk |
| RETIRE | 4 | Lok Sabha districts, each retired into the LGD district holding most of its tehsils' LGD villages, after those tehsils have moved out: |

The 4 Lok Sabha districts:
- Jaipur Rural NS.RJ.6 goes to Jaipur NS.RJ.8 (Jaipur 451 villages, Kotputli-Behror 332).
- Karauli-Dholpur NS.RJ.C goes to Dholpur (762 vs Karauli 689).
- Tonk-Sawai Madhopur NS.RJ.D goes to Tonk (1,015 vs 682).
- Jhalawar-Baran NS.RJ.19 goes to Jhalawar (1,449 vs Baran 1,346).

### Tehsils: ours 290, LGD 425

| Verdict | Count | What happens |
|---|---|---|
| KEEP | 128 | Right name and right district (18 are empty; Phase E fills them) |
| MOVE | 117 | Right name, wrong district: new id under the LGD district plus a crosswalk row; villages travel with it (15 are empty) |
| RETIRE-SEAT | 31 | Assembly seats, all with 0 villages in the master: crosswalk row only, into the existing tehsil of the seat's largest LGD sub-district. Sardarpura goes to Jodhpur and Kota South to Ladpura, both by hand (urban seats). |
| MERGE (twin) | 10 | Two of our tehsils are the same LGD sub-district: Jhunjhunu/Jhunjhunun, Srimadhopur/Sri Madhopur, Mahuwa/Mahwa, Dholpur/Dhaulpur, Ladnun/Ladnu, Nawan/Nawa, Jalore/Jalor, Chittorgarh/Chittaurgarh, Baran's Anta/Antah, Khanpur/Khanpur (Jhalawar). The survivor is chosen by the members rule (else lower id). In several pairs the lower id is the empty one. |
| VILLAGE CHECK | 4 | The same name exists in more than one LGD district, so the master's villages decide: Shahpura (Jaipur or Bhilwara), Bassi (Jaipur or Chittorgarh), Raipur under Pali (Beawar, Bhilwara or Jhalawar), Pratapgarh (Pratapgarh or Alwar) |

- New sub-districts created in Phase D: 0. A sub-district is created only if it receives villages, and the villages are already in their tehsils.
- LGD sub-districts we lack: 180, holding 18,016 LGD villages. These form Rajasthan's Phase E, together with the 33 empty tehsils.

### Expected end state (before Phase E)
- 41 districts and 249 tehsils (290 minus 10 merges minus 31 seats); no seat units left.
- The village count is unchanged until the village check.
- Crosswalk rows: about 162 (117 moves + 10 merges + 31 seats + 4 districts), plus up to 4 more from the village check.

## Still needed before the ops list: the village check (read-only, Mac master + LGD)

The master's Rajasthan villages are not in this container, and Step 1 checked names at tehsil level only. The village check would do three things:
1. Settle the 4 ambiguous tehsils.
2. For the 10 twin merges, list same-name villages that would end up under one tehsil. These become merges only when the LGD code is the same, as with Panipat.
3. For every tehsil that has villages, count how many of them are in its LGD sub-district versus elsewhere. 176 of our tehsils carry both a sub-district name and a seat name, so some may hold seat-shaped village sets. Villages found elsewhere would reparent with their ids unchanged.

Members: 3 birth members in Rajasthan. The production read-only run lists their chains before and after.

Running it needs a small read-only script plus an LGD Rajasthan village extract (52,597 rows) on the Mac. The Panipat evidence was delivered the same way (committed under india-geo-audit/, c367074).

## Running Rajasthan (after the evidence is approved)

- The existing runner and edit tool already support the ops: add District, reparent Tehsil (new id + crosswalk), merge Tehsil, merge District (once it is empty), reparent Village (id unchanged).
- New code is limited to:
  - a generator that turns the approved evidence CSVs into an ops CSV;
  - a state-neutral verifier: ops done, crosswalk resolves, 0 references, gone == mapped, india_villages == master for the state, no Lok Sabha or assembly-seat units left.
- Dry run (production, rehearsal on /tmp copies):
  `"$PY" india-geo-audit/phaseC/run_phase_c.py /data/qm_work/india_work.json "$DB" --approved-by "Rohit" --ops india-geo-audit/phaseD/rj/rj_ops.csv`
- Gates are the same as Phase C.

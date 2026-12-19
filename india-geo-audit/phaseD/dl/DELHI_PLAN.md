# Delhi (CS.DL) Phase D: PARTIAL evidence (2026-12-19)

Read-only, partial by owner's choice: 32 of our 70 seat tehsils are **BLOCKED** until Table III (MCD wards per
sub-division) is available. No ops list. No targets are derived for the blocked seats.

- **Source:** LGD dump of 2026-12-08, which now carries Delhi's new structure: 13 districts, 39 sub-districts,
  353 revenue villages (Delhi Revenue Department notification F.223/SDM-II(HQ)/Land/2025/285 of 25 Dec 2025).
- **Compared against:** our 7 districts (Lok Sabha seats) and 70 tehsils (assembly seats), derived file after 548b134.
- **Not available:** Table III. The notification says MCD wards are the basic unit of general administration,
  "specified against the Sub-Divisions/Tehsil in Column (4) of Table-III", but the published list PDF has only
  Table I (districts/sub-divisions) and Table II (revenue villages). LGD has no ward or seat mapping for Delhi.

## Districts: 6 KEEP + 7 ADD − 1 RETIRE = 13, the same as LGD
- **KEEP 6 (by name only):** CS.DL.1 New Delhi, 2 North East Delhi = North East, 3 North West Delhi = North West,
  4 West Delhi = West, 5 East Delhi = East, 6 South Delhi = South. They are Lok Sabha seats named like the LGD
  districts; they keep their ids, and their seats that belong elsewhere move out. (Alternative for the owner:
  retire all 7 and add 13 fresh ids.)
- **ADD 7:** CS.DL.8 Central, 9 Central North, A North, B Old Delhi, C Outer North, D South East, E South West.
- **RETIRE 1:** Chandni Chowk CS.DL.7. Successor is provisional (Central North by its matched seats: Central North 3,
  Old Delhi 2, North 1); its 4 blocked seats are not counted. Final successor after Table III.

## Seats (70)
| verdict | n | meaning |
|---|---|---|
| KEEP | 16 | name = an LGD sub-district already under the right district |
| MOVE | 22 | name = an LGD sub-district in another district: new id + crosswalk |
| BLOCKED (Table III) | 32 | no sub-district of that name; waiting for Table III |

**Name matches (38), one-to-one:** 37 exact names plus Delhi Cantt = Delhi Cantonment. No seat matches two
sub-districts and no sub-district matches two seats. The 39th LGD sub-district, **Yamuna Vihar** (North East,
6 revenue villages), has no seat of that name; its area lies in blocked seats.

**LGD villages:** 347 of the 353 lie in the 38 matched sub-districts, 6 in Yamuna Vihar.

## Blocked on Table III (32 seats)
"BLOCKED - waiting for Table III of Delhi Gazette Extraordinary Part IV No. 263, 3 Sep 2026, pp. 33-38"
(the page reference is as cited by a third-party SRO finder; to be confirmed against the gazette).
- New Delhi CS.DL.1: Moti Nagar 1.3, Rajinder Nagar 1.5, Kasturba Nagar 1.7, R K Puram 1.9, Greater Kailash 1.A
- North East Delhi CS.DL.2: Timarpur 2.2, Seemapuri 2.3, Rohtas Nagar 2.4, Seelampur 2.5, Ghonda 2.6,
  Babarpur 2.7, Mustafabad 2.9
- North West Delhi CS.DL.3: Rithala 3.3, Sultanpur Majra 3.7, Mangol Puri 3.9
- West Delhi CS.DL.4: Madipur 4.1, Hari Nagar 4.3, Tilak Nagar 4.4, Uttam Nagar 4.7
- East Delhi CS.DL.5: Okhla 5.2, Trilokpuri 5.3, Kondli 5.4, Laxmi Nagar 5.6, Krishna Nagar 5.8
- South Delhi CS.DL.6: Palam 6.2, Ambedkar Nagar 6.6, Sangam Vihar 6.7, Tughlakabad 6.9
- Chandni Chowk CS.DL.7: Tri Nagar 7.4, Wazirpur 7.5, Matia Mahal 7.9, Ballimaran 7.A
  (Tri Nagar: owner's in-principle decision of 2026-12-14 was "a locality under Central North -> Shalimar Bagh";
  not applied here, Table III decides.)

## How Table III will be applied
Each MCD ward is listed against exactly one sub-division. An assembly seat holds several wards (250 wards, 70 seats),
and those wards can sit in different sub-divisions. So:
1. a blocked seat whose wards all lie in one sub-division retires into that sub-division's tehsil (crosswalk row);
2. a seat whose wards lie in two or more sub-divisions is split: its colonies go to the sub-division of their ward,
   then the seat retires into the one holding most of them. That needs colony -> ward: from Table III if it lists
   colonies, otherwise from the MCD ward list (and, for ward -> seat, the 2022 MCD delimitation order);
3. the 38 name-matched seats are checked the same way (a seat named like a sub-division may still have wards in
   another one).

## Recommended shape of Delhi Phase D
One migration once Table III is in hand, all 70 seats at once: Chandni Chowk (and any district whose seats all
leave) can only retire when no blocked seat is left in it, and Table III may also adjust the 38 matches. Doing the
38 now would leave Delhi half-converted (7 LS districts alive beside the new ones) for an unknown time.

## Village check
`dl_village_check.py <master.json> [out dir]` checks the 38 matched seats against LGD's 353 villages and skips the
32 blocked seats (counted only). Most of our Delhi "villages" are urban colonies, which are not LGD revenue villages,
so a high NOT_IN_LGD count is expected; HOME/ELSEWHERE show where the revenue villages sit.

## Members
Delhi has members (prod 2026-12-15: 74 present / 67 birth); the ops list will report them per seat.

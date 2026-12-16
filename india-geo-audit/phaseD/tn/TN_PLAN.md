# Tamil Nadu (SS.TN) Phase D: evidence (2026-12-15)

Read-only evidence for the owner's review. There is no ops list yet; it is built only after the owner has reviewed
the village check output. Source: the LGD dump of 2026-12-08 (38 districts, 317 sub-districts, 18,681 villages),
compared against our master's 39 districts and 296 tehsils, the same set as the derived file after 04d79b8.
Names are matched with the owner's normalize rule plus a spelling-variant list. All variants are listed in the
tehsil CSV's lgd_subdistrict column.

## Files (this folder)
| file | what |
|---|---|
| tn_districts_evidence.csv | our 39 districts vs LGD's 38: KEEP / ADD / RETIRE, with the crosswalk target |
| tn_tehsils_evidence.csv | our 296 tehsils: LGD sub-district, LGD district, verdict, target |
| tn_lgd_subdistricts_missing.csv | 72 LGD sub-districts that we lack (3,083 villages): Phase E |
| lgd_tamilnadu_villages.csv | LGD village extract for Tamil Nadu (18,681 rows) |
| tn_village_check.py | read-only village check: master only, no database |

## Districts: 31 KEEP, 7 ADD, 8 RETIRE gives 38 = LGD
- **KEEP 31**, including the spelling matches Kanchipuram = Kancheepuram, Dharamapuri = Dharmapuri,
  Tiruvallur = Thiruvallur and Nilgiris = The Nilgiris. We keep our names; no rename happens in D.
- **ADD 7** with fresh ids, alphabetical after SS.TN.27: SS.TN.28 Ariyalur, 29 Chengalpattu, 2A Chennai,
  2B Pudukkottai, 2C Ranipet, 2D Thiruvarur, 2E Tirupathur.
- **RETIRE 8 Lok Sabha districts** once they are empty. Each crosswalk row points to the LGD district that holds
  most of its tehsils' LGD villages:
  - Arakkonam SS.TN.2 goes to Ranipet 2C.
  - Sriperumbudur SS.TN.3 goes to Kancheepuram 7.
  - Chennai North, Central and South (SS.TN.4, 5, 6) go to Chennai 2A.
  - Arani SS.TN.C goes to Tiruvannamalai 9.
  - Pollachi SS.TN.15 goes to Tiruppur 12 (Tiruppur 180 LGD villages vs Coimbatore 104). **Owner check:**
    Pollachi taluk itself is in Coimbatore.
  - Chidambaram SS.TN.1A goes to Cuddalore 1B.

## Tehsils (296)
| verdict | n | meaning |
|---|---|---|
| KEEP | 135 | already under its LGD district (15 of them empty: villages come in Phase E) |
| MOVE | 110 | its LGD sub-district is in another district: new id plus a crosswalk row (13 of them empty) |
| RETIRE-SEAT | 22 | empty assembly seat: retires into the target tehsil (crosswalk only) |
| VILLAGE CHECK | 15 | assembly seat that **holds villages** (new compared with Rajasthan): the village check decides |
| MERGE (twin) | 12 | spelling twin of another tehsil (same LGD sub-district) |
| HAND CHECK | 2 | empty, with no LGD sub-district of that name |

**Spelling twins (12 pairs, Erode included; the populated side survives as in Rajasthan):**
- Tirukkoyilur D.5/D.7.
- Avanashi 13.6/15.7.
- Athoor 16.3 / Attur 16.7. This is Dindigul's Athoor, not Salem's Attur.
- Thiruverumbur 18.7/19.4.
- Gandarvakottai 19.5/1F.8.
- Kattumannarkoil 1A.6/1B.7.
- Tittakudi 1B.1/1B.8.
- Karaikudi 1F.3/1F.10.
- Tiruchuli 20.2/23.8.
- Sankarankovil 24.3/26.7.
- Thoothukkudi 25.2/25.9.
- **Erode (East) 11.2 / Erode (West) 11.3.** These are Erode's two assembly halves, and LGD has a single Erode
  taluk. **Both hold villages**, so merging them carries villages across. The twin section of the village check
  shows how many names appear in both. The owner decides.
- Tiruppattur: the two seats are not twins. 9.2 matches Tirupathur (Tirupathur district) and 1F.4 matches
  Thiruppathur (Sivaganga).

**VILLAGE CHECK, 15 seats with villages:**
- Madavaram 1.6.
- Chennai seats: Dr. Radhakrishnan Nagar 4.2, Thiru-Vi-Ka-Nagar 4.5, Royapuram 4.6, Villivakkam 5.1, Harbour 5.3,
  Chepauk-Thiruvallikeni 5.4, Thousand Lights 5.5, Anna Nagar 5.6, Virugampakkam 6.1, Saidapet 6.2,
  Thiyagarayanagar 6.3.
- Jolarpet 9.1.
- Dindigul 16.6, which LGD splits into Dindigul East and Dindigul West.
- Madurai Central 21.5.

The check scores each seat against the LGD sub-districts its village names are found in. The owner then picks one
of two options per seat:
- (a) merge it into the existing tehsil of its best LGD sub-district; or
- (b) hold it until Phase E, when the missing LGD sub-district is created.

6 of Chennai's 17 LGD taluks are among the 72 missing sub-districts.

**HAND CHECK, both empty:**
- Singanallur 14.6: proposed to retire into Coimbatore South (14.5) or North (14.4). This needs the owner's pick.
- Colachal 27.3: the town is in Kalkulam taluk, so proposed to retire into Kalkulam 27.8.

## Members
Tamil Nadu has 1 present and 1 birth member (prod counts of 2026-12-15). The builder reads their chains, as it did
for Rajasthan.

## Next (after the owner reviews the check)
Build the TN ops list with the Rajasthan builder pattern, in this order:
1. Add districts.
2. Twin merges.
3. Moves.
4. Seat retirements, including the VILLAGE CHECK seats the owner resolves.
5. Lok Sabha district retirements.

Then the same gated flow as Rajasthan: prod dry run, review, apply, verify, splice, derived rebuild.

## Owner decisions (2026-12-16, after the village check)
- Pollachi tehsil SS.TN.15.3 moves to Coimbatore. The Pollachi Lok Sabha district SS.TN.15 retires into Tiruppur
  (village majority 209 vs 121).
- The 15 seats with villages are HELD for Phase E and are not retired. The 11 Chennai seats sit inside retiring Lok
  Sabha districts, so they move to Chennai SS.TN.2A with their villages (new id plus a crosswalk row, village ids
  unchanged). The other 4 stay where they are.
- Erode (West) 11.3 retires into Erode (East) 11.2. Of the same-name pairs, 14 that LGD shows as one village merge,
  with the members side surviving (otherwise the lower id). 3 that LGD shows as 2+ villages are kept. 40 that are
  not in LGD are held for Phase E. The builder stops on any other split.
- Colachal goes to Kalkulam and Singanallur goes to Coimbatore South. Together with the 22, that makes 24 seat
  retirements.
- Builder: build_tn_ops.py (needs --twins from tn_village_check.py run on the same master).

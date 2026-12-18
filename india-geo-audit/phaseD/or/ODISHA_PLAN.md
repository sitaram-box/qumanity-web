# Odisha (ES.OR) Phase D: evidence (2026-12-18)

This is read-only evidence for the owner's review. The ops list will only be built after the owner has reviewed the
village check output.

- **Source:** the LGD dump of 2026-12-08, with 30 districts, 317 sub-districts and 51,800 villages.
- **Compared against:** our 21 districts and 484 tehsils, the same set as the derived file after aa40de3.

## Main difference from Rajasthan, Tamil Nadu and Uttar Pradesh
About 180 of our Odisha "tehsils" are **police-station units** with no LGD sub-district of that name. Examples are
"BurdenP S", "Raurkela P S", "Orient", "Industrial", "Colliery", "Bondamunda" and "Baripada Town". They hold
villages, so they go to **VILLAGE CHECK**.

For each of them, the check shows:
- the top 3 LGD sub-districts that its village names are found in;
- for each of those, our tehsil that already stands for it (`[ours: ES.OR.x.y]`), or `[not in master]`.

With that, the owner can decide each unit:
- (a) merge it into that tehsil now (as a twin merge, which moves its villages with their ids unchanged); or
- (b) hold it for Phase E.

## Name matching
- **Rules used:** the owner's normalize rule, then a space-free match. After those, a **LOOSE spelling match**
  catches Odia transliteration (Barapali = Barpali, Patna = Patana, Talcher = Talacher, Khurda = Khordha, and so on;
  45 tehsils).
- **Where it applies:** a loose match is accepted only inside our district's LGD district or a district that was split
  from it. Each one is listed in the `note` column for review.
- **Rejected by hand:**
  - Kandarpur ~ Kendrapara and Khatiguda ~ Kotagarh were rejected by the district rule.
  - Gurandi ~ Gurundia was rejected by hand.
  - Berhampur ES.OR.6.C sits in Balasore, so it is not Ganjam's Berhampur and goes to VILLAGE CHECK.
- **Tangi:** Tangi ES.OR.A.17 (Cuttack) = LGD Tangi-Choudwar, and Tangi ES.OR.E.19 = LGD Tangi (Khordha).

## Districts: 18 KEEP + 12 ADD − 3 RETIRE = 30, the same as LGD
- **KEEP 18.** Nine of them use English spellings of LGD's Odia names, and they keep their names:
  - Bargarh = Baragada
  - Sundargarh = Sundaragada
  - Keonjhar = Kendujhar
  - Balasore = Baleshwar
  - Cuttack = Kataka
  - Kendrapara = Kendrapada
  - Jagatsinghpur = Jagatsinghapur
  - Bolangir = Balangir
  - Kandhamal = Kandhamala
- **ADD 12**, alphabetical with fresh ids: ES.OR.16 Anugola, 17 Boudh, 18 Debagada, 19 Gajapati, 1A Ganjam,
  1B Jharsuguda, 1C Khordha, 1D Malkangiri, 1E Nayagada, 1F Nuapada, 20 Rayagada, 21 Subarnapur.
  - The new ids use LGD's spelling for the name. The owner may prefer English names such as Angul, Deogarh or
    Nayagarh; that is a separate rename decision.
- **RETIRE 3 Lok Sabha districts** once they are empty:
  - Bhubaneswar ES.OR.E → Khordha 1C
  - Aska ES.OR.F → Ganjam 1A
  - Berhampur ES.OR.10 → Gajapati 19. By village count this is 628 Gajapati vs 502 Ganjam. **Owner check:** the
    town of Berhampur itself is in Ganjam.

## Tehsils (484)
| verdict | n | meaning |
|---|---|---|
| KEEP | 166 | already under its LGD district (1 empty) |
| MOVE | 86 | its LGD sub-district is in another district (often a new one): new id + crosswalk row (4 empty) |
| RETIRE-SEAT | 6 | empty assembly seat: retires into its target |
| MERGE (twin) | 6 | same LGD sub-district as another tehsil |
| VILLAGE CHECK | 218 | 182 police-station units, 23 seats that hold villages, 13 others |
| HAND CHECK | 2 | the two Nuagaon (Kandhamal), ES.OR.15.13 and 15.1F |

**Twins (6 pairs).** Most of them pair a "Sadar" unit with the tehsil it is named after, and both sides hold villages,
so the check's twins section matters here:
- Bargarh 1.3 / Bargarh Sadar 1.A
- Rengali 1.19 / 3.2
- Baripada 5.6 / Baripada Sadar 5.B
- Jajpur 8.5 / Jajapur 8.9
- Kendrapara B.4 / Kendrapara Sadar B.B
- Khurda E.7 / Khordha Sadar E.12

**Nuagaon.** Per the owner's rule of 2026-12-14, the two Nuagaon in Kandhamal are never merged and are checked by
hand. Both match LGD K. Nuagaon, and the check shows their village lists.

**Seat retirements (6), targets to confirm:**
- Barabati-Cuttack A.4 → Athagada A.3. This is the assembly seat's largest sub-district present in the master; it
  looks odd for a city seat.
- Aul B.5 → Rajkanika B.F
- Jayadev E.1 → Balianta E.9
- Bhubaneswar Central, Bhubaneswar North and Ekamra Bhubaneswar (E.2 to E.4) → Bhubaneswar E.D

**Missing:** 64 LGD sub-districts that we lack (9,557 villages), handled in Phase E.

## Members
Odisha has 0 members in the prod per-state counts of 2026-12-15.

## Next
1. The owner runs the check.
2. The owner decides on the 218 VILLAGE CHECK units, the 6 twins, Nuagaon and the seat targets.
3. Then the Odisha builder (UP pattern), followed by the same gated flow.

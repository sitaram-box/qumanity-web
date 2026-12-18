# West Bengal (ES.WB) Phase D: evidence (2026-12-18)

This is read-only evidence for the owner's review. The ops list is only built after the owner has reviewed the
village check output. Folder `wb`; our state id is **ES.WB**.

- **Source:** the LGD dump of 2026-12-08: 23 districts, 346 sub-districts (CD blocks), 41,005 villages.
- **Compared against:** our 42 districts and 383 tehsils (derived file after the Bihar commit).

## Main differences from Bihar and Odisha
1. **Split blocks.** LGD splits many blocks into "X - I" / "X - II" (sometimes "- III"). Our master has ONE
   tehsil "X" for them (58 tehsils, e.g. Dinhata, Chanchal, Habra, Kharagpur, Garbeta, Kalna). They are VILLAGE CHECK
   with the note `SPLIT BLOCK`; the check shows how their villages divide between the LGD halves (the halves are
   `[not in master]`). 124 of the 139 missing LGD sub-districts are such halves.
2. **Urban seats with no village data (46).** Kolkata, the Barrackpore/Dum Dum belt, Bidhannagar, Howrah city,
   Siliguri, Chandannagar, Durgapur, Burdwan town. Their assembly seats hold no villages and the AC data has no village
   rows, so no target can be derived. **LGD Kolkata has no sub-districts and no villages at all.**
3. 31 of our 42 districts are Lok Sabha seats, so most real tehsils move.

## Name matching
- Normalize rule, space-free match, then LOOSE spelling (15 tehsils, all inside the right LGD district; in the `note`
  column): Kalimpong ~ Kalimpong -I, Kushmandi ~ Kushmundi, Chakdaha ~ Chakdah, Dhanekhali ~ Dhaniakhali,
  Medinipur ~ Midnapore, Salboni ~ Salbani, Baghmundi ~ Bagmundi, Joypur ~ Jaipur (Purulia), Ranibundh ~ Ranibandh,
  Bishnupur ~ Vishnupur (Bankura), Katulpur ~ Kotulpur, Indas ~ Indus, Mangalkot ~ Mangolkote, Labhpur ~ Labpur,
  Pandaveswar ~ Pandabeswar.
- **Rejected loose matches:** Jangipur seat ≠ Jangipara (Hooghly); Rejinagar seat ≠ Rajnagar (Birbhum).
- **Hand variants (10):** Pursurah = Pursura, Ondal = Andal, Faridpur Durgapur = Durgapur Faridpur,
  Karimur Ii = Karimpur - II, Maldaha = Maldah (Old), Harishchandrapur = Harischandrapur,
  Bhagabangola = Bhagawangola, Kharagpur Sadar = Kharagpur (I/II), Alipurduars = Alipurduar (I/II),
  Baharampur = Berhampore.

## Districts: 11 KEEP + 12 ADD − 31 RETIRE = 23, the same as LGD
- **KEEP 11:** Jalpaiguri, Cooch Behar, Alipurduars (= Alipurduar), Darjeeling, Murshidabad, Howrah, Hooghly,
  Jhargram, Purulia, Bankura, Birbhum.
- **ADD 12:** ES.WB.2B Dakshin Dinajpur, 2C Kalimpong, 2D Kolkata, 2E Malda, 2F Nadia, 30 North 24 Parganas,
  31 Paschim Bardhaman, 32 Paschim Medinipur, 33 Purba Bardhaman, 34 Purba Medinipur, 35 South 24 Parganas,
  36 Uttar Dinajpur.
- **RETIRE 31 Lok Sabha districts** (successor = most LGD villages of its tehsils; 4 by hand):
  Raiganj → Uttar Dinajpur; Balurghat → Dakshin Dinajpur; Maldaha Uttar, Maldaha Dakshin → Malda; Jangipur,
  Berhampore → Murshidabad; Krishnanagar, Ranaghat → Nadia; Bangaon, Basirhat, Barasat, Barrackpore,
  **Dum Dum (hand)** → North 24 Parganas; Jaynagar, Mathurapur, Diamond Harbour, **Jadavpur (hand)** → South 24
  Parganas; **Kolkata Dakshin, Kolkata Uttar (hand)** → Kolkata; Uluberia, Srerampur → Howrah (Srerampur: Howrah
  132 vs Hooghly 129 villages, close); Arambagh → Hooghly; Tamluk, Kanthi → Purba Medinipur; Ghatal, Medinipur →
  Paschim Medinipur; Bishnupur → Bankura; Bardhaman-Durgapur, Bardhaman Purba → Purba Bardhaman; Bolpur → Birbhum;
  Asansol → Paschim Bardhaman.

## Tehsils (383)
| verdict | n | meaning |
|---|---|---|
| KEEP | 68 | already under its LGD district (4 empty) |
| MOVE | 139 | its LGD block is in another district: new id + crosswalk (5 empty) |
| MERGE (twin) | 14 | same LGD block as another tehsil; in every pair one side is empty |
| RETIRE-SEAT | 31 | empty seat with an AC-data target |
| RETIRE-SEAT (hand) | 46 | empty urban seat, no AC village data |
| VILLAGE CHECK | 85 | 58 split blocks, 26 seats with villages, Kolkata ES.WB.5.8 (in Raiganj, holds villages) |
| HAND CHECK | 0 | |

**Twins (14), the populated side survives (none has villages on both sides):** Kushmundi 6.A → 6.2;
Baharampur B.6 (empty) / Berhampore 9.8; Dhaniakhali 1D.9 → 1C.7; Midnapore 22.9 → 21.7; Salbani 22.B → 22.5;
Bagmundi 23.9 → 23.2; Jaipur 23.D → 23.3; Ranibundh 24.11 → 24.4; Bishnupur 25.3 / Vishnupur 24.14;
Katulpur 25.4 / Kotulpur 24.E; Indas 25.5 / Indus 24.B; Mangalkot 28.2 / Mangolkote 27.C;
Pandaveswar 29.1 / Pandabeswar 27.E; Labpur 2A.A → Labhpur 28.6.

**Seat targets to look at (AC data):** Chunchura 1C.3 and Saptagram 1C.6 → Polba-Dadpur; Asansol Uttar 29.5 and
Kulti 29.6 → Salanpur, Asansol Dakshin 29.4 → Raniganj; Jangipur 9.2 → Khargram (Jangipur town is in
Raghunathganj - I, not in the master); Bandwan 22.7 → Barabazar (Purulia); the rest in `wb_tehsils_evidence.csv`.

**Missing:** 139 LGD sub-districts (14,170 villages): 124 split halves plus Bolpur Sriniketan, Darjeeling Pulbazar,
Matigara, Naxalbari, Bally Jagachha, Banarhat, Kranti, Lava, Lavaold, Pedong, Murshidabad Jiaganj, Bongaon,
Rajarhat, Baruipur, Sonarpur.

## Owner calls (proposed defaults)
1. **Split blocks (58):** move each to its LGD district now (new id + crosswalk) and split it in Phase E, when the
   halves are added and the villages move by LGD code. Alternative: map our tehsil to its majority half now.
2. **Seats with villages (26):** Odisha rule F4 (top LGD block in the master -> retire into it; else hold and move
   with its district).
3. **46 urban seats:** hold for Phase E (municipal/ward list, like Delhi and Patna); they move to the real district
   with new ids because their Lok Sabha districts retire.
4. **Kolkata:** add ES.WB.2D Kolkata; it starts with only held seats, since LGD Kolkata has no sub-districts.
5. The 4 hand district successors (Dum Dum, Jadavpur, Kolkata Dakshin/Uttar) and Srerampur → Howrah (close).

## Members
West Bengal has 0 members in the prod per-state counts of 2026-12-15.

## Next
1. The owner runs `wb_village_check.py` on the Mac master and sends `summary.txt`.
2. Owner decisions, then the ops list.

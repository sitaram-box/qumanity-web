# Bihar (ES.BH) Phase D: evidence (2026-12-18)

This is read-only evidence for the owner's review. The ops list is only built after the owner has reviewed the
village check output. Folder name `br` (owner's choice); our state id is **ES.BH**.

- **Source:** the LGD dump of 2026-12-08: 38 districts, 537 sub-districts, 48,927 villages.
- **Compared against:** our 40 districts and 544 tehsils (derived file after the Odisha commit).

## Main difference from Odisha
Bihar is close to LGD already. There are no police-station units, and after name matching **no twins and no HAND
CHECK units** remain. Most of the work is the 10 Lok Sabha districts: their tehsils are real LGD sub-districts that
move to the real district.

## Name matching
- Normalize rule, then space-free match, then the LOOSE spelling match (11 tehsils, all inside the right LGD
  district, listed in the `note` column: Runnisaidpur, Triveniganj, Kochadhaman, Sonbarsha, Gaura Bauram, Daraunda,
  Sonpur, Mohiuddinnagar, Bibhutipur, Warsaliganj, Brahampur).
- Hand variants (LGD spelling): Narkatiya = Narkatia, Chakia = Chakia(Pipra), Bochahan = Bochaha,
  Baruraj = Baruraj (Motipur), Dholi = Dholi (Moraul), Bhore = Bhorey, Dhoraiya = Dhuraiya, Suryagarha = Surajgarha,
  Fatuha = Fatwah, Ghosi = Ghoshi, Gaya Town = Gaya Town C.D.Block, Danapur = Dinapur-Cum-Khagaul,
  Mokama = Mokameh, Keoti = Keotiranway, Biharsharif = Bihar, Purnia = Purnia East.
  The last five are assembly-seat names that are also real sub-districts, so they are treated as real tehsils.
- Same-name sub-districts in two LGD districts (Madhubani, Nauhatta, Raghopur, Bhagwanpur, Chanan, Barhara,
  Jagdishpur) are decided by the LGD districts our district's other tehsils fall in.
- **Pipra ES.BH.3.5** (Purvi Champaran, empty) is the Pipra assembly seat, not LGD Pipra in Supaul (that is our
  ES.BH.8.2). It is treated as an empty seat, so the two are not twins.

## Districts: 30 KEEP + 8 ADD − 10 RETIRE = 38, the same as LGD
- **KEEP 30.** Three spellings differ and keep our names: Paschim Champaran = Pashchim Champaran,
  Purvi Champaran = Purbi Champaran, Jahanabad = Jehanabad.
- **ADD 8:** ES.BH.29 Arwal, 2A Bhojpur, 2B Kaimur (Bhabua), 2C Lakhisarai, 2D Patna, 2E Rohtas, 2F Saharsa,
  30 Sheikhpura. Owner check: name for 2B ("Kaimur (Bhabua)" as LGD, or "Kaimur").
- **RETIRE 10 Lok Sabha districts** once empty (successor = most LGD villages of its tehsils):
  Valmiki Nagar 1 → Pashchim Champaran 2; Jhanjharpur 7 → Madhubani 6; Maharajganj 15 → Saran 16 (Siwan 163 vs
  Saran 441); Hajipur 17 → Vaishali 12; Ujiarpur 18 → Samastipur F; Patna Sahib 20 → Patna 2D; Pataliputra 21 →
  Patna 2D; Arrah 22 → Bhojpur 2A; Sasaram 24 → Rohtas 2E (Kaimur 1,463 vs Rohtas 1,581: close);
  Karakat 25 → Aurangabad 27.

## Tehsils (544)
| verdict | n | meaning |
|---|---|---|
| KEEP | 338 | already under its LGD district |
| MOVE | 193 | its LGD sub-district is in another district: new id + crosswalk row (mostly out of the 10 LS districts) |
| RETIRE-SEAT | 8 | empty assembly seat: retires into the target (largest AC sub-district in the master) |
| RETIRE-SEAT (hand check) | 4 | empty Patna city seats, see below |
| VILLAGE CHECK | 1 | Darbhanga Rural ES.BH.10.4, a seat that holds villages |

**Seat targets to confirm:** Valmiki Nagar 1.1 → Sidhaw 1.E; Govindganj 3.2 → Paharpur 3.F; Pipra 3.5 → Mehsi 3.E;
Sitamarhi 5.5 → Dumra 5.A; Saharsa D.5 → Saur Bazar D.16 (Saharsa town is in Kahara D.11: owner check);
Muzaffarpur 11.6 → Musahri 12.B; Bhagalpur 1A.5 → Jagdishpur 1A.9; Nalanda 1F.6 → Rajgir 1F.3.

**Patna city seats (4):** Digha 20.2, Bankipur 20.3, Kumhrar 20.4, Patna Sahib 20.5. The AC data ties between
Patna Rural, Dinapur-Cum-Khagaul and Patliputra. LGD's urban sub-districts Patna City, Patliputra and Didarganj
are not in the master. Options: retire into Patna Rural 21.11 now, or hold for Phase E and retire into Patna City /
Patliputra once added.

**Darbhanga Rural 10.4:** the village check shows whether its villages duplicate Darbhanga 10.5 (then it retires
into 10.5) or are its own.

**Missing:** 6 LGD sub-districts (270 villages) for Phase E: Piprasi (Pashchim Champaran), Didarganj, Patliputra,
Patna City (Patna), Baisa (Purnia), Rajpur (Rohtas).

## Members
Bihar has 0 members in the prod per-state counts of 2026-12-15.

## Next
1. The owner runs `bihar_village_check.py` on the Mac master and sends `summary.txt`
   (seats section, VILLAGE CHECK section, ELSEWHERE, spelling twins).
2. Owner decisions, then the ops list (same builder pattern as Odisha).

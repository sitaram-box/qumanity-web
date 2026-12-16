# Uttar Pradesh (NS.UP) Phase D: evidence (2026-12-16)

Read-only evidence for the owner's review. There is no ops list yet; it is built only after the owner reviews the
village check output.
- **Source:** the LGD dump of 2026-12-08: 75 districts, 350 sub-districts, 110,295 villages.
- **Compared with:** our 80 districts and 490 tehsils, the same set as the derived file after 67739d2.
- **Matching:** names use the owner's normalize rule plus a spelling-variant list. The tehsil CSV's
  lgd_subdistrict column shows each match.

## Files (this folder)
| file | what |
|---|---|
| up_districts_evidence.csv | our 80 districts vs LGD's 75: KEEP / ADD / RETIRE, with crosswalk target |
| up_tehsils_evidence.csv | our 490 tehsils: LGD sub-district, LGD district, verdict, target |
| up_lgd_subdistricts_missing.csv | 31 LGD sub-districts we lack (7,173 villages): Phase E |
| lgd_uttarpradesh_villages.csv | LGD village extract for Uttar Pradesh (110,295 rows) |
| up_village_check.py | read-only village check: master only, no database; also classifies every seat |

## Districts: 63 KEEP + 12 ADD + 17 RETIRE gives 75 = LGD
- **KEEP 63.** Six of them are renamed districts that our master names by the old name or the Lok Sabha name. They
  keep their ids and names, with no rename in Phase D:
  - Badaun = Budaun
  - Allahabad = Prayagraj
  - Barabanki = Bara Banki
  - Faizabad = Ayodhya
  - Maharajganj = Mahrajganj
  - Kanpur = Kanpur Nagar
- **ADD 12** with fresh ids, alphabetical after NS.UP.50: 51 Auraiya, 52 Balrampur, 53 Chitrakoot, 54 Hapur,
  55 Kanpur Dehat, 56 Kasganj, 57 Lalitpur, 58 Mahoba, 59 Mau, 5A Shamli, 5B Siddharthnagar, 5C Sonbhadra.
- **RETIRE 17 Lok Sabha districts** once they are empty. Each crosswalk row points to the LGD district that holds
  most of its tehsils' LGD villages:

| Lok Sabha district | retires into |
|---|---|
| Kairana | Saharanpur |
| Nagina | Bijnor |
| Fatehpur Sikri | Agra |
| Dhaurahra | Kheri |
| Misrikh | Hardoi |
| Mohanlalganj | Lucknow |
| Akbarpur | Kanpur Nagar (see the owner check below) |
| Phulpur | Prayagraj |
| Kaisarganj | Gonda |
| Domariyaganj | Siddharthnagar |
| Bansgaon | Gorakhpur |
| Lalganj | Azamgarh |
| Ghosi | Mau |
| Salempur | Ballia |
| Machhlishahr | Jaunpur |
| Robertsganj | Sonbhadra |
| Aonla | Bareilly |

**Owner check on Akbarpur:** the tally only counts tehsils that hold villages, and it gives Kanpur Nagar 242. The
Akbarpur-Raniya seat itself lies in Kanpur Dehat.

## Tehsils (490)
| verdict | n | meaning |
|---|---|---|
| KEEP | 199 | already under its LGD district (21 empty) |
| MOVE | 120 | LGD sub-district in another district: new id + crosswalk row (17 empty) |
| RETIRE-SEAT | 129 | empty assembly seat: retires into the target tehsil (3 have no target in the master yet) |
| MERGE (twin) | 28 | same LGD sub-district as another tehsil |
| VILLAGE CHECK | 12 | the village check decides |
| HAND CHECK | 2 | empty, with no LGD sub-district of that name |

**Seats (134):**
- **129 are empty** and retire, like Tamil Nadu's empty seats.
- **5 hold villages:** Rampur Khas 4E.1, and the four Kanpur seats Govind Nagar, Sishamau, Arya Nagar and Kidwai
  Nagar (4F.1 to 4F.4). The check's seat section marks each one as DUPLICATE (90% or more of its village names
  are also in one other tehsil, and it names that tehsil) or OWN.
- **3 empty seats have no target in the master.** Their best LGD sub-district comes in Phase E:
  - Akbarpur-Raniya 28.1 → Akbarpur (Kanpur Dehat)
  - Kursi 31.1 → Fatehpur (Bara Banki)
  - Sevapuri 48.5 → Rajatalab (Varanasi)
- **The copy test also runs on tehsils that are not seats.** Any tehsil that copies another tehsil's list is
  reported.

**Twins (28 pairs):**
- In 27 pairs one side is empty, mostly spelling variants such as Bhongaon/Bhogaon, Badaun/Budaun,
  Sawayazpur/Sawayajpur and Duddhi/Dudhi.
- **Both sides hold villages in 1 pair:** Sultanpur 4D.2 and "Sadar" 4D.3. Both are Sultanpur tehsil. This is the
  Erode case again, and the twins section shows the same-name village pairs with LGD's one-or-two verdict.
- **City and cantonment pairs:**
  - Lucknow 21.7 and Lucknow Cantonment 22.5 are both LGD "Sadar" (Lucknow).
  - Varanasi 45.6 and Varanasi Cantonment 48.4 are both LGD Varanasi Sadar.
  - Kanpur Cantonment 4F.5 is LGD Kanpur (Kanpur Nagar).

**VILLAGE CHECK (12):**
- **7 tehsils whose name exists in two LGD districts, where our district can't decide:**
  - Shahabad 1F.8
  - Akbarpur 29.B
  - Nawabganj 2D.7
  - Nawabganj 4C.6
  - Phulpur 2F.3
  - Naugarh 37.6
  - Sikandra (Etawah) 26.5, which matched Kanpur Dehat's Sikandra; check it.
- **Vishwanathganj 4E.2** holds villages and has no LGD name.
- **The 5 seats with villages** listed above.

**HAND CHECK (both empty):**
- Bhojipura 18.2, a Bareilly assembly area.
- Isauli 4D.1, a Sultanpur assembly area.

Proposed: retire each into its district's headquarters tehsil, Bareilly and Sultanpur. This needs the owner's pick.

## Members
Uttar Pradesh has 0 present members and 1 birth member (prod counts). The builder reads their chains.

## Next (after the owner reviews the check)
The ops list follows the Tamil Nadu builder, with the owner's decisions on the 5 seats with villages, Sultanpur and
Sadar, the 12 VILLAGE CHECK tehsils, the 2 HAND CHECK tehsils and the 3 seats without a target. Then the same gated
flow.

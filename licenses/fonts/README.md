# Fonts used by the Vedic black-and-white theme

All 22 families are under the SIL Open Font License 1.1 (full text with each family's copyright
line in the `*-OFL.txt` files here, copied from github.com/google/fonts on 2026-12-22; Noto Serif Sinhala and Noto Naskh Arabic on 2026-12-28). They are
loaded from Google Fonts by `theme_core.py`; nothing is modified or renamed.

| Use | Families |
| --- | --- |
| Headings and buttons | Tiro Devanagari Sanskrit (English), Tiro Devanagari Hindi, Tiro Devanagari Marathi, Tiro Bangla (Bengali, Assamese), Tiro Gurmukhi, Tiro Kannada, Tiro Tamil, Tiro Telugu |
| Body text (and headings for Gujarati, Odia, Malayalam) | Noto Serif, Noto Serif Devanagari, Noto Serif Bengali, Noto Serif Gurmukhi, Noto Serif Kannada, Noto Serif Tamil, Noto Serif Telugu, Noto Serif Gujarati, Noto Serif Oriya, Noto Serif Malayalam |
| Urdu | Noto Nastaliq Urdu |
| Nepali, Sinhala, Arabic (28 Dec 2026) | Tiro Devanagari Hindi + Noto Serif Devanagari (Nepali), Noto Serif Sinhala, Noto Naskh Arabic |
| IDs and codes | Noto Sans Mono |

## Fonts bundled for printed Q-Cards

Two more OFL families are bundled as files (not loaded from Google Fonts) because the blank
Standard Q-Card PDF is drawn on the server by `q_card_blank.py`: `static/fonts/NotoSansDevanagari.ttf`
(Hindi cards) and `static/fonts/NotoSansOriya.ttf` (Odia cards), Noto version 2.007, unmodified.
Licence text: `notosansdevanagari-OFL.txt` and `notosansoriya-OFL.txt`.

## The brand mantra font

`static/fonts/QumanityMantra-Bold.ttf` (2026-12-26) is a subset of Noto Sans Devanagari 2.007 (the
bundled file above): the weight 700 instance, cut down to the letters of the brand mantra only
(about 9 KB), renamed "Qumanity Mantra" as the OFL asks for a modified font. It prints the mantra
in bold on web pages (brand_lockup.css) and in PDFs (brand_core.draw_pdf_mantra). Licence text:
`notosansdevanagari-OFL.txt`.


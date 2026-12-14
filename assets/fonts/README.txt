Inter, by Rasmus Andersson — SIL Open Font License 1.1.
https://rsms.me/inter/

Bundled because the shipped channel style asks for it, and Inter is not
installed on a stock Mac or a stock Windows. Without these files the graphics
fall back to whatever generic sans the machine has, and the layout that was
designed around Inter's metrics stops holding.

They are loaded straight from this folder — nothing needs installing.

EB Garamond (The EB Garamond Project Authors) and Roboto Condensed (The Roboto
Project Authors) — SIL Open Font License 1.1, licence texts in OFL-*.txt.
Bundled for the Documentary look (docgfx.py): EB Garamond for narrative lines,
numbers and quotes, Roboto Condensed for labels, charts and datelines.

Look kits (kits.py) add these faces, all SIL Open Font License 1.1 unless noted, from github.com/google/fonts:
Kode Mono, Courier Prime, Cinzel, Playfair Display, Bangers, Lilita One, Patrick Hand, Saira Stencil One,
Barlow Condensed, Archivo Black, Poppins, Bebas Neue, DM Serif Display, Share Tech Mono, Space Mono, Oswald,
VT323, Lora — and Special Elite (Apache License 2.0).

Short-form studio captions (shorts_edit.py) use Inter Bold / Inter SemiBold (editorial, clean, the AI label),
Lora Italic for the emphasised words of the editorial style, and Anton (punch style; Bebas Neue as a fallback) —
all SIL Open Font License 1.1, licence texts in OFL-Inter.txt, OFL-Lora.txt and OFL-Anton.txt. Every one of them
covers the German, Czech, Polish, Spanish and French letters (shorts_edit.fonts_report() checks it).

FAST / SURGE captions (fast/captions.py) — InterDisplay-Bold.ttf and InterDisplay-ExtraBold.ttf are static instances
(opsz 32, wght 700 / 800) cut with fontTools from assets/kits/fonts/InterVar.ttf (Inter, SIL Open Font License 1.1,
no Reserved Font Name, licence text in OFL-Inter.txt): the tight paper-page type. The other FAST faces are already
here: Inter Bold (stress word), Inter Black (slanted by libass for CAP-B), InterDisplay-Black (punch words); the
italic serif is Gelasio Italic when bundled, else the system Georgia Italic, else Lora Italic.

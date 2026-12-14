"""langs.py — one language per video: the languages Frontier speaks, which one a title is written in, and which one a
video is made in.

A video is in ONE language: the language of its title, everywhere — the script, the voice, the captions, every word
on screen, the thumbnail and the description. Robin 10-16: a Polish title made from the Home composer with
Documentary + ✨ AI Style came out as English narration with Czech and German bits, because nothing told the engine
the title was Polish. This module is the one place that knows:

    LANGS                the languages, by code: (English name, native name, tier). The English names are the ones
                         every prompt, ideation.LANGUAGES, channels.LANGS and make_video.LANG_WPM already use.
    code(x) / name(x)    "Polish" | "polski" | "pl" | "pl-PL" | "CZECH (čeština)" -> "pl" / "Polish"
    native(x)            -> "Polski" (what the composer shows: "Auto · Polski")
    detect(text)         the language a title (or a whole script) is written in, by its alphabet, the letters only one
                         language has and its short common words: {"code", "name", "native", "confidence": "high" |
                         "low" | "unsure", "why"}. A title of proper names alone ("Hamhung", "Kim Jong Un") is unsure.
    resolve(title, ...)  the language one video is made in: a pasted script (high) > your pick > the title (high) >
                         the style's own language > English
    system_line(L)       the sentence Claude Code's system prompt carries for the run
    screen_line(L)       the sentence a prompt that writes words for the screen carries
    options()            the list the composer offers, grouped by tier

Tiers (fonts and the words the engine itself prints): "full" — en, cs, pl, de; "good" — Latin-script languages every
bundled caption font covers; "limited" — Vietnamese, Cyrillic and Greek, which some fonts miss letters of; "none" — no
bundled font for the script yet (Japanese, Korean, Chinese, Arabic, Hebrew, Thai, Indic): never chosen by Auto.

Standard library only.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

# code -> (English name, native name, tier)
LANGS = {
    "en": ("English", "English", "full"),
    "cs": ("Czech", "Čeština", "full"),
    "pl": ("Polish", "Polski", "full"),
    "de": ("German", "Deutsch", "full"),
    "sk": ("Slovak", "Slovenčina", "good"),
    "es": ("Spanish", "Español", "good"),
    "fr": ("French", "Français", "good"),
    "it": ("Italian", "Italiano", "good"),
    "pt": ("Portuguese", "Português", "good"),
    "nl": ("Dutch", "Nederlands", "good"),
    "sv": ("Swedish", "Svenska", "good"),
    "da": ("Danish", "Dansk", "good"),
    "no": ("Norwegian", "Norsk", "good"),
    "fi": ("Finnish", "Suomi", "good"),
    "tr": ("Turkish", "Türkçe", "good"),
    "ro": ("Romanian", "Română", "good"),
    "hu": ("Hungarian", "Magyar", "good"),
    "hr": ("Croatian", "Hrvatski", "good"),
    "sl": ("Slovenian", "Slovenščina", "good"),
    "lt": ("Lithuanian", "Lietuvių", "good"),
    "lv": ("Latvian", "Latviešu", "good"),
    "et": ("Estonian", "Eesti", "good"),
    "id": ("Indonesian", "Bahasa Indonesia", "good"),
    "ms": ("Malay", "Bahasa Melayu", "good"),
    "tl": ("Filipino", "Filipino", "good"),
    "vi": ("Vietnamese", "Tiếng Việt", "limited"),
    "ru": ("Russian", "Русский", "limited"),
    "uk": ("Ukrainian", "Українська", "limited"),
    "bg": ("Bulgarian", "Български", "limited"),
    "sr": ("Serbian", "Српски", "limited"),
    "el": ("Greek", "Ελληνικά", "limited"),
    "ja": ("Japanese", "日本語", "none"),
    "ko": ("Korean", "한국어", "none"),
    "zh": ("Chinese", "中文", "none"),
    "ar": ("Arabic", "العربية", "none"),
    "he": ("Hebrew", "עברית", "none"),
    "fa": ("Persian", "فارسی", "none"),
    "ur": ("Urdu", "اردو", "none"),
    "hi": ("Hindi", "हिन्दी", "none"),
    "bn": ("Bengali", "বাংলা", "none"),
    "th": ("Thai", "ไทย", "none"),
}
TIERS = ("full", "good", "limited", "none")
TIER_LABEL = {"full": "Fully supported", "good": "Supported", "limited": "Limited — some fonts miss letters",
              "none": "Not available yet — no font for this script"}
AUTO = ("", "auto", "automatic", "default", "title")

# other ways people and old files write them
_ALIASES = {
    "cz": "cs", "cze": "cs", "ces": "cs", "cestina": "cs", "czech republic": "cs", "slovencina": "sk",
    "pol": "pl", "polski": "pl", "deu": "de", "ger": "de", "deutsch": "de", "eng": "en", "british": "en",
    "american": "en", "espanol": "es", "castellano": "es", "francais": "fr", "italiano": "it", "portugues": "pt",
    "brazilian": "pt", "brazilian portuguese": "pt", "nederlands": "nl", "flemish": "nl", "svenska": "sv",
    "dansk": "da", "norsk": "no", "nb": "no", "nn": "no", "bokmal": "no", "suomi": "fi", "turkce": "tr",
    "romana": "ro", "magyar": "hu", "hrvatski": "hr", "slovenscina": "sl", "lietuviu": "lt", "latviesu": "lv",
    "eesti": "et", "bahasa indonesia": "id", "bahasa": "id", "bahasa melayu": "ms", "tagalog": "tl", "fil": "tl",
    "tieng viet": "vi", "russkiy": "ru", "ukrainska": "uk", "farsi": "fa", "mandarin": "zh", "cantonese": "zh",
    "iw": "he", "in": "id",
}


def _fold(s: str) -> str:
    """Lower case without accents: "Čeština" -> "cestina", "Português" -> "portugues"."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", s.lower()).strip()


_BY_NAME: dict = {}
for _c, (_en, _nat, _t) in LANGS.items():
    _BY_NAME[_fold(_en)] = _c
    _BY_NAME[_fold(_nat)] = _c
    _BY_NAME[_nat.lower()] = _c
_BY_NAME.update(_ALIASES)


def code(x) -> str:
    """The language's code from a name, a native name or a code: "Polish" / "polski" / "pl" / "pl-PL" / "Czech
    (čeština)" / "CZECH (čeština)" -> "pl" / "cs". "" for Auto, nothing or a language Frontier does not know."""
    s = str(x or "").strip()
    if not s or s.lower() in AUTO:
        return ""
    parts = [s.split("(", 1)[0]] + re.findall(r"\(([^)]*)\)", s)
    for p in parts:
        low = p.strip().lower().replace("_", "-")
        if not low:
            continue
        head = low.split("-", 1)[0]
        if len(head) <= 3 and head in LANGS:
            return head
        for k in (low, _fold(low), head, _fold(head)):
            if k in _BY_NAME:
                return _BY_NAME[k]
    return ""


def name(x) -> str:
    """The English name ("Polish") every prompt uses, or "" when unknown."""
    c = code(x)
    return LANGS[c][0] if c else ""


def native(x) -> str:
    """The language's own name ("Polski"), or "" when unknown."""
    c = code(x)
    return LANGS[c][1] if c else ""


def tier(x) -> str:
    c = code(x)
    return LANGS[c][2] if c else ""


def options() -> list:
    """[{code, name, native, tier, label}] for the composer: by tier, then by English name (English first)."""
    rows = [{"code": c, "name": v[0], "native": v[1], "tier": v[2], "tier_label": TIER_LABEL[v[2]]}
            for c, v in LANGS.items()]
    return sorted(rows, key=lambda r: (TIERS.index(r["tier"]), r["code"] != "en", r["name"]))


# ── detection ──────────────────────────────────────────────────────────────────────────────────────────────────────
# Letters only one language of the list writes (weight 3 per word that has one) and letters a few share (0.5 each).
_STRONG = {
    "pl": "ąęłńśźż", "cs": "ěřů", "sk": "ľĺŕ", "de": "ß", "es": "ñ¿¡", "pt": "ãõ", "fr": "œ", "it": "ìò",
    "ro": "șță", "tr": "ğı", "hu": "őű", "vi": "ơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ",
    "lt": "ėįų", "lv": "ķļņģ", "hr": "đ", "no": "æ", "et": "",
}
_WEAK = {
    "ä": "de sv fi et sk", "ö": "de sv fi et tr hu", "ü": "de tr hu et", "å": "sv no da fi", "ø": "no da",
    "é": "fr es pt it cs sk hu", "á": "es pt cs sk hu", "í": "es pt cs sk hu", "ó": "es pt pl cs sk hu",
    "ú": "es pt cs sk hu", "ý": "cs sk", "č": "cs sk hr sl lt lv", "š": "cs sk hr sl lt lv et",
    "ž": "cs sk hr sl lt lv et",
    "ň": "cs sk", "ť": "cs sk", "ď": "cs sk", "ô": "sk fr pt", "ç": "fr pt tr", "à": "fr it pt", "è": "fr it",
    "ê": "fr pt", "â": "fr pt ro tr", "î": "fr ro", "ï": "fr nl", "ë": "fr nl", "û": "fr", "ù": "fr it", "ş": "tr ro",
    "ţ": "ro", "ć": "pl hr", "ā": "lv", "ē": "lv", "ī": "lv", "ū": "lt lv", "õ": "et pt",
}
# Short common words — the function words and the words titles are made of. A word in several lists counts for each.
_WORDS = {
    "en": """the of and to in is was a an on for with how why what who when where which inside behind became become
        never ever every most biggest largest first last secret secrets story history truth world city country war
        life death people years day night new old man men woman women king queen empire army north south east west
        german american british russian chinese japanese korean that this these those their his her they it its are
        were has have had be been not no can could would will about than then there only still all one real into from
        out up after before under against between through without nobody everyone something nothing lost made built
        killed died tried rise fall end greatest worst dark hidden forgotten untold mystery you we my your our why's
        what's here just like did does do so if or but by at as more part size long time times daughter son wife
        husband father mother brother sister family changed happened found went came took saved stole won""",
    "de": """der die das und ist war wie warum was wer wo wann ein eine einer einen eines nicht im in mit von vom zu
        zum zur auf für über unter nach vor aus bei bis durch gegen ohne um wurde wurden wird werden hat haben hatte
        sind sich es er sie wir ich du den dem des auch noch nur schon alle jeder mehr als wenn dass aber oder kein
        keine geheimnis geschichte krieg stadt welt land leben tod wahrheit deutsche deutschen deutscher deutschland
        erste letzte größte größten jahre jahren menschen mann frau kinder könig reich nordkorea innerhalb wahre
        wirklich niemand immer nie heute ende macht wurdest geboren warst bist hast diese dieser dieses""",
    "pl": """w we z ze na i nie jak dlaczego co czy który która które jest to się od do po za przez dla o przy pod nad
        bez ale lub oraz jego jej ich był była było byli są będzie tak już tylko jeszcze wszystko nikt nigdy zawsze
        gdzie kiedy kto ile tajemnica sekret historia wojna wojny miasto miasta świat świata kraj kraju życie śmierć
        prawda pierwszy ostatni największy ludzie lat dzień noc nowy stary król człowiek kobieta dzieci pieniądze
        północna północnej południowa niemieckie niemiecki niemcy polska polski polsce korea korei wewnątrz naprawdę
        prawdziwa ukryta zapomniana czym jakie jaki jaka coś nic ten ta te tego tej tym jesteś jestem mówi swoim swoje
        gdy polacy polaków porwali sowiecka ukryta który""",
    "cs": """a v ve na se je to že s z do o od po pro při za jak proč co kdo kde kdy který která které jsou byl byla
        bylo byli není nebo ale jen už ještě také tak by bez mezi před nad pod jako své svůj jeho její jejich nikdy
        vždy všechno nikdo tajemství příběh historie válka války město města svět světa země zemi život smrt pravda
        první poslední největší lidé let den noc noci nový starý král muž žena děti peníze severní jižní německé
        německý česko české uvnitř opravdu skutečný skrytý zapomenutý čím jaké jaký jaká něco nic tento tato toto nemá
        má mají mizí která kterou doopravdy jak bohatý korea koreje koreji""",
    "sk": """a v vo na sa je to že s z do o od po pre pri za ako prečo čo kto kde kedy ktorý ktorá ktoré sú bol bola
        bolo boli nie alebo ale len už ešte tiež tak by bez medzi pred nad pod svoje jeho jej ich nikdy vždy všetko
        nikto tajomstvo príbeh história vojna mesto mesta svet sveta krajina život smrť pravda prvý posledný najväčší
        ľudia rokov deň noc nový starý kráľ muž žena deti peniaze severná severnej južná nemecké nemecký slovensko
        slovenské vnútri naozaj skutočný nemá má majú nemeckého kórea kórei severnej žijú kóreu""",
    "es": """el la los las de del y en por para con sin que qué cómo como quién cuándo dónde un una unos es son fue
        era no se su sus al lo más muy todo nunca siempre nadie secreto historia guerra ciudad mundo país vida muerte
        verdad primer primera último última mayor gente años día noche nuevo vieja viejo rey hombre mujer niños dinero
        norte sur alemana alemán españa dentro realmente oculto olvidado cuando porque este esta esto corea""",
    "pt": """o a os as de do da dos das e em no na nos nas por para com sem que como porque quem quando onde um uma é
        são foi era não se seu sua ao mais muito tudo nunca sempre ninguém segredo história guerra cidade mundo país
        vida morte verdade primeiro primeira último maior pessoas anos dia noite novo velho rei homem mulher crianças
        dinheiro norte sul alemã alemão brasil dentro realmente oculto esquecido este esta isso coreia""",
    "it": """il lo la i gli le di del della dei delle e ed in nel nella per con senza che come perché chi quando dove
        un una uno è sono era fu non si suo sua al alla più molto tutto mai sempre nessuno segreto storia guerra città
        mondo paese vita morte verità primo prima ultimo ultima gente anni giorno notte nuovo vecchio re uomo donna
        bambini soldi nord sud tedesca tedesco italia dentro davvero nascosto dimenticato questo questa corea""",
    "fr": """le la les de du des et en dans par pour avec sans que qui comment pourquoi quand où un une est sont était
        fut ne pas se son sa ses au aux plus très tout jamais toujours personne secret histoire guerre ville monde
        pays vie mort vérité premier première dernier dernière gens ans jour nuit nouveau nouvelle vieux roi homme
        femme enfants argent nord sud allemande allemand france cœur vraiment caché oublié ce cette cet corée""",
    "nl": """de het een en van in op met voor door naar uit aan bij over onder tegen zonder is was:0.5 zijn waren werd
        wordt niet geen hoe waarom wat wie wanneer waar die dat deze dit ook nog maar of:0.5 alles nooit altijd
        niemand geheim geschiedenis oorlog stad wereld land leven dood waarheid eerste laatste grootste mensen jaar
        jaren dag nacht nieuw nieuwe oud oude koning man vrouw kinderen geld noord zuid duitse duitsland nederland
        binnen echt verborgen vergeten hun haar zij hij wij bouwde""",
    "sv": """och i på av för med till från om som att det den de en ett är var har hade inte hur varför vad vem när
        där alla allt aldrig alltid ingen hemlighet historia krig kriget stad staden världen värld land landet liv
        livet död döden sanning första sista största människor år dag natt ny nya gammal kung man kvinna barn pengar
        norr söder tyska tysk sverige inuti verkligen dold glömda byggde blev""",
    "da": """og i på af for med til fra om som at det den de en et er var har havde ikke hvordan hvorfor hvad hvem
        hvornår hvor alle alt aldrig altid ingen hemmelighed historie krig by verden land liv død sandhed første
        sidste største mennesker år dag nat ny gammel konge mand kvinde børn penge nord syd tyske tysk danmark inde
        virkelig skjult glemt byggede blev""",
    "no": """og i på av for med til fra om som at det den de en et er var har hadde ikke hvordan hvorfor hva hvem når
        hvor alle alt aldri alltid ingen hemmelighet historie krig by verden land liv død sannhet første siste største
        mennesker år dag natt ny gammel konge mann kvinne barn penger nord sør tyske tysk norge inne virkelig skjult
        glemt bygde ble""",
    "fi": """ja on oli ei se ne että kun mutta tai kuin miten miksi mitä mikä kuka missä milloin kaikki aina koskaan
        salaisuus historia sota kaupunki maailma maa elämä kuolema totuus ensimmäinen viimeinen suurin ihmiset vuotta
        päivä yö uusi vanha kuningas mies nainen lapset rahaa pohjois etelä saksalainen suomi sisällä todella""",
    "tr": """ve bir bu şu için ile gibi kadar nasıl neden niçin ne kim nerede en çok daha her hiç değil var yok oldu
        olan olarak mi mı mu mü da de ki sır sırrı gizli tarih tarihi savaş şehir şehri dünya ülke hayat ölüm gerçek
        gerçeği ilk son büyük insanlar yıl gün gece yeni eski kral adam kadın çocuklar para kuzey güney alman türk
        türkiye içinde içindeki kore""",
    "ro": """și în la de din cu pe pentru care ce cum cine când unde un o este sunt era nu se sa al ai mai foarte tot
        niciodată mereu nimeni secret secretul istorie istoria război oraș orașul lume lumea țară țara viață moarte
        adevăr adevărul primul ultimul cel oameni ani zi noapte nou vechi rege om femeie copii bani nord sud germană
        german românia interiorul""",
    "hu": """a az és egy nem is hogy de meg mint miért hogyan mi ki mikor hol van volt lesz már még csak minden soha
        mindig senki titok titka története történet háború város világ ország élet halál igazság első utolsó
        legnagyobb emberek év nap éjszaka új régi király férfi nő gyerekek pénz észak dél német magyar magyarország
        belül""",
    "hr": """i u na je se da za od do s sa iz o po kako zašto što tko kada gdje koji koja koje su bio bila bilo nije
        ili ali samo već još tajna povijest rat grad svijet zemlja život smrt istina prvi posljednji najveći ljudi
        godina dan noć novi stari kralj čovjek žena djeca novac sjeverna južna njemački hrvatska unutar stvarno""",
    "sl": """in v na je se da za od do s z iz o po kako zakaj kaj kdo kdaj kje ki so bil bila bilo ni ali samo že še
        skrivnost zgodovina vojna mesto svet država življenje smrt resnica prvi zadnji največji ljudje let dan noč nov
        star kralj človek ženska otroci denar severna južna nemški slovenija znotraj""",
    "id": """yang dan di ke dari ini itu dengan untuk pada adalah tidak bagaimana mengapa kenapa apa siapa kapan
        dimana sebuah seorang akan telah sudah juga rahasia sejarah perang kota dunia negara hidup kematian kebenaran
        pertama terakhir terbesar orang tahun hari malam baru lama raja pria wanita anak uang utara selatan jerman
        indonesia dalam""",
    "tl": """ang ng sa mga na at ay ito si ni kung bakit paano ano sino kailan saan isang hindi lahat lihim kasaysayan
        digmaan lungsod mundo bansa buhay kamatayan katotohanan""",
    "vi": """và của là có không những một các trong cho với được người tại sao như thế nào bí mật lịch sử chiến tranh
        thành phố thế giới""",
}
# a few spellings that go only with one language (0.5 a word): they help a title typed without its accents
_GRAMS = {
    "pl": ("rz", "szcz", "cz", "sz", "dz", "ych", "ego", "iej", "owie", "ości"),
    "de": ("sch", "tsch", "ung", "heit", "keit", "lich", "chen", "ß"),
    "en": ("th", "wh", "ing", "ough", "tion"),
    "nl": ("ij", "oe", "aa", "uu", "tje"),
    "cs": ("ství",),
    "es": ("ción", "ll", "ñ"),
    "pt": ("ção", "lh", "nh"),
    "it": ("zione", "gli", "zz"),
    "fr": ("eau", "aux", "ouv"),
}
# what comes after an apostrophe: Turkish case endings ("Kore'nin"), English "'s" / "n't" — and the elided French and
# Italian articles before one ("l'Allemagne", "dell'Italia")
_TR_ENDINGS = {"nin", "nın", "nun", "nün", "in", "ın", "un", "ün", "de", "da", "te", "ta", "den", "dan", "ten", "tan",
               "e", "a", "ye", "ya", "i", "ı", "u", "ü", "yi", "yı", "yu", "yü", "le", "la", "ler", "lar", "deki",
               "daki", "teki", "taki"}
_EN_ENDINGS = {"s", "t", "re", "ve", "ll", "d", "m"}
_FR_ELIDED = {"l", "d", "qu", "j", "n", "c", "jusqu", "lorsqu", "puisqu"}
_IT_ELIDED = {"l", "d", "dell", "all", "nell", "sull", "dall", "un", "quest", "c"}

_WORD_LANGS: dict = defaultdict(dict)        # word -> {code: weight}
for _c, _ws in _WORDS.items():
    for _w in _ws.split():
        _w, _, _wt = _w.partition(":")      # "of:0.5" — a word another language uses far more
        _WORD_LANGS[_w][_c] = float(_wt or 1.0)
for _c, _ws in _WORDS.items():               # the same word typed without its accents counts a little less
    for _w in _ws.split():
        _w, _, _wt = _w.partition(":")
        _f = _fold(_w)
        if _f != _w and _c not in _WORD_LANGS[_f]:
            _WORD_LANGS[_f][_c] = 0.75 * float(_wt or 1.0)
_STRONG_OF = {ch: c for c, chars in _STRONG.items() for ch in chars}
_WEAK_OF = {ch: cs.split() for ch, cs in _WEAK.items()}

# alphabets that name their language outright
_SCRIPTS = (
    ("hangul", r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]"), ("kana", r"[\u3040-\u30ff]"),
    ("han", r"[\u4e00-\u9fff\u3400-\u4dbf]"), ("cyrillic", r"[\u0400-\u04ff]"), ("greek", r"[\u0370-\u03ff]"),
    ("hebrew", r"[\u0590-\u05ff]"), ("arabic", r"[\u0600-\u06ff\u0750-\u077f]"), ("devanagari", r"[\u0900-\u097f]"),
    ("bengali", r"[\u0980-\u09ff]"), ("thai", r"[\u0e00-\u0e7f]"),
)
_TOKEN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")


def _result(c: str, confidence: str, why: str = "") -> dict:
    if not c or c not in LANGS:
        return {"code": "", "name": "", "native": "", "tier": "", "confidence": "unsure", "why": why}
    return {"code": c, "name": LANGS[c][0], "native": LANGS[c][1], "tier": LANGS[c][2], "confidence": confidence,
            "why": why}


def _by_script(text: str, letters: int):
    """A non-Latin alphabet that is most of the letters: (code, confidence, why) or None."""
    counts = {k: len(re.findall(rx, text)) for k, rx in _SCRIPTS}
    k, n = max(counts.items(), key=lambda kv: kv[1])
    if n < 2 or n * 2 <= letters:
        return None
    conf = "high" if n >= 3 else "low"
    low = text.lower()
    if k == "cyrillic":
        if re.search(r"[іїєґ]", low):
            c = "uk"
        elif re.search(r"[ђјљњћџ]", low):
            c = "sr"
        elif "ъ" in low and not re.search(r"[ыэ]", low):
            c = "bg"
        else:
            c = "ru"
        if n < 6:
            conf = "low"
    elif k == "arabic":
        c = "ur" if re.search(r"[ٹڈڑںے]", text) else "fa" if re.search(r"[پچژگ]", text) else "ar"
    else:
        c = {"hangul": "ko", "kana": "ja", "han": "ja" if counts["kana"] else "zh", "greek": "el", "hebrew": "he",
             "devanagari": "hi", "bengali": "bn", "thai": "th"}[k]
    return c, conf, f"{k} alphabet"


def detect(text) -> dict:
    """The language a title or a script is written in: {"code", "name", "native", "tier", "confidence", "why"}.

    confidence "high": enough of it says so and nothing else comes close — Auto uses it; "low": a guess (the composer
    shows it with a question mark); "unsure": nothing to go by (a title of names: "Hamhung", "Kim Jong Un", "NK 2026").
    A script is long, so it is always high when it is in any language of the list."""
    t = unicodedata.normalize("NFC", str(text or ""))[:12000].replace("\u0307", "")
    letters = sum(ch.isalpha() for ch in t)
    if not letters:
        return _result("", "unsure", "no letters")
    hit = _by_script(t, letters)
    if hit:
        return _result(hit[0], hit[1], hit[2])
    score: dict = defaultdict(float)
    why: dict = defaultdict(list)
    first = True
    for m in _TOKEN.finditer(t):
        raw = m.group(0)
        parts = re.split(r"['’]", raw)
        mid_cap = (not first) and raw[:1].isupper()      # a capital inside a title may be a name: weighs less
        first = False
        for i, part in enumerate(parts):
            w = part.lower()
            if not w:
                continue
            # an apostrophe: what is around it says a lot ("Kore'nin", "Korea's", "l'Allemagne")
            if i > 0:
                if w in _TR_ENDINGS and len(parts) == 2 and len(w) >= 2:
                    score["tr"] += 1.0
                if w in _EN_ENDINGS:
                    score["en"] += 1.0
                if w in _TR_ENDINGS or w in _EN_ENDINGS:
                    continue
            if i < len(parts) - 1:
                if w in _FR_ELIDED:
                    score["fr"] += 1.0
                if w in _IT_ELIDED:
                    score["it"] += 1.0
                if w in _FR_ELIDED or w in _IT_ELIDED:
                    continue
            for c, wt in (_WORD_LANGS.get(w) or {}).items():
                score[c] += wt
                if len(why[c]) < 4:
                    why[c].append(w)
            strong = {_STRONG_OF[ch] for ch in w if ch in _STRONG_OF}
            for c in strong:
                score[c] += 1.5 if mid_cap else 3.0
                if len(why[c]) < 4:
                    why[c].append(w)
            weak = set()
            for ch in w:
                weak.update(_WEAK_OF.get(ch, ()))
            for c in weak - strong:
                score[c] += 0.5
            for c, grams in _GRAMS.items():
                if any(g in w for g in grams):
                    score[c] += 0.5
    if not score:
        return _result("", "unsure", "no word or letter of any language")
    ranked = sorted(score.items(), key=lambda kv: -kv[1])
    best, s1 = ranked[0]
    s2 = ranked[1][1] if len(ranked) > 1 else 0.0
    said = ", ".join(why[best]) or "spelling"
    if s1 >= 3 and s1 >= 1.5 * s2 and s1 - s2 >= 2:
        return _result(best, "high", said)
    if s1 >= 1 and s1 > s2:
        return _result(best, "low", said)
    return _result("", "unsure", "too little to tell" if s1 < 1 else f"{best} or {ranked[1][0]}")


# ── the language one video is made in ──────────────────────────────────────────────────────────────────────────────
def resolve(title: str, asked="", script: str = "", style_lang="") -> dict:
    """The language of one video: {"code", "name", "native", "tier", "source", "confidence", "detected"}.

    source "script"  — a pasted script (or the words of your recording) read with high confidence: it is what is
                       spoken, so every word on screen must follow it, whatever was picked;
           "chosen"  — the language you picked (anything but Auto / "");
           "title"   — Auto: the title, read with high confidence;
           "style"   — the style's own language (the title says too little — a name, a place);
           "default" — English.
    A language with no font for its alphabet (tier "none") is never chosen by Auto. "detected" is what the title
    alone says (the composer shows it)."""
    det = detect(title)
    out = lambda c, src, conf="high": dict(_result(c, conf), source=src, detected=det)   # noqa: E731
    if str(script or "").strip():
        d = detect(script)
        if d["confidence"] == "high" and d["tier"] != "none":
            return out(d["code"], "script")
    a = str(asked or "").strip()
    if a and a.lower() not in AUTO:
        c = code(a)
        if c:
            return out(c, "chosen")
        clean = re.sub(r"[^\w ()\-]", "", a)[:40].strip()
        if clean:                                   # a language this table does not know: still the one asked for
            return {"code": "", "name": clean, "native": clean, "tier": "", "confidence": "high", "why": "",
                    "source": "chosen", "detected": det}
    if det["confidence"] == "high" and det["tier"] != "none":
        return out(det["code"], "title")
    c = code(style_lang)
    if c:
        return out(c, "style", det["confidence"] if det["code"] == c else "high")
    return out("en", "default")


# ── what the prompts say ───────────────────────────────────────────────────────────────────────────────────────────
def _plain(lang) -> str:
    return name(lang) or str(lang or "").split("(")[0].strip()


def system_line(lang) -> str:
    """The sentence Claude Code's system prompt carries while a video is made: the run's language, and that nothing
    about the person running the tool — the e-mail address Claude Code injects, a name — says anything about it (a
    Czech e-mail turned an English channel's lines Czech, 10-14). "" without a language."""
    L = _plain(lang)
    if not L:
        return ""
    return (f"LANGUAGE: the video this is for is in {L}, so every word a viewer will see or hear — the script, titles, "
            f"labels, captions, cards, headlines, quotes, descriptions — is in {L} unless this message explicitly asks "
            f"for another language (search queries, image prompts, notes, JSON keys and listed values stay as the "
            f"message asks), and nothing about the person running this tool — their e-mail address, name, profile, "
            f"interface or location — says anything about the language.")


def screen_line(lang) -> str:
    """One sentence for a prompt that writes words for the screen. "" without a language."""
    L = _plain(lang)
    if not L:
        return ""
    return (f"LANGUAGE: this video is in {L} — every word the viewer reads on screen is in {L}: names of people, "
            f"places and works stay as they are spelled, dates and figures are written the way {L} writes them, and "
            f"anything quoted from a source in another language is given translated into {L}.")

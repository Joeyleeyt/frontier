"""local_clone_worker.py — Chatterbox Multilingual V3 (MLX) in its own process for local_clone.py (runs in
~/.frontier/local-voice/clone-venv, never in Frontier's own Python). One JSON line in, one JSON line out:

    in   {"text": "...", "ref": "/path/ref.wav", "lang": "en", "out": "/path/piece.wav", "seed": 1001, "spell": "pt"}
    out  {"ok": true, "secs": 12.3, "said": "..."}   or   {"ok": false, "error": "..."}

"spell" (a num2words language) says the text's numbers as words first: the model misreads digits in most languages.

The first line is {"ready": true} once the model is loaded. A recording's voice print (prepare_conditionals) is made
once and kept. stdout carries only these lines.

    python local_clone_worker.py <model dir or repo id>
"""
import json
import re
import sys
import wave

YEAR = {"nl", "da", "no"}             # num2words says a year as a year here ("negentien honderd vijfentwintig")
# a 4-digit number after one of these is a year (no gender): "em 1943", "nel 1925"; else a count ("1.500 pessoas")
YEAR_PREP = {"em", "de", "do", "da", "no", "nos", "desde", "até", "ate", "entre", "durante", "in", "nel", "del", "dal",
             "nell", "dell", "al", "fino", "verso", "dopo", "anno", "ano"}
# a noun after a number that makes it feminine (pt: duas, duzentas, uma; it: una) — num2words has no gender
FEM_END = {"pt": ("a", "as", "ã", "ãs", "ção", "ções", "dade", "dades", "gem", "gens"), "it": ("a", "à")}
FEM = {"pt": {"mulher", "mulheres", "vez", "vezes", "noite", "noites", "parte", "partes", "morte", "mortes", "gente",
              "lei", "leis", "cor", "cores", "flor", "flores", "dor", "dores", "rede", "redes", "torre", "torres",
              "ponte", "pontes", "fonte", "fontes", "série", "séries", "espécie", "espécies", "tarde", "tardes", "mãe",
              "mães", "nave", "naves", "chave", "chaves", "classe", "classes", "fase", "fases", "base", "bases"},
       "it": {"donne", "notte", "notti", "volte", "parte", "parti", "città", "persone", "ore"}}
MASC = {"pt": {"dia", "dias", "problema", "problemas", "sistema", "sistemas", "programa", "programas", "mapa", "mapas",
               "planeta", "planetas", "tema", "temas", "clima", "climas", "idioma", "idiomas", "poema", "poemas",
               "drama", "dramas", "cinema", "cinemas", "dilema", "dilemas", "esquema", "esquemas", "diploma",
               "diplomas", "fantasma", "fantasmas", "telefonema", "telefonemas", "papa", "papas", "grama", "gramas",
               "quilograma", "quilogramas", "cometa", "cometas", "pijama", "pijamas", "guarda", "guardas"},
        "it": {"problema", "sistema", "programma", "tema", "clima", "pianeta", "poeta", "dramma", "cinema", "papa",
               "diploma", "panorama", "pigiama", "cometa", "giorno"}}
NOT_NOUN = {"a", "as", "à", "às", "da", "das", "na", "nas", "pela", "pelas", "para", "uma", "era", "ela", "essa",
            "esta", "cada", "toda", "sua", "nossa", "contra", "ainda", "nunca", "agora", "apenas", "cerca", "fora",
            "embora", "sobre", "entre", "lá", "já", "quase", "mesma", "ha", "va", "sta", "aveva", "stava", "ancora",
            "sempre", "contro", "sopra", "già", "là", "qua", "ora", "prima", "dopo", "fa", "circa"}
IT_NOT_NOUN = {"su", "di", "e", "o", "a", "per", "tra", "fra", "contro", "in", "da", "con", "è", "ha", "fa"}
UNITS = {"pt": {"km/h": ("quilômetro por hora", "quilômetros por hora"), "kg": ("quilo", "quilos"),
                "km": ("quilômetro", "quilômetros"), "cm": ("centímetro", "centímetros"),
                "mm": ("milímetro", "milímetros"), "ml": ("mililitro", "mililitros"), "m": ("metro", "metros"),
                "g": ("grama", "gramas"), "l": ("litro", "litros"), "%": ("por cento", "por cento")},
         "it": {"km/h": ("chilometro orario", "chilometri orari"), "kg": ("chilo", "chili"),
                "km": ("chilometro", "chilometri"), "cm": ("centimetro", "centimetri"),
                "mm": ("millimetro", "millimetri"), "ml": ("millilitro", "millilitri"), "m": ("metro", "metri"),
                "g": ("grammo", "grammi"), "l": ("litro", "litri"), "%": ("per cento", "per cento")}}
DEGREES = {"pt": ("graus", "graus Celsius", "graus Fahrenheit"), "it": ("gradi", "gradi", "gradi Fahrenheit")}
MINUS = {"pt": "menos", "it": "meno"}
_LETTER = r"[^\W\d_ºª]"


def _feminine(lang: str, nxt: str) -> bool:
    w = nxt.lower()
    if not w or w in NOT_NOUN or w in MASC.get(lang, ()):
        return False
    return w in FEM.get(lang, ()) or w.endswith(FEM_END.get(lang, ("\0",)))


def _gender(lang: str, words: str, n: int, nxt: str) -> str:
    """num2words' masculine words for n, in the gender of the noun after it (pt / it)."""
    if lang == "pt" and _feminine(lang, nxt):
        head, tail = "", words                                     # (dois milhões e quinhentas mil pessoas)
        cut = list(re.finditer(r"\b(?:milhão|milhões|bilhão|bilhões)\b", words))
        if cut:
            head, tail = words[:cut[-1].end()], words[cut[-1].end():]
        tail = re.sub(r"\bum\b", "uma", tail)
        tail = re.sub(r"\bdois\b", "duas", tail)
        return head + re.sub(r"entos\b", "entas", tail)           # duzentos -> duzentas … novecentos -> novecentas
    if lang == "it" and n == 1:                                    # un uomo, uno zio, una donna, un'amica
        w = nxt.lower()
        if not w or w in IT_NOT_NOUN:
            return words
        if _feminine(lang, w):
            return "un'\1" if w[0] in "aeiouàèéìòù" else "una"          # (\1: no space after un')
        return "uno" if re.match(r"s[^aeiou]|z|gn|ps|pn|x|y|i[aeiou]", w) else "un"
    return words


def _units(text: str, lang: str) -> str:
    """10kg / 100 m / 25% / 40°C / 21h30 / -20 / G7 said the way they are read, the number still in digits."""
    if lang not in UNITS:
        return text
    plain, cel, fah = DEGREES[lang]
    t = re.sub(r"(?<![\w.,-])-(?=\d)", MINUS[lang] + " ", text)
    if lang == "pt":                                               # 21h30 -> 21 horas e 30
        t = re.sub(r"\b(\d{1,2})h(\d{2})?\b",
                   lambda m: f"{m.group(1)} {'hora' if m.group(1) in ('1', '01') else 'horas'}"
                             + (f" e {m.group(2)}" if m.group(2) else ""), t)
    t = re.sub(r"\b([01]?\d|2[0-4]):([0-5]\d)\b", lambda m: f"{m.group(1)} e {m.group(2)}", t)
    t = re.sub(r"(\d)\s?°\s?C\b", rf"\1 {cel}", t)
    t = re.sub(r"(\d)\s?°\s?F\b", rf"\1 {fah}", t)
    if lang == "it":                                               # 1° maggio, 2° posto: an ordinal; else degrees
        t = re.sub(r"\b(\d+)\s?°(?=(\s*" + _LETTER + ")?)",
                   lambda m: m.group(0) if m.group(2) and int(m.group(1)) <= 31 else f"{m.group(1)} {plain}", t)
    else:
        t = re.sub(r"(\d)\s?°", rf"\1 {plain}", t)

    def unit(m):
        one, more = UNITS[lang][m.group(2).lower()]
        return f"{m.group(1)} {one if m.group(1) in ('1', '01') else more}"
    keys = "|".join(re.escape(k) for k in sorted(UNITS[lang], key=len, reverse=True))
    t = re.sub(rf"(\d+(?:[.,]\d+)?)\s?({keys})(?!{_LETTER}|/)", unit, t, flags=re.I)
    return re.sub(rf"(?<={_LETTER})(?=\d)|(?<=\d)(?={_LETTER})", " ", t)      # G7 -> G 7, MP3 -> MP 3


def spell(text: str, lang: str) -> str:
    """The numbers in `text` as words in `lang` (num2words): "3,000" / "3 000" is one number, a decimal stays, 1º /
    1ª (and 1° maggio) an ordinal, units / degrees / times / minus said as words; in pt / it a count takes the gender
    of the noun after it (a year after em / nel … never does)."""
    from num2words import num2words
    t = re.sub(r"\b\d{1,3}(?:[   .,'’]\d{3})+\b", lambda m: re.sub(r"\D", "", m.group()), text)
    t = _units(t, lang)

    def say(m):
        if m.group(1) or m.group(3):                     # a decimal (3.5 / 3,5): left to the model
            return m.group(0)
        n, rest = int(m.group(2)), m.string[m.end():]
        try:
            o = re.match(r"\.?([º°ª])", rest)
            if o:                                        # (its sign is dropped by the sub below)
                words = num2words(n, lang=lang, to="ordinal")
                return re.sub(r"o\b", "a", words) + "\0" if o.group(1) == "ª" else words + "\0"
            nxt = re.match(r"\s+(?:mil\s+)?([^\W\d_][\w']*)", rest)       # (pt: duzentas mil pessoas)
            prev = re.search(r"(\w+)['’]?\s*$", m.string[:m.start()])
            year = len(m.group(2)) == 4 and 1000 <= n <= 2099 and (
                not nxt or bool(prev and prev.group(1).lower() in YEAR_PREP))
            words = num2words(n, lang=lang, to="year" if year and lang in YEAR else "cardinal")
            return words if year else _gender(lang, words, n, nxt.group(1) if nxt else "")
        except Exception:                                # noqa: BLE001 - the digits stay
            return m.group(2)
    said = re.sub(r"(\d[.,])?(\d+)([.,]\d)?", say, t)
    said = re.sub("\x01\\s*", "", said)
    return re.sub(r"\0\.?[º°ª]", "", said).replace("\0", "")


def main() -> int:
    model_path = sys.argv[1]
    out = sys.stdout
    sys.stdout = sys.stderr
    try:
        import numpy as np
        import mlx.core as mx
        from mlx_audio.tts.utils import load_model
        m = load_model(model_path)
    except Exception as e:                               # noqa: BLE001 - the parent shows it
        out.write(json.dumps({"ready": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}) + "\n")
        out.flush()
        return 1
    out.write(json.dumps({"ready": True}) + "\n")
    out.flush()
    conds = {}
    for line in sys.stdin:
        try:
            req = json.loads(line)
            ref = str(req["ref"])
            if ref not in conds:                         # the voice print, as generate(ref_audio=…) makes it
                conds[ref] = m.prepare_conditionals(ref, 24000, exaggeration=0.1)
            mx.random.seed(int(req.get("seed") or 0))
            said = str(req["text"])
            if req.get("spell"):
                said = spell(said, str(req["spell"]))
            chunks, sr = [], 24000
            for r in m.generate(said, conds=conds[ref], lang_code=str(req.get("lang") or "en"), verbose=False):
                chunks.append(np.array(r.audio, dtype=np.float32).reshape(-1))
                sr = int(r.sample_rate)
            a = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
            pcm = (np.clip(a, -1.0, 1.0) * 32767).astype(np.int16)
            with wave.open(str(req["out"]), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes(pcm.tobytes())
            res = {"ok": True, "secs": round(len(pcm) / float(sr), 3), "said": said}
        except Exception as e:                           # noqa: BLE001 - one piece failed, the worker lives on
            res = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}
        out.write(json.dumps(res) + "\n")
        out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())

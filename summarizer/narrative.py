"""Narasi berbasis aturan (tanpa AI): membandingkan keunggulan antar-emiten dan antarsektor.

Gaya: formal ala riset, pola angka "mengalami kenaikan sebesar X% YoY menjadi [nilai] di [periode]".
Tanpa kata informal (motor, lonjakan, anjlok, meroket), tanpa tanda kurung bertumpuk, dan tidak menyebut
emiten yang tidak diulas. Keunggulan/kelemahan hanya disebut bila angkanya memang mendukung.
Setiap angka dicatat di `facts` agar bisa diperiksa ulang (dipakai juga untuk tahap parafrase Claude).
"""
import logging
from collections import Counter
from dataclasses import dataclass, field

from core import config as cfg
from core.fmt import idn, money, mult, pct
from summarizer.metrics import PILLARS

log = logging.getLogger(__name__)
SEC_ID = cfg.SETTINGS.get("sector_id", {})
PILLAR_ID = {"growth": "pertumbuhan laba", "profitability": "profitabilitas", "resilience": "ketahanan neraca",
             "quality": "kualitas laba"}
PILLAR_TITLE = {"growth": "Pertumbuhan Laba", "profitability": "Profitabilitas", "resilience": "Ketahanan Neraca",
                "quality": "Kualitas Laba"}
BANNED = ("motor", "lonjakan", "melonjak", "anjlok", "meroket", "terjun bebas", "ambruk", "--", "((")
ICR_CAP = cfg.SCORING.get("icr_cap", 100)


@dataclass
class Narrative:
    title: str
    highlights: list = field(default_factory=list)
    paragraphs: list = field(default_factory=list)
    catalysts_title: str = ""
    catalysts: list = field(default_factory=list)
    risks_title: str = ""
    risks: list = field(default_factory=list)
    watch: list = field(default_factory=list)
    link: str = ""
    facts: list = field(default_factory=list)

    def text(self) -> str:
        out = ["**Highlight**", "\n".join(f"• {h}" for h in self.highlights)]
        out += [p for p in self.paragraphs if p]
        if self.catalysts:
            out += [f"**{self.catalysts_title}**", "\n".join(f"• {c}" for c in self.catalysts)]
        if self.risks:
            out += [f"**{self.risks_title}**", "\n".join(f"• {c}" for c in self.risks)]
        if self.watch:
            out += ["**Hal yang perlu diperhatikan**", "\n".join(f"{i}. {w}" for i, w in enumerate(self.watch, 1))]
        if self.link:
            out.append(self.link)
        txt = "\n\n".join(out)
        own = " ".join([self.title] + self.highlights + self.paragraphs + self.watch).lower()   # kalimat buatan bot saja
        for b in BANNED:
            if b in own:
                log.error("Pola terlarang %r di narasi '%s' — periksa aturan kalimat.", b, self.title)
        return txt

    def markdown(self) -> str:
        return f"# {self.title}\n\n" + self.text()


def sector_id(sec: str) -> str:
    return SEC_ID.get(sec, sec)


def join_id(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " dan " + items[-1]


GROWTH_NAME = {"np_yoy": "laba bersih", "op_yoy": "laba operasional", "rev_yoy": "pendapatan", "ppop_yoy": "PPOP",
               "nii_yoy": "pendapatan bunga bersih", "loan_yoy": "kredit"}


class Writer:
    """Pembentuk kalimat; setiap angka dicatat ke daftar fakta."""

    def __init__(self, label: str):
        self.label = label
        self.facts: list = []

    def _f(self, ticker, key, text):
        self.facts.append({"ticker": ticker, "key": key, "text": text})
        return text

    def p(self, s, key, d=1):                      # besaran persen tanpa tanda (arah ditulis dengan kata)
        v = s.m.v.get(key)
        return self._f(s.m.ticker, key, pct(abs(v), d) if v is not None else "n.a.")

    def money(self, s, key="np"):
        return self._f(s.m.ticker, key, money(s.m.v.get(key), s.m.unit))

    def x(self, s, key):
        return self._f(s.m.ticker, key, mult(s.m.v.get(key)))

    # ------------------------------------------------ kalimat baku laba bersih
    def np_sentence(self, s) -> str:
        t, stt, gv = s.m.ticker, s.m.status.get("np_yoy"), s.m.v.get("np_yoy")
        if stt == "turnaround":
            return f"{t} berbalik mencatat laba bersih sebesar {self.money(s)} di {self.label}"
        if stt == "to_loss":
            return f"{t} berbalik mencatat rugi bersih sebesar {self.money(s)} di {self.label}"
        if stt == "loss":
            return f"{t} masih mencatat rugi bersih sebesar {self.money(s)} di {self.label}"
        if gv is None:
            return f"Laba bersih {t} tercatat sebesar {self.money(s)} di {self.label}"
        if gv >= 1:
            kali = self._f(t, "np_x", f"{idn(s.m.v['np'] / s.m.v['np_py'], 1)} kali")
            return (f"Laba bersih {t} meningkat menjadi {self.money(s)} di {self.label}, atau {kali} lipat "
                    f"dibanding periode yang sama tahun lalu")
        arah = "kenaikan" if gv >= 0 else "penurunan"
        return f"Laba bersih {t} mengalami {arah} sebesar {self.p(s, 'np_yoy')} YoY menjadi {self.money(s)} di {self.label}"

    # ------------------------------------------------ keunggulan: metrik dengan persentil tertinggi yang memang baik
    def _good(self, s, k) -> str | None:
        v, st = s.m.v.get(k), s.m.status.get(k)
        if k in GROWTH_NAME:
            if st == "turnaround" and k == "np_yoy":
                return "laba bersih yang berbalik positif"
            if v is None or v <= 0.02:
                return None
            noun = "pertumbuhan" if k == "loan_yoy" else "kenaikan"
            return f"{noun} {GROWTH_NAME[k]} sebesar {self.p(s, k)}"
        if v is None:
            return None
        if k == "roe":
            return f"ROE sebesar {self.p(s, k)}" if v >= 0.12 else None
        if k == "opm":
            return f"margin operasional sebesar {self.p(s, k)}" if v >= 0.10 else None
        if k == "npm":
            return f"margin laba bersih sebesar {self.p(s, k)}" if v >= 0.08 else None
        if k == "nim":
            return f"NIM sebesar {self.p(s, k)}" if v >= 0.04 else None
        if k == "cir":
            return f"rasio biaya terhadap pendapatan (CIR) yang efisien sebesar {self.p(s, k)}" if v <= 0.45 else None
        if k == "nde":
            if v <= -0.05:
                return f"posisi kas bersih setara {self._f(s.m.ticker, k, pct(-v))} dari ekuitas"
            if v < 0:
                return "posisi kas bersih"
            return f"rasio utang bersih terhadap ekuitas yang rendah sebesar {self.p(s, k)}" if v <= 0.3 else None
        if k == "icr":
            if v >= ICR_CAP:
                return "beban bunga yang tidak material"
            return f"interest coverage sebesar {self._f(s.m.ticker, k, mult(v, 1 if v >= 10 else 2))}" if v >= 5 else None
        if k == "coc":
            return f"cost of credit yang rendah sebesar {self.p(s, k, 2)}" if v <= 0.015 else None
        if k == "eq_assets":
            return f"rasio ekuitas terhadap aset sebesar {self.p(s, k)}" if v >= 0.12 else None
        if k == "cfo_np":
            return f"arus kas operasi setara {self.x(s, k)} laba bersih" if v >= 1.0 else None
        if k == "prov_vs_loan":
            return (f"pertumbuhan kredit sebesar {self.p(s, 'loan_yoy')} yang melampaui pertumbuhan beban pencadangan"
                    if v > 0 and (s.m.v.get("loan_yoy") or 0) > 0 else None)
        return None

    def strength(self, s, pillar) -> str:
        keys = [k for k, _ in PILLARS["bank" if s.m.bank else "nonbank"][pillar]]
        order = sorted(keys, key=lambda k: -s.pct.get(k, -1))
        if pillar == "growth" and s.pct.get("np_yoy", 0) >= 60:
            order = ["np_yoy"] + [k for k in order if k != "np_yoy"]
        for k in order:
            ph = self._good(s, k)
            if ph:
                return ph
        return f"skor {PILLAR_ID[pillar]} yang lebih tinggi dibanding emiten pembanding"

    # ------------------------------------------------ kelemahan: hanya bila angkanya memang lemah
    def _bad(self, s, k) -> str | None:
        v, st = s.m.v.get(k), s.m.status.get(k)
        if k in GROWTH_NAME:
            if k == "np_yoy" and st == "to_loss":
                return "laba bersih yang berbalik menjadi rugi"
            if k == "np_yoy" and st == "loss":
                return "rugi bersih yang berlanjut"
            if v is None:
                return None
            if v < 0:
                return f"{'penyusutan' if k == 'loan_yoy' else 'penurunan'} {GROWTH_NAME[k]} sebesar {self.p(s, k)}"
            if k == "np_yoy" and v < 0.05:
                return f"pertumbuhan laba bersih yang terbatas sebesar {self.p(s, k)}"
            return None
        if v is None:
            return None
        if k == "roe":
            return ("ROE yang negatif" if v < 0 else f"ROE yang relatif rendah sebesar {self.p(s, k)}") if v < 0.10 else None
        if k == "opm":
            return f"margin operasional yang tipis sebesar {self.p(s, k)}" if v < 0.05 else None
        if k == "npm":
            return f"margin laba bersih yang tipis sebesar {self.p(s, k)}" if 0 <= v < 0.03 else None
        if k == "nim":
            return f"NIM yang relatif rendah sebesar {self.p(s, k)}" if v < 0.04 else None
        if k == "cir":
            return f"rasio biaya terhadap pendapatan (CIR) yang tinggi sebesar {self.p(s, k)}" if v > 0.5 else None
        if k == "nde":
            return f"rasio utang bersih terhadap ekuitas yang tinggi sebesar {self.p(s, k)}" if v > 0.5 else None
        if k == "icr":
            return f"interest coverage yang terbatas sebesar {self.x(s, k)}" if v < 3 else None
        if k == "coc":
            return f"cost of credit sebesar {self.p(s, k, 2)}" if v > 0.015 else None
        if k == "eq_assets":
            return f"rasio ekuitas terhadap aset yang tipis sebesar {self.p(s, k)}" if v < 0.10 else None
        if k == "cfo_np":
            if v < 0:
                return "arus kas operasi yang negatif"
            return f"arus kas operasi yang hanya setara {self.x(s, k)} laba bersih" if v < 0.7 else None
        if k == "prov_vs_loan":
            return "beban pencadangan yang tumbuh lebih cepat dari kredit" if v < 0 else None
        return None

    def weakness(self, s, pillar) -> str | None:
        keys = [k for k, _ in PILLARS["bank" if s.m.bank else "nonbank"][pillar]]
        for k in sorted(keys, key=lambda k: s.pct.get(k, 101)):
            ph = self._bad(s, k)
            if ph:
                return ph
        return None

    def main_weakness(self, s) -> str | None:
        for p in sorted(s.pillar, key=lambda k: s.pillar[k]):
            ph = self.weakness(s, p)
            if ph:
                return ph
        return None

    def lead_reason(self, s) -> tuple[str, list]:
        """Dua keunggulan utama (pilar dengan skor tertinggi yang memang didukung angka)."""
        out, used = [], []
        for p in sorted(s.pillar, key=lambda k: -s.pillar[k]):
            ph = self.strength(s, p)
            if not ph.startswith("skor "):
                out.append(ph)
                used.append(p)
            if len(out) == 2:
                break
        return join_id(out) or "skor yang seimbang di seluruh pilar", used


def _numeric_np(group):
    return [s for s in group if s.m.v.get("np_yoy") is not None and not s.m.status.get("np_yoy")]


def _grow(s):
    a, b = s.m.v.get("np"), s.m.v.get("np_py")
    return a is not None and b is not None and a > b


def _group_by_best(w: Writer, members) -> list[str]:
    """'PTBA, ADRO dan ADMR unggul dari sisi pertumbuhan laba, masing-masing dengan ...'."""
    groups: dict[str, list] = {}
    for s in members:
        hi = max(s.pillar, key=lambda k: s.pillar[k])
        if w.strength(s, hi).startswith("skor "):
            continue                                   # tidak ada angka yang mendukung: tidak disebut
        groups.setdefault(hi, []).append(s)
    out = []
    for p, mem in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        phrases = [(s, w.strength(s, p)) for s in mem]
        if len(mem) == 1:
            s, ph = phrases[0]
            out.append(f"{s.m.ticker} unggul dari sisi {PILLAR_ID[p]} dengan {ph}")
        else:
            texts = [ph for _, ph in phrases]
            heads = {t.rsplit(" sebesar ", 1)[0] for t in texts if " sebesar " in t}
            if len(heads) == 1 and all(" sebesar " in t for t in texts):     # metrik sama: angka digabung
                body = f"{heads.pop()} sebesar " + join_id([t.rsplit(' sebesar ', 1)[1] for t in texts])
            else:
                body = join_id(texts)
            out.append(f"{join_id([s.m.ticker for s in mem])} unggul dari sisi {PILLAR_ID[p]}, masing-masing dengan {body}")
    return out


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# =================================================================== A. IHSG
def ihsg(scored, label, top_n, bottom_n, sheet_link, cat_pos, cat_neg) -> Narrative:
    w = Writer(label)
    top, bottom = scored[:top_n], scored[-bottom_n:]
    lead = top[0]
    reason, used = w.lead_reason(lead)
    t_p = used if len(used) == 2 else sorted(lead.pillar, key=lambda k: -lead.pillar[k])[:2]
    n = Narrative(f"{lead.m.ticker} Memimpin Peringkat Kinerja Keuangan {label}, Didukung "
                  f"{PILLAR_TITLE[t_p[0]]} dan {PILLAR_TITLE[t_p[1]]}")
    n.highlights.append(f"{lead.m.ticker} menempati peringkat pertama dengan skor {lead.score:.0f}, ditopang {reason}.")
    num = _numeric_np(scored)
    if num:
        g1 = max(num, key=lambda s: s.m.v["np_yoy"])
        n.highlights.append(w.np_sentence(g1) + ", pertumbuhan tertinggi di antara emiten yang diulas.")
    roe = [s for s in scored if s.m.v.get("roe") is not None]
    if roe:
        r1 = max(roe, key=lambda s: s.m.v["roe"])
        n.highlights.append(f"{r1.m.ticker} mencatat ROE tertinggi sebesar {w.p(r1, 'roe')}.")
    nb = [s for s in scored if not s.m.bank and s.m.v.get("nde") is not None]
    if nb:
        c1 = min(nb, key=lambda s: s.m.v["nde"])
        if c1.m.v["nde"] < 0:
            n.highlights.append(f"{c1.m.ticker} memiliki posisi kas bersih terkuat, setara "
                                f"{w._f(c1.m.ticker, 'nde', pct(-c1.m.v['nde']))} dari ekuitas.")
    worst3 = list(reversed(bottom))[:3]
    wk3 = [(s, w.main_weakness(s)) for s in worst3]
    wk3 = [(s, x) for s, x in wk3 if x]
    if wk3:
        n.highlights.append("Di posisi bawah, skor " + join_id([s.m.ticker for s, _ in wk3]) + " tertahan oleh "
                            + join_id([f"{x} pada {s.m.ticker}" for s, x in wk3]) + ".")

    # paragraf 1: komposisi 10 besar dan sumber keunggulannya
    sec = Counter(s.m.sector for s in top).most_common()
    multi = [(k, v) for k, v in sec if v >= 2]
    single = [k for k, v in sec if v == 1]
    if sec[0][1] >= 2:
        comp = f"Sepuluh emiten teratas didominasi sektor {sector_id(sec[0][0])} sebanyak {sec[0][1]} emiten"
        if len(multi) > 1:
            comp += ", diikuti " + join_id([f"{sector_id(k)} sebanyak {v} emiten" for k, v in multi[1:]])
        if single:
            comp += ", serta masing-masing satu emiten dari sektor " + join_id([sector_id(k) for k in single])
    else:
        comp = "Sepuluh emiten teratas tersebar di berbagai sektor"
    up = sum(_grow(s) for s in top)
    comp += ". " + ("Seluruhnya mencatat kenaikan laba bersih." if up == len(top)
                    else f"Sebanyak {up} emiten di antaranya mencatat kenaikan laba bersih.")
    n.paragraphs.append(comp + " Di bawah " + lead.m.ticker + ", " + "; ".join(_group_by_best(w, top[1:])) + ".")

    # paragraf 2: kontras di 10 besar + pertumbuhan tinggi di luar 10 besar
    sent, cands = [], []
    for s in top:
        hi, lo = max(s.pillar, key=lambda k: s.pillar[k]), min(s.pillar, key=lambda k: s.pillar[k])
        wk = w.weakness(s, lo)
        if s.pillar[hi] >= 80 and s.pillar[lo] <= 35 and wk:
            cands.append((s.pillar[hi] - s.pillar[lo], s, hi, lo, wk))
    for _, s, hi, lo, wk in sorted(cands, key=lambda x: -x[0])[:2]:
        sent.append(f"{s.m.ticker} unggul dari sisi {PILLAR_ID[hi]} dengan {w.strength(s, hi)}, namun {wk} "
                    f"membatasi skor {PILLAR_ID[lo]}.")
    outside = [s for s in scored[top_n:-bottom_n] if s.pillar_rank["growth"] <= 5]
    if outside:
        s = min(outside, key=lambda s: s.pillar_rank["growth"])
        wk = w.main_weakness(s)
        if wk:
            sent.append(f"{'Sebaliknya, ' if sent else ''}{s.m.ticker} mencatat {w.strength(s, 'growth')}, termasuk yang "
                        f"tertinggi, namun belum masuk sepuluh besar karena {wk}.")
    n.paragraphs.append(" ".join(sent))

    # paragraf 3: lima terbawah
    sent = []
    for s in worst3:
        extra = w.weakness(s, "profitability") if s.pillar["profitability"] < 35 else None
        sent.append(w.np_sentence(s) + (f", dengan {extra}" if extra else "") + ".")
    rest = [s for s in bottom if s not in worst3]
    rest = [(s, w.main_weakness(s)) for s in rest]
    rest = [(s, x) for s, x in rest if x]
    if rest:
        sent.append(_cap(join_id([f"skor {s.m.ticker} tertahan oleh {x}" for s, x in rest])) + ".")
    n.paragraphs.append(" ".join(sent))

    n.catalysts_title, n.catalysts = "Potensi katalis positif", cat_pos
    n.risks_title, n.risks = "Sentimen yang perlu dicermati", cat_neg

    watch = []
    for s in top:
        if not s.m.bank and (s.m.v.get("nde") or 0) > 0.5:
            watch.append(f"Rasio utang bersih terhadap ekuitas {s.m.ticker} sebesar {w.p(s, 'nde')} yang membatasi skor ketahanan neraca.")
            break
    for s in top:
        c = s.m.v.get("cfo_np")
        if not s.m.bank and c is not None and c < 0.7 and not any(s.m.ticker in x for x in watch):
            watch.append(f"Arus kas operasi {s.m.ticker} " + ("yang negatif." if c < 0 else
                         f"yang setara {w.x(s, 'cfo_np')} laba bersih, lebih rendah dari laba yang dilaporkan."))
            break
    for s in bottom:
        if s.m.status.get("np_yoy") in ("to_loss", "loss"):
            watch.append(f"Kinerja {s.m.ticker} yang {'berbalik mencatat rugi' if s.m.status['np_yoy'] == 'to_loss' else 'masih mencatat rugi'} di {label}.")
            break
    if len(watch) < 3 and sec[0][1] >= 4:
        watch.append(f"Konsentrasi sektor {sector_id(sec[0][0])} di jajaran sepuluh besar sebanyak {sec[0][1]} emiten.")
    n.watch = watch[:3]
    if sheet_link:
        n.link = f"📊 Ranking lengkap seluruh emiten: [buka spreadsheet]({sheet_link})"
    n.facts = w.facts
    return n


# =================================================================== B. per sektor
def sector(sec, members, label, news) -> Narrative:
    w = Writer(label)
    mem = sorted(members, key=lambda s: s.sector_rank)
    sid = sector_id(sec)
    lead = mem[0]
    reason, used = w.lead_reason(lead)
    t_p = used if len(used) == 2 else sorted(lead.pillar, key=lambda k: -lead.pillar[k])[:2]
    num = _numeric_np(mem)
    g1 = max(num, key=lambda s: s.m.v["np_yoy"]) if num else None
    title = f"Sektor {sid} {label}: {lead.m.ticker} Unggul di {PILLAR_TITLE[t_p[0]]} dan {PILLAR_TITLE[t_p[1]]}"
    if g1 and g1 is not lead and len(mem) >= 3:
        title = f"Sektor {sid} {label}: {lead.m.ticker} Memimpin, {g1.m.ticker} Catat Pertumbuhan Laba Tertinggi"
    n = Narrative(title)
    n.catalysts_title, n.catalysts = "Berita sektor", news
    if len(mem) == 1:
        n.highlights.append(f"{lead.m.ticker} menjadi satu-satunya emiten sektor {sid} dalam ulasan ini, dengan skor {lead.score:.0f}.")
        n.highlights.append(w.np_sentence(lead) + ".")
        n.paragraphs.append(f"Keunggulan {lead.m.ticker} terletak pada {reason}.")
        n.facts = w.facts
        return n

    n.highlights.append(f"{lead.m.ticker} menempati peringkat pertama di sektor {sid} dengan skor {lead.score:.0f}, ditopang {reason}.")
    if g1:
        n.highlights.append(w.np_sentence(g1) + ", tertinggi di sektor.")
    roe = [s for s in mem if s.m.v.get("roe") is not None]
    if roe:
        r1 = max(roe, key=lambda s: s.m.v["roe"])
        if r1 is not lead:
            n.highlights.append(f"{r1.m.ticker} mencatat ROE tertinggi di sektor sebesar {w.p(r1, 'roe')}.")
    res1 = min(mem, key=lambda s: s.sector_pillar_rank["resilience"])
    ph = w.strength(res1, "resilience")
    if res1 is not lead and not ph.startswith("skor ") and len(n.highlights) < 4:
        n.highlights.append(f"{res1.m.ticker} memiliki neraca paling solid di sektor, dengan {ph}.")
    up = sum(_grow(s) for s in mem)
    down = len(mem) - up
    if len(mem) >= 3:
        n.highlights.append(f"Sebanyak {up} emiten mencatat kenaikan laba bersih" +
                            (f", sementara {down} emiten mencatat penurunan." if down else "."))

    bottom_named = mem[-2:] if len(mem) >= 5 else mem[-1:]
    others = [s for s in mem[1:4] if s not in bottom_named]
    grp = _group_by_best(w, others)
    if grp:
        n.paragraphs.append(f"Di bawah {lead.m.ticker}, " + "; ".join(grp) + ".")
    tail, named = [], set()
    for s in mem:
        r, g_ = s.m.v.get("rev_yoy"), s.m.v.get("np_yoy")
        if r is not None and r > 0.05 and ((g_ is not None and g_ < 0) or s.m.status.get("np_yoy") == "to_loss"):
            tail.append(f"{s.m.ticker} mencatat kenaikan pendapatan sebesar {w.p(s, 'rev_yoy')} YoY, namun "
                        + (f"laba bersihnya turun {w.p(s, 'np_yoy')}." if g_ is not None else "berbalik mencatat rugi bersih."))
            named.add(s.m.ticker)
        if len(tail) == 2:
            break
    for s in bottom_named:
        wk = w.main_weakness(s)
        if s is lead or s.m.ticker in named or not wk:
            continue
        tail.append(f"{s.m.ticker} berada di posisi bawah sektor, dengan {wk}.")
    if tail:
        n.paragraphs.append(" ".join(tail))

    watch = []
    for s in mem:
        if not s.m.bank and (s.m.v.get("nde") or 0) > 1.0:
            watch.append(f"Rasio utang bersih terhadap ekuitas {s.m.ticker} sebesar {w.p(s, 'nde')}.")
            break
    for s in mem:
        if s.m.status.get("np_yoy") in ("to_loss", "loss"):
            watch.append(f"{s.m.ticker} yang {'berbalik mencatat rugi' if s.m.status['np_yoy'] == 'to_loss' else 'masih mencatat rugi'} di {label}.")
            break
    for s in mem:
        c = s.m.v.get("cfo_np")
        if len(watch) < 2 and not s.m.bank and c is not None and c < 0.5 and s.sector_rank <= 3:
            watch.append(f"Arus kas operasi {s.m.ticker} " + ("yang negatif." if c < 0 else f"yang setara {w.x(s, 'cfo_np')} laba bersih."))
    n.watch = watch[:2]
    n.facts = w.facts
    return n


# =================================================================== C. antarsektor
def sector_map(rows, scored, label, sheet_link) -> Narrative:
    w = Writer(label)
    k = len(rows)
    lead, last = rows[0], rows[-1]

    def fx(key, text):
        w.facts.append({"ticker": "SECTOR", "key": key, "text": text})
        return text

    by_np = [r for r in rows if r.med["np_yoy"] is not None]
    g1 = max(by_np, key=lambda r: r.med["np_yoy"]) if by_np else None
    p1 = max(rows, key=lambda r: r.med["roe"] if r.med["roe"] is not None else -9)
    bp = sorted(lead.pillar, key=lambda q: -lead.pillar[q])[:2]
    title = f"Peta Sektor {label}: {sector_id(lead.sector)} Memimpin"
    if g1 and g1 is not lead:
        title += f", {sector_id(g1.sector)} Catat Pertumbuhan Laba Tertinggi"
    n = Narrative(title)
    n.highlights.append(f"Sektor {sector_id(lead.sector)} menempati peringkat pertama dengan skor {lead.score:.0f}, "
                        f"unggul dari sisi {PILLAR_ID[bp[0]]} dan {PILLAR_ID[bp[1]]}.")
    if g1:
        n.highlights.append(f"Sektor {sector_id(g1.sector)} mencatat median kenaikan laba bersih tertinggi sebesar "
                            f"{fx('np', pct(g1.med['np_yoy']))} YoY.")
    if p1 is not lead and p1.med["roe"] is not None:
        n.highlights.append(f"Dari sisi profitabilitas, sektor {sector_id(p1.sector)} mencatat median ROE tertinggi "
                            f"sebesar {fx('roe', pct(p1.med['roe']))}.")
    up, down = sum(r.growers for r in rows), sum(r.decliners for r in rows)
    n.highlights.append(f"Secara keseluruhan, {up} emiten mencatat kenaikan laba bersih dan {down} emiten mencatat penurunan.")

    sent = []
    for r in rows:
        g, res = r.pillar_rank["growth"], r.pillar_rank["resilience"]
        if g <= 3 and res >= k - 2:
            sent.append(f"sektor {sector_id(r.sector)} termasuk yang tumbuh paling cepat dengan peringkat pertumbuhan #{g}, "
                        f"namun ketahanan neracanya berada di peringkat #{res}")
        elif res <= 2 and g >= k - 2:
            sent.append(f"sektor {sector_id(r.sector)} memiliki neraca yang solid dengan peringkat ketahanan #{res}, "
                        f"namun pertumbuhan labanya berada di peringkat #{g}")
        if len(sent) == 2:
            break
    par = ""
    if sent:
        par = _cap(sent[0]) + "." + (f" Sebaliknya, {sent[1]}." if len(sent) > 1 else "")
    q1 = min(rows, key=lambda r: r.pillar_rank["quality"])
    if q1.med["cfo_np"] is not None:
        par += (f" Kualitas laba terbaik dicatat sektor {sector_id(q1.sector)}, dengan median arus kas operasi setara "
                f"{fx('cfo', mult(q1.med['cfo_np']))} laba bersih.")
    n.paragraphs.append(par.strip())
    lp = min(last.pillar, key=lambda q: last.pillar[q])
    rk = last.pillar_rank[lp]
    n.paragraphs.append(f"Sektor {sector_id(last.sector)} berada di peringkat terakhir, terutama karena skor "
                        f"{PILLAR_ID[lp]} yang " + ("paling lemah di antara sektor lain." if rk == k
                                                    else f"relatif lemah dengan peringkat #{rk}."))
    watch = []
    small = [r for r in rows if len(r.members) <= 2]
    if small:
        watch.append("Sektor dengan jumlah emiten sedikit, yaitu " + join_id([sector_id(r.sector) for r in small]) +
                     ", lebih sensitif terhadap kinerja satu emiten.")
    neg = [r for r in rows if r.med["np_yoy"] is not None and r.med["np_yoy"] < 0]
    if neg:
        watch.append("Median laba bersih yang menurun di sektor " + join_id([sector_id(r.sector) for r in neg]) + ".")
    n.watch = watch[:2]
    if sheet_link:
        n.link = f"📊 Data lengkap per sektor & emiten: [buka spreadsheet]({sheet_link})"
    n.facts = w.facts
    return n

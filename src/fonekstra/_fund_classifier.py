"""Zero-network deterministic fund classifier, founder extractor, SPK risk & score engine."""

from __future__ import annotations

import re
from typing import Any

# Proper Turkish display names for all 54 TEFAS allocation asset codes.
TEFAS_ASSET_NAMES_TR: dict[str, str] = {
    "hs": "Hisse Senedi",
    "yhs": "Yabancı Hisse Senedi",
    "dt": "Devlet İç Borçlanma Araçları",
    "kks": "Kira Sertifikası (Devlet)",
    "osks": "Kira Sertifikası (Özel Sektör)",
    "ost": "Özel Sektör Tahvili",
    "hb": "Hazine Bonosu",
    "fb": "Finansman Bonosu",
    "eut": "Eurobond (Dış Borçlanma)",
    "r": "Repo",
    "tr": "Ters Repo",
    "vm": "Vadeli Mevduat (TL)",
    "vmtl": "Vadeli Mevduat (TL)",
    "vmd": "Vadeli Mevduat (Döviz)",
    "vmau": "Vadeli Mevduat (Altın)",
    "kh": "Katılım Hesabı",
    "khtl": "Katılım Hesabı (TL)",
    "khd": "Katılım Hesabı (Döviz)",
    "khau": "Katılım Hesabı (Altın)",
    "km": "Kıymetli Madenler",
    "kmbyf": "Kıymetli Maden BYF",
    "kmkba": "Kıymetli Maden KBA",
    "kmkks": "Kıymetli Maden Kira Sertifikası",
    "kba": "Kamu Dış Borçlanma Araçları",
    "yba": "Yabancı Borçlanma Araçları",
    "ybkb": "Yabancı Kamu Borçlanma",
    "ybosb": "Yabancı Özel Sektör Borçlanma",
    "ybyf": "Yabancı BYF",
    "byf": "Borsa Yatırım Fonu",
    "gykb": "Girişim Yatırım Kuruluşu Payı",
    "gsykb": "GSY Kuruluşu Payı",
    "gyy": "Girişim Sermayesi Fonu",
    "gsyy": "GSY Yönetim Fonu",
    "gas": "Gayrimenkul Sertifikası",
    "vdm": "Varlığa Dayalı Menkul Kıymet",
    "db": "Döviz Ödemeli Tahvil",
    "dot": "Döviz Ödemeli Tahvil",
    "t": "Türev Araçlar",
    "vint": "VİOP Teminat (Net)",
    "tpp": "Takasbank Para Piyasası",
    "yyf": "Yatırım Fonu Katılma Payı",
    "kibd": "Kira Sertifikası / İç Borçlanma",
    "kksd": "Kira Sertifikası (Döviz)",
    "kkstl": "Kira Sertifikası (TL)",
    "kksyd": "Kira Sertifikası (Yabancı Döviz)",
    "bb": "Banka Bonosu",
    "oksyd": "Özel Kira Sertifikası (Döviz)",
    "osdb": "Özel Sektör Dış Borçlanma",
    "ymk": "Yabancı Menkul Kıymet",
    "fkb": "Fon Katılma Belgesi",
    "bpp": "Borsada Para Piyasası",
    "btaa": "Borçlanma Araçları (TL Altın)",
    "btas": "Borçlanma Araçları (Altın Sertifikası)",
    "d": "Diğer",
}


def tefas_asset_label(code: str) -> str:
    """Return proper Turkish label for a raw TEFAS allocation code."""
    key = (code or "").lower().strip()
    if not key:
        return "Diğer"
    return TEFAS_ASSET_NAMES_TR.get(key, key.upper())

# Ordered (key, label, color_hex) definitions used consistently by API & UI.
CATEGORY_DEFINITIONS: tuple[tuple[str, str, str], ...] = (
    ("yabanci_hisse", "Yabancı Hisse", "#3b82f6"),
    ("hisse", "Hisse", "#8b5cf6"),
    ("altin_gumus", "Altın ve Gümüş", "#eab308"),
    ("para_piyasasi", "Para Piyasası", "#10b981"),
    ("borclanma", "Borçlanma", "#ec4899"),
    ("katilim", "Katılım", "#f97316"),
    ("degisken", "Değişken", "#84cc16"),
    ("fon_sepeti", "Fon Sepeti", "#a855f7"),
    ("serbest", "Serbest", "#94a3b8"),
    ("gsyf", "Girişim Sermayesi", "#06b6d4"),
    ("gyf", "Gayrimenkul", "#14b8a6"),
    ("diger", "Diğer", "#64748b"),
)

CATEGORY_LABEL_MAP: dict[str, str] = {k: lbl for k, lbl, _c in CATEGORY_DEFINITIONS}

_TR_UPPER_MAP = str.maketrans("iıöüşçğ", "İIÖÜŞÇĞ")
_TR_FOLD_MAP = str.maketrans("İIÖÜŞÇĞiıöüşçğ", "IIOUSCGIIOUSCG")

_FOREIGN_KEYWORDS = (
    "YABANCI",
    "AMERIKA",
    "AVRUPA",
    "ASYA",
    "GLOBAL",
    "DUNYA",
    "NASDAQ",
    "S&P",
    "SP500",
    "RUSSELL",
    "DAX",
    "NIKKEI",
    "BLOKZINCIR",
    "METAVERSE",
    "TARIM",
    "ENERJI",
    "SAGLIK",
    "YARI ILETKEN",
    "CYBER",
    "SIBER",
    "ROBOTIK",
    "YAPAY ZEKA",
    "TEMIZ ENERJI",
    "ELEKTRIKLI ARAC",
)

_FOUNDER_PREFIX_RE = re.compile(
    r"^(.+?\b(?:"
    r"PORTF[OÖ]Y(?:\s+Y[OÖ]NET[Iİ]M[Iİ])?(?:\s+A\.?[SŞ]\.?)?"
    r"|PY[SŞ]"
    r"|(?:EMEKL[Iİ]L[Iİ]K\s+VE\s+HAYAT|HAYAT\s+VE\s+EMEKL[Iİ]L[Iİ]K|YA[SŞ]AM\s+VE\s+EMEKL[Iİ]L[Iİ]K|EMEKL[Iİ]L[Iİ]K)(?:\s+A\.?[SŞ]\.?)?"
    r"))\b",
    re.IGNORECASE,
)

# Turkish display-casing exceptions
_WORD_FIXUPS: dict[str, str] = {
    "A.S.": "A.Ş.",
    "A.Ş.": "A.Ş.",
    "PYS": "PYŞ",
    "PYŞ": "PYŞ",
    "TEB": "TEB",
    "QNB": "QNB",
    "HSBC": "HSBC",
    "ING": "ING",
    "BNP": "BNP",
    "HDI": "HDI",
    "BV": "BV",
    "AB": "AB",
    "IS": "İş",
    "İŞ": "İş",
    "VE": "ve",
}

_TRAILING_CORP_RE = re.compile(r"\s+(?:YÖNETİMİ|YONETIMI)?\s*(?:A\.?[SŞ]\.?)\s*$", re.IGNORECASE)


def upper_tr(text: str) -> str:
    """Uppercase respecting Turkish dotted/dotless I."""
    return text.translate(_TR_UPPER_MAP).upper()


def fold_tr(text: str) -> str:
    """ASCII-folded uppercase string for robust Turkish keyword matching."""
    return text.translate(_TR_FOLD_MAP).upper()


def _tr_title_word(word: str) -> str:
    if not word:
        return word
    up = upper_tr(word)
    if up in _WORD_FIXUPS:
        return _WORD_FIXUPS[up]
    if word.upper() in _WORD_FIXUPS:
        return _WORD_FIXUPS[word.upper()]
    # Preserve short acronyms (<=3 chars) that contain no lowercase in input
    if len(up) <= 3 and up not in {"AK", "İŞ", "IS", "OY", "AN"}:
        return up
    # Proper Turkish lowercase for tail
    low = (
        up.replace("İ", "i")
        .replace("I", "ı")
        .replace("Ö", "ö")
        .replace("Ü", "ü")
        .replace("Ş", "ş")
        .replace("Ç", "ç")
        .replace("Ğ", "ğ")
        .lower()
    )
    first = up[0]
    return first + low[1:]


def normalize_founder_name(raw: str | None) -> str | None:
    """Normalize founder / PYŞ name so catalog titles and KAP metadata unify cleanly."""
    if not raw or not str(raw).strip():
        return None
    s = re.sub(r"\s+", " ", str(raw).strip())
    # Strip "Yönetimi A.Ş." / "A.Ş." suffix on Portföy names so AK PORTFÖY == AK PORTFÖY YÖNETİMİ A.Ş.
    folded = fold_tr(s)
    if "PORTFOY" in folded:
        s = _TRAILING_CORP_RE.sub("", s).strip()
        s = re.sub(r"\s+Y[OÖ]NET[Iİ]M[Iİ]$", "", s, flags=re.IGNORECASE).strip()
        s = re.sub(r"\s+PYS$", " PYŞ", s, flags=re.IGNORECASE).strip()
    elif "EMEKLILIK" in folded or "HAYAT" in folded or "YASAM" in folded:
        s = re.sub(r"\s+A\.?[SŞ]\.?$", " A.Ş.", s, flags=re.IGNORECASE).strip()
    words = s.split(" ")
    return " ".join(_tr_title_word(w) for w in words if w)


def extract_founder(title: str, metadata_founder: str | None = None) -> str | None:
    """Extract normalized founder / PYŞ name from KAP metadata or fund title."""
    if metadata_founder and str(metadata_founder).strip():
        return normalize_founder_name(metadata_founder)
    clean_title = (title or "").strip()
    if not clean_title:
        return None
    m = _FOUNDER_PREFIX_RE.match(clean_title)
    if m:
        return normalize_founder_name(m.group(1))
    return None


def _alloc_sum(alloc_assets: dict[str, float] | None, keys: tuple[str, ...]) -> float:
    if not alloc_assets:
        return 0.0
    total = 0.0
    for k in keys:
        v = alloc_assets.get(k)
        if v is not None:
            try:
                total += float(v)
            except (TypeError, ValueError):
                continue
    return total


def derive_flags(
    title: str,
    fund_type: str,
    alloc_assets: dict[str, float] | None = None,
    *,
    is_equity_intensive_meta: bool | None = None,
) -> dict[str, bool]:
    """Derive independent boolean trait flags for filtering."""
    f = fold_tr(title or "")
    is_participation = "KATILIM" in f or "KIRA SERTIFIKASI" in f or "SUKUK" in f
    is_free = "SERBEST" in f
    is_index = "ENDEKS" in f or "BIST 30" in f or "BIST 100" in f or "BIST30" in f or "BIST100" in f
    foreign_alloc = _alloc_sum(alloc_assets, ("yhs", "ybyf", "ybkb", "ybosb", "yba", "ymk", "eut"))
    is_foreign = any(kw in f for kw in _FOREIGN_KEYWORDS) or foreign_alloc >= 40.0
    if is_equity_intensive_meta is not None:
        is_eq_int = bool(is_equity_intensive_meta)
    else:
        hs_alloc = _alloc_sum(alloc_assets, ("hs",))
        is_eq_int = ("HISSE SENEDI YOGUN" in f) or (
            fund_type.upper() == "YAT" and "HISSE SENEDI" in f and not is_foreign and not is_free and hs_alloc >= 75.0
        )
    return {
        "is_participation": is_participation,
        "is_free": is_free,
        "is_foreign": is_foreign,
        "is_index": is_index,
        "is_equity_intensive": is_eq_int,
    }


def classify_category(
    title: str,
    fund_type: str = "YAT",
    alloc_assets: dict[str, float] | None = None,
    metadata_category: str | None = None,
) -> tuple[str, str]:
    """Classify a fund deterministically into ``(category_key, category_label)``."""
    f = fold_tr(title or "")
    mc = fold_tr(metadata_category or "")
    combined = f"{f} {mc}"

    if "GIRISIM SERMAYESI" in combined or "GSYF" in combined:
        key = "gsyf"
    elif "GAYRIMENKUL" in combined or "GYF" in combined:
        key = "gyf"
    else:
        precious_alloc = _alloc_sum(alloc_assets, ("km", "kmbyf", "kmkba", "kmkks", "vmau", "khau"))
        foreign_eq_alloc = _alloc_sum(alloc_assets, ("yhs", "ybyf"))
        dom_eq_alloc = _alloc_sum(alloc_assets, ("hs",))

        if (
            re.search(r"\b(ALTIN|GUMUS|KIYMETLI MADEN)\b", f)
            or precious_alloc >= 50.0
        ):
            key = "altin_gumus"
        elif "PARA PIYASASI" in f:
            key = "para_piyasasi"
        elif "FON SEPETI" in f:
            key = "fon_sepeti"
        elif "SERBEST" in f:
            key = "serbest"
        elif ("YABANCI" in f and "HISSE" in f) or ("YABANCI TEKNOLOJI" in f) or (
            any(kw in f for kw in ("AMERIKA", "NASDAQ", "S&P", "SP500", "BLOKZINCIR", "METAVERSE"))
            and ("HISSE" in f or "TEKNOLOJI" in f or foreign_eq_alloc >= 35.0)
        ) or foreign_eq_alloc >= 50.0:
            key = "yabanci_hisse"
        elif "HISSE SENEDI" in f or "HSYF" in f or dom_eq_alloc >= 50.0:
            key = "hisse"
        elif "KATILIM" in f:
            key = "katilim"
        elif "BORCLANMA" in f or "EUROBOND" in f or "TAHVIL" in f or "KIRA SERTIFIKASI" in f:
            key = "borclanma"
        elif "DEGISKEN" in f or "DEGISKEN" in mc:
            key = "degisken"
        elif "KATILIM" in mc:
            key = "katilim"
        elif "PARA PIYASASI" in mc:
            key = "para_piyasasi"
        elif "BORCLANMA" in mc:
            key = "borclanma"
        elif "HISSE" in mc:
            key = "hisse"
        elif "FON SEPETI" in mc:
            key = "fon_sepeti"
        elif "SERBEST" in mc:
            key = "serbest"
        elif fund_type.upper() == "BYF" and dom_eq_alloc >= 40.0:
            key = "hisse"
        else:
            key = "diger"

    return key, CATEGORY_LABEL_MAP[key]


def spk_risk_from_volatility(vol_1y: float | None) -> int | None:
    """Estimate SPK SRRI risk value (1–7) from annualized 1Y volatility (%)."""
    if vol_1y is None:
        return None
    v = float(vol_1y)
    if v < 0.5:
        return 1
    if v < 2.0:
        return 2
    if v < 5.0:
        return 3
    if v < 10.0:
        return 4
    if v < 15.0:
        return 5
    if v < 25.0:
        return 6
    return 7


def estimate_stopaj_bucket(
    fund_type: str,
    is_equity_intensive: bool,
    category: str,
    is_free: bool,
) -> str:
    """Return estimated stopaj bucket for a purchase made today: ``'0'``, ``'17.5'``, or ``'bes'``."""
    ft = (fund_type or "YAT").upper()
    if ft == "EMK":
        return "bes"
    if is_equity_intensive and not (is_free and category == "serbest"):
        return "0"
    return "17.5"


def compute_fund_score_breakdown(
    ret_1y: float | None,
    vol_1y: float | None,
    max_dd_1y: float | None,
    cat_median_ret_1y: float | None,
) -> dict[str, Any] | None:
    """Compute transparent composite risk-adjusted score (1–99) with full explanation."""
    if ret_1y is None:
        return None
    r = float(ret_1y)
    med = float(cat_median_ret_1y) if cat_median_ret_1y is not None else r
    excess_pp = round(r - med, 2) if cat_median_ret_1y is not None else None
    # 1. Excess return vs category median (centered at 50, +-2pp -> +-1 pt, clamped 0..100)
    excess_score = max(0.0, min(100.0, 50.0 + (r - med) * 1.25))
    # 2. Risk-adjusted return ratio (ret / max(vol, 1.0)), scaled for TR inflation regime
    eff_vol = max(float(vol_1y), 1.0) if vol_1y is not None else 15.0
    rar = r / eff_vol
    rar_score = max(0.0, min(100.0, 50.0 + rar * 12.0))
    # 3. Drawdown resilience
    dd = float(max_dd_1y) if max_dd_1y is not None else -15.0
    dd_score = max(0.0, min(100.0, 100.0 + dd * 2.0))

    raw = 0.45 * excess_score + 0.35 * rar_score + 0.20 * dd_score
    score = max(1, min(99, int(round(raw))))

    strengths: list[str] = []
    weaknesses: list[str] = []
    if excess_pp is not None:
        if excess_pp >= 5.0:
            strengths.append(f"Kategori medyanının +{excess_pp:.1f} puan üzerinde 1Y getiri")
        elif excess_pp <= -5.0:
            weaknesses.append(f"Kategori medyanının {excess_pp:.1f} puan gerisinde 1Y getiri")
    if rar_score >= 70.0:
        strengths.append("Taşıdığı oynaklığa kıyasla yüksek getiri verimi")
    elif rar_score < 40.0:
        weaknesses.append("Volatiliteye kıyasla zayıf risk-ayarlı getiri")
    if dd_score >= 80.0:
        strengths.append("Düşük zirveden düşüş (yüksek dayanıklılık)")
    elif dd_score < 55.0:
        weaknesses.append("Son 1 yılda belirgin zirveden düşüş riski")

    return {
        "score": score,
        "excess_score": round(excess_score, 1),
        "excess_weight": 45,
        "rar_score": round(rar_score, 1),
        "rar_weight": 35,
        "dd_score": round(dd_score, 1),
        "dd_weight": 20,
        "cat_median_ret_1y": round(med, 2) if cat_median_ret_1y is not None else None,
        "excess_vs_cat_pp": excess_pp,
        "strengths": strengths,
        "weaknesses": weaknesses,
    }


def compute_fund_score(
    ret_1y: float | None,
    vol_1y: float | None,
    max_dd_1y: float | None,
    cat_median_ret_1y: float | None,
) -> int | None:
    """Compute a transparent composite risk-adjusted score (1–99)."""
    bd = compute_fund_score_breakdown(ret_1y, vol_1y, max_dd_1y, cat_median_ret_1y)
    return int(bd["score"]) if bd is not None else None


def macro_asset_bucket(asset_code: str) -> str:
    """Map TEFAS allocation asset code into a concise Turkish macro bucket."""
    c = (asset_code or "").lower().strip()
    if c in {"hs"}:
        return "Hisse (TR)"
    if c in {"yhs", "ybyf", "ymk"}:
        return "Yabancı Hisse"
    if c in {"km", "kmbyf", "kmkba", "kmkks", "vmau", "khau", "btaa", "btas"}:
        return "Altın & Maden"
    if c in {"r", "tr", "tpp", "bpp", "vm", "vmtl", "vmd", "kh", "khtl", "khd", "hb"}:
        return "Para Piyasası & Mevduat"
    if c in {"dt", "ost", "fb", "bb", "kks", "osks", "kksd", "kkstl", "kksyd", "oksyd", "eut", "kba", "yba", "ybkb", "ybosb", "osdb", "db", "dot", "kibd"}:
        return "Borçlanma & Sukuk"
    if c in {"byf", "fkb", "yyf", "gyy", "gsyy", "gykb", "gsykb"}:
        return "Fon & GSYF/GYF"
    return "Diğer"


def downsample_sparkline(values: list[float], max_points: int = 28) -> list[float]:
    """Downsample a price sequence evenly into at most *max_points* rounded floats."""
    n = len(values)
    if n == 0:
        return []
    if n <= max_points:
        return [round(float(v), 4) for v in values]
    step = (n - 1) / (max_points - 1)
    out: list[float] = []
    for i in range(max_points):
        idx = int(round(i * step))
        idx = min(max(idx, 0), n - 1)
        out.append(round(float(values[idx]), 4))
    return out

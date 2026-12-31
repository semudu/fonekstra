"""KAP duyuru metninden bölünme/birleştirme oranını kurallarla okur (LLM kullanılmaz).

SPK onaylı duyurular aynı kalıbı kullanır: "birim pay değerinin 10.000'e bölünmesi ...
toplam katılma payı sayısının 10.000 ile çarpılmak suretiyle artırılacak". Metin bildirim
gövdesinde, PDF'te veya taranmış sayfanın OCR çıktısında olabilir.
"""

from __future__ import annotations

import re

# Desenler Türkçe işaretsiz yazılır: bazı OCR motorları ş/ç/ğ'yi düşürebilir.
_FOLD = str.maketrans("çğıöşüâî", "cgiosuai")
_NUMBER = r"(\d{1,3}(?:\.\d{3})+|\d+)"
_SUFFIX = r"\s*(?:'\s*)?(?:y?[ea]\s+)?"
_DIVIDE = r"bol(?:un|me)"  # "bölüm" eşleşmesin

# (kalıp, fiyat katsayısı N ise True, 1/N ise False)
_CLAUSES: tuple[tuple[re.Pattern[str], bool], ...] = tuple(
    (re.compile(pattern), times)
    for pattern, times in (
        (rf"pay (?:deger|fiyat)\w*(?: \w+){{0,3}}? {_NUMBER}{_SUFFIX}{_DIVIDE}", False),
        (rf"pay (?:deger|fiyat)\w*(?: \w+){{0,3}}? {_NUMBER}\s*ile carp", True),
        (rf"pay(?:i|larin)? say\w*(?: \w+){{0,3}}? {_NUMBER}\s*ile carp", False),
        (rf"pay(?:i|larin)? say\w*(?: \w+){{0,3}}? {_NUMBER}{_SUFFIX}{_DIVIDE}", True),
    )
)


def _normalize(text: str) -> str:
    text = text.replace("İ", "i").replace("I", "ı").lower()
    text = re.sub(r"[’‘`´]", "'", text)
    return " ".join(text.translate(_FOLD).split())


def price_factors(text: str) -> set[float]:
    """Metinde geçen oranlara karşılık gelen fiyat katsayıları.

    Eski birim fiyat katsayıyla çarpılınca yeni pay birimine geçer (10.000'e bölünmede
    ``0.0001``). Taranmış metinde bir rakam yanlış okunabildiğinden tek değer seçilmez;
    çağıran, fiyat verisiyle uyuşanı alır.
    """
    norm = _normalize(text)
    found: set[float] = set()
    for pattern, times in _CLAUSES:
        for match in pattern.finditer(norm):
            ratio = float(match.group(1).replace(".", ""))
            if ratio > 1:
                found.add(ratio if times else 1.0 / ratio)
    return found

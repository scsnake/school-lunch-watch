"""Small pure helpers: UBN normalization, dates, text normalization."""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime

_FULLWIDTH = str.maketrans("０１２３４５６７８９－　", "0123456789- ")
FDA_ID_RE = re.compile(r"^[A-Z]-\d{9}-\d{5}-\d$")


def normalize_ubn(value) -> str | None:
    """Return an 8-digit UBN string, or None when the value cannot be one.

    Accepts ints, strings with spaces/full-width digits, and 7-digit values that
    lost a leading zero. Does not check the checksum (see `ubn_checksum_ok`).
    """
    if value is None:
        return None
    s = str(value).translate(_FULLWIDTH)
    s = re.sub(r"\D", "", s)
    if not s:
        return None
    if len(s) == 7:
        s = "0" + s
    if len(s) != 8 or s == "00000000":
        return None
    return s


def ubn_checksum_ok(ubn: str | None) -> bool:
    """Taiwan UBN checksum (rule valid since 2023: sum divisible by 5)."""
    if not ubn or not re.fullmatch(r"\d{8}", ubn):
        return False
    weights = (1, 2, 1, 2, 1, 2, 4, 1)

    def total(seventh_alt: bool) -> int:
        t = 0
        for i, (ch, w) in enumerate(zip(ubn, weights)):
            p = int(ch) * w
            if i == 6 and seventh_alt and ch == "7":
                p = 1  # 7*4=28 -> digit sum 10; alternative reading counts 1
            t += p // 10 + p % 10
        return t

    if total(False) % 5 == 0:
        return True
    return ubn[6] == "7" and total(True) % 5 == 0


def is_valid_fda_id(value) -> bool:
    return bool(value) and bool(FDA_ID_RE.match(str(value).strip()))


def truthy_text(value) -> bool:
    """True for a non-empty value that is not a placeholder like '-' or '無'."""
    if value is None:
        return False
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    s = str(value).strip()
    return s.lower() not in {"", "-", "--", "無", "无", "0", "null", "none", "n/a", "未提供"}


def norm_name(value) -> str:
    """Normalize a company name for exact-match joins."""
    if not value:
        return ""
    s = str(value).translate(_FULLWIDTH)
    s = s.replace("臺", "台").replace("\u00a0", "")
    s = re.sub(r"[\s()（）\[\]【】.,，。、·]", "", s)
    return s.lower()


def caterer_base_name(value) -> str:
    """Normalize a caterer name stripping school-site suffixes and 有限公司/股份有限公司."""
    if not value:
        return ""
    s = re.sub(r"[（(][^()（）]*[）)]\s*$", "", str(value).strip())
    n = norm_name(s)
    return re.sub(r"(?:股份有限公司|有限公司)$", "", n)


def norm_address(value) -> str:
    if not value:
        return ""
    s = str(value).translate(_FULLWIDTH).replace("臺", "台").replace("\u00a0", "")
    s = re.sub(r"\s", "", s)
    s = s.replace("之", "-")
    return s


def parse_date(value) -> date | None:
    """Parse ISO, 2026/10/12, ROC 113/05/02, 1130502, 20260908, or g0v dict."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, dict) and {"year", "month", "day"} <= value.keys():
        try:
            return date(int(value["year"]), int(value["month"]), int(value["day"]))
        except ValueError:
            return None
    s = str(value).strip().translate(_FULLWIDTH)
    m = re.match(r"^(\d{2,4})[-/.年](\d{1,2})[-/.月](\d{1,2})", s)
    if m:
        y, mo, d = (int(x) for x in m.groups())
    else:
        digits = re.sub(r"\D", "", s)
        if len(digits) == 8:
            y, mo, d = int(digits[:4]), int(digits[4:6]), int(digits[6:])
        elif len(digits) == 7:
            y, mo, d = int(digits[:3]), int(digits[3:5]), int(digits[5:])
        else:
            return None
    if y < 1911:  # ROC year
        y += 1911
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def months_between(earlier: date, later: date) -> float:
    return (later.year - earlier.year) * 12 + (later.month - earlier.month) + (later.day - earlier.day) / 31


def short_hash(text: str, n: int = 8) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:n]

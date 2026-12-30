"""The personal-data filter of the evidence lines (pure, no I/O).

A row whose text carries an e-mail, a phone number, an identity number, a birth date or a
profile link never reaches the bank. Amounts (``1.250.000 TL``), year ranges
(``2019-2023``), percentages and standards (``ISO 27001``) are not phone numbers.
"""

import re

from app.core.text import ascii_fold

# Without a top-level domain ("can@ornek") only when written tight: "Developer @ Acme" is a title.
_EMAIL = re.compile(
    r"[\w.+-]+\s*@\s*[\w-]+(?:\s*\.\s*[\w-]+)+|[\w.+-]*\w@[a-z][\w-]*", re.IGNORECASE
)
_EMAIL_SPELLED = re.compile(
    r"\w\s*[\[(]\s*at\s*[\])]\s*\w|\w\s+at\s+[\w-]+\s*(?:\bdot\b|[\[(]\s*dot\s*[\])])\s*\w",
    re.IGNORECASE,
)
# A whole day.month.year date (a birth date): free text of the bank never needs one.
_FULL_DATE = re.compile(
    r"(?<![\d.,/-])(?:0?[1-9]|[12]\d|3[01])[./-](?:0?[1-9]|1[0-2])[./-](?:19|20)\d{2}(?![\d.,/-]?\d)"
)
_NANP_PHONE = re.compile(r"(?<![\d.,])\(?\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4}(?!\d)")
_IDENTITY_NUMBER = re.compile(r"(?<!\d)\d{11}(?!\d)")
# Eleven digits in any grouping of spaces or dashes ("12345 678901"); dots are left to amounts.
_SPREAD_IDENTITY = re.compile(r"(?<![\d.,])\d(?:[\s\-]?\d){10}(?!\d|[.,]\d)")
# A labelled identity number in any grouping of dots, spaces and dashes ("TCKN: 123.456.78.901").
_LABELLED_IDENTITY = re.compile(
    r"\b(?:tckn|tc\s*kimlik\w*|t\.?c\.?\s*(?:kimlik\w*|no\b)|kimlik\s*(?:no|numara\w*))"
    r"\W{0,12}\d(?:[\s.\-–—‑]?\d){10}(?!\d)"
)
_SEP = r"[\s.\-–—‑/]"
# Optional +90 / 0090 / 0, area code 2xx-5xx (optionally in brackets), seven digits in any
# grouping. A match cannot start inside a longer number (so "1.250.000.000" is no phone).
_PHONE = re.compile(
    rf"(?<![\d.,])(?!(?:19|20)\d{{2}}(?:\s*[-–—]\s*|\s+)(?:19|20)\d{{2}}(?!\d))(?:(?:\+|00)?90{_SEP}*\(?0?|0)?\(?[2-58]\d{{2}}\)?{_SEP}*(?:\d{_SEP}?){{6}}\d"
    r"(?!\d|[.,]\d)"
)
_BIRTH_WORD = r"(?:dogum\s*(?:tarih|yil|yer)\w*|dogumlu|dogdu\w*|born|birth\w*|dob)"
_BIRTH = re.compile(
    r"(?<![\d.,/-])(?:19|20)?\d{2}\s*dogumlu\b|"
    r"(?:dogum|birth)\w*[^\n]{0,40}?\d{2,4}"
    r"|\d[\d./-]{4,}\d\W{0,3}(?:dogum|born|birth)"
    rf"|\b{_BIRTH_WORD}\b[^\n]{{0,40}}?\d{{2,4}}"
    rf"|\d{{4}}[^\n]{{0,40}}?\b{_BIRTH_WORD}\b"
    r"|(?<![\w.])d\.?\s?t\.?\s*[:\-]?\s*\d{2,4}"
    r"|(?<!\w)dog\.?\s*tar\w*\.?[^\n]{0,40}?\d{2,4}"
    r"|(?<![\w.])d\.\s?(?:19|20)\d{2}(?!\d)"
)
_CITIES = (
    "adana|adiyaman|afyonkarahisar|afyon|agri|aksaray|amasya|ankara|antalya|ardahan|artvin|aydin"
    "|balikesir|bartin|batman|bayburt|bilecik|bingol|bitlis|bolu|burdur|bursa|canakkale|cankiri"
    "|corum|denizli|diyarbakir|duzce|edirne|elazig|erzincan|erzurum|eskisehir|gaziantep|giresun"
    "|gumushane|hakkari|hatay|igdir|isparta|istanbul|izmir|kahramanmaras|karabuk|karaman|kars"
    "|kastamonu|kayseri|kilis|kirikkale|kirklareli|kirsehir|kocaeli|konya|kutahya|malatya|manisa"
    "|mardin|mersin|mugla|mus|nevsehir|nigde|ordu|osmaniye|rize|sakarya|samsun|siirt|sinop|sivas"
    "|sanliurfa|sirnak|tekirdag|tokat|trabzon|tunceli|usak|van|yalova|yozgat|zonguldak"
)
_POSTAL = r"(?<![\d.,])(?<!iso )(?<!iec )(?:0[1-9]|[1-7]\d|8[01])\d{3}(?!\d|[.,]\d)"
_ADDRESS_CODE = re.compile(
    rf"posta\s*kodu|\b(?:{_CITIES})\b[^\n\d]{{0,30}}{_POSTAL}|{_POSTAL}[^\n\d]{{0,12}}\b(?:{_CITIES})\b"
)
# Digits split in tiny groups ("5 3 2 1 2 3 4 5 6 7"): 10-12 digits in a run, some single.
_SPREAD_PHONE = re.compile(r"(?<![\d.,])\d+(?:[\s.\-–—()/]{1,2}\d+){2,}(?!\d)")
# Years ("2019-2023", "2021 2022") are no digits of a phone number.
_YEARS = re.compile(r"(?<!\d)(?:19|20)\d{2}(?:\s*[-–—]?\s*(?:19|20)\d{2})?(?!\d)")
MIN_PHONE_DIGITS = 10
MAX_PHONE_DIGITS = 12
MIN_SINGLE_GROUPS = 2
_STREET = re.compile(
    r"(?<!\w)(?:mah|mahallesi|sok|sokak|sk|cad|cadde|cd|bulvari|blv)\b\.?[^\n]{0,50}?\d"
)
_DOOR = re.compile(r"(?<!\w)no\s*[:.]\s*\d[^\n]{0,20}?(?<!\w)(?:d|daire|kat)\s*[:.]\s*\d")
# Any link with a scheme or "www." (personal sites and portfolios cannot be told from a
# company's: a line with a link is left out), and bare personal-profile hosts.
_URL = re.compile(
    r"https?://|(?<![\w@.])www\."
    r"|(?<![\w@.-])(?:kaggle\.com|medium\.com|dev\.to|substack\.com|huggingface\.co"
    r"|leetcode\.com|hackerrank\.com|stackoverflow\.com|codepen\.io|dribbble\.com"
    r"|about\.me|linktr\.ee|youtube\.com|t\.me)/"
    r"|\.(?:github|gitlab|netlify|vercel|wordpress|blogspot|wixsite|notion)\.(?:io|com|app|site)"
)
_GROUPED_IDENTITY = re.compile(r"(?<![\d.,])\d{3}[\s.\-]\d{3}[\s.\-]\d{3}[\s.\-]\d{2}(?!\d|[.,]\d)")
_INTERNATIONAL = re.compile(r"(?<![\w+])(?:\+|00)\d[\d\s.\-()]{7,18}\d")
MIN_INTERNATIONAL_DIGITS = 10
MAX_INTERNATIONAL_DIGITS = 15
_PROFILE_LINKS = re.compile(
    r"(?<!\w)(?:linkedin\.com/in|github\.com/|gitlab\.com/|bitbucket\.org/|behance\.net/"
    r"|twitter\.com/|x\.com/|instagram\.com/|facebook\.com/)"
)


# Bank account numbers: a TR IBAN in any spacing, any IBAN after the word.
_IBAN = re.compile(
    r"(?<![a-z0-9])tr[\s-]?\d{2}(?:[\s-]?\d){22}(?!\d)|\biban\b\W{0,3}[a-z]{2}\s?\d{2}(?:\s?[a-z0-9]){10,30}"
)
# Passport, staff-register, social-security and licence numbers written as a label.
_ID_LABEL = re.compile(
    r"\b(?:pasaport|passport|sicil|sgk|ehliyet|kimlik|ogrenci|student|calisan)\w*\s*(?:(?:no\b\.?|numara\w*|number|#)\s*[:#]?|:)\s*"
    r"[a-z]{0,2}[\s-]?\d{4,}"
)
# Month names, whole or shortened, as whole words ("5 aracı 2023" is no date).
_MONTHS = (
    r"(?:ocak|oca|subat|sub|mart|mar|nisan|nis|mayis|may|haziran|haz|temmuz|tem|agustos|agu"
    r"|eylul|eyl|ekim|eki|kasim|kas|aralik|ara|january|jan|february|feb|march|april|apr|june"
    r"|jun|july|jul|august|aug|september|sept|sep|october|oct|november|nov|december|dec)\b"
)
_DAY = r"(?:0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?"
# A day with a month name and a year ("1 Şubat 1998"): a whole date, like 01.02.1998.
_NAMED_DATE = re.compile(
    rf"(?<![\d.,]){_DAY}[\s\-./]+{_MONTHS}\.?[\s\-./,]+(?:19|20)\d{{2}}(?!\d)"
    rf"|\b{_MONTHS}\.?\s+{_DAY},?\s+(?:19|20)\d{{2}}(?!\d)"
)
# An age ("27 yaşında", "Yaş: 27", "27 years old").
_AGE = re.compile(
    r"(?<![\d.,])\d{1,2}\s*yas(?:inda\w*|li|imda)\b|\b(?:yas|yasi|age)\s*:\s*\d{1,2}\b"
    r"|(?<![\d.,])\d{1,2}[\s-]*(?:years?|yrs?)[\s-]*old\b"
)
# Special or identity attributes written as a label ("Kan grubu: A Rh+", "Cinsiyet: Erkek").
_ATTRIBUTE = re.compile(
    r"\bkan\s*grub\w*\s*(?::|(?:0|a|b|ab)\b)|\bblood\s*type\s*(?::|(?:o|a|b|ab)\b)"
    r"|\b(?:medeni\s*(?:hal|durum)\w*|cinsiyet\w*|uyru[kg]\w*|nationality|gender|marital\s*status"
    r"|din|religion|askerlik(?:\s*durumu)?|military\s*(?:status|service)|saglik(?:\s*durumu)?"
    r"|health(?:\s*status)?|dogum\s*yeri|place\s*of\s*birth|employee\s*id|personel\s*no)\s*:"
    r"|\bengelli(?:lik)?\s*(?:rapor|oran)\w*|\bdisability\s*(?:status\s*)?:"
    # Social handles written as a label ("Instagram: @can"); "Twitter @can" alone stays.
    r"|\b(?:instagram|telegram|twitter|tiktok|linkedin|skype|discord|whatsapp|facebook)\s*:\s*@?\w"
)
_PROFILE_SPACED = re.compile(r"\blinked\s*in\s*(?:\.\s*com\s*)?/\s*in\s*/")
_MAIL_HOSTS = re.compile(
    r"\w\s+AT\s+[\w-]+"
    r"|\w\s+at\s+(?:gmail|hotmail|outlook|icloud|yandex|proton\w*)\b"
    r"|\w\s+at\s+[\w-]+\s*\.\s*(?:com|net|org|edu|io|co|tr)\b"
)
# Digits joined by a spaced dash ("532 - 123 - 45 - 67") are read as one run for phones.
# Not before a year: "2023-06 - 2023-09" and "2019 - 2023" stay apart.
_SPACED_DASH = re.compile(r"(?<=\d)\s+[-–—]\s+(?=\d{1,3}(?!\d)|(?!19|20)\d{4}(?!\d))")


_SPOKEN_DIGITS = {
    "sifir": "0", "iki": "2", "uc": "3", "dort": "4", "bes": "5", "alti": "6",
    "yedi": "7", "sekiz": "8", "dokuz": "9",
}  # fmt: skip
_SPOKEN = re.compile(r"\b(?:" + "|".join(_SPOKEN_DIGITS) + r")\b")
MIN_SPOKEN_DIGITS = 2


def _spoken_digits(text: str) -> str | None:
    """``text`` with spoken digits ("beş üç iki") as figures, or None if it has too few."""
    folded = ascii_fold(text).lower()
    if len(_SPOKEN.findall(folded)) < MIN_SPOKEN_DIGITS:
        return None
    return _SPOKEN.sub(lambda match: _SPOKEN_DIGITS[match.group()], folded)


def is_personal(text: str) -> bool:
    """Whether ``text`` carries personal data the bank must not hold."""
    spoken = _spoken_digits(text)
    if spoken is not None and _is_personal(spoken):
        return True
    return _is_personal(text)


def _is_personal(text: str) -> bool:
    text = _SPACED_DASH.sub("-", text)
    if _MAIL_HOSTS.search(text):
        return True
    if _EMAIL.search(text) or _IDENTITY_NUMBER.search(text) or _PHONE.search(text):
        return True
    if _SPREAD_IDENTITY.search(text) or _URL.search(text.lower()):
        return True
    if _EMAIL_SPELLED.search(text) or _NANP_PHONE.search(text):
        return True
    if _GROUPED_IDENTITY.search(text):
        return True
    for match in _INTERNATIONAL.finditer(text):
        digits = sum(char.isdigit() for char in match.group())
        if MIN_INTERNATIONAL_DIGITS <= digits <= MAX_INTERNATIONAL_DIGITS:
            return True
    for run in _SPREAD_PHONE.finditer(_YEARS.sub(" ", text)):
        groups = re.findall(r"\d+", run.group())
        if (
            MIN_PHONE_DIGITS <= sum(map(len, groups)) <= MAX_PHONE_DIGITS
            and sum(len(group) == 1 for group in groups) >= MIN_SINGLE_GROUPS
        ):
            return True
    folded = ascii_fold(text)
    return (
        bool(_FULL_DATE.search(folded))
        or bool(_ADDRESS_CODE.search(folded))
        or bool(_BIRTH.search(folded))
        or bool(_LABELLED_IDENTITY.search(folded.lower()))
        or bool(_STREET.search(folded))
        or bool(_DOOR.search(folded))
        or _PROFILE_LINKS.search(folded) is not None
        or _personal_label(folded)
    )


def _personal_label(folded: str) -> bool:
    """IBANs, labelled identity numbers, named dates, ages and identity attributes."""
    lowered = folded.lower()
    return any(
        pattern.search(lowered) is not None
        for pattern in (_IBAN, _ID_LABEL, _NAMED_DATE, _AGE, _ATTRIBUTE, _PROFILE_SPACED)
    )

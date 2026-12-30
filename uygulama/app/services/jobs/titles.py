"""Job titles that are the same job in Turkish and English ("İş Analisti" = "Business Analyst").

A small table for the quick label (``precheck.py``): data in the code, no model, no network. Only a
**whole title** is mapped, never a loose word: "analisti" is not "analyst", so a business analyst
does not become a data analyst. The last word may carry a Turkish ending ("Analisti", "Analistleri",
"Müdürü") or an English plural. "Müdür Yardımcısı" and "Assistant Manager" are not the manager.

To add a job, add a line: every name of it, folded (``precheck.fold``), without the ending.
"""

import re
from collections.abc import Mapping

_TITLES: Mapping[str, tuple[str, ...]] = {
    # Analysts and data ("zek si" is "zekâsı" as the word pattern reads it)
    "business analyst": ("is analist", "business analyst"),
    "data analyst": ("veri analist", "data analyst"),
    "system analyst": ("sistem analist", "system analyst", "systems analyst"),
    "financial analyst": (
        "finansal analist",
        "finans analist",
        "mali analist",
        "financial analyst",
        "finance analyst",
    ),
    "bi analyst": (
        "is zekasi analist",
        "is zek si analist",
        "business intelligence analyst",
        "bi analyst",
    ),
    "bi specialist": (
        "is zekasi uzman",
        "is zek si uzman",
        "business intelligence specialist",
        "bi specialist",
    ),
    "bi developer": (
        "is zekasi gelistirici",
        "is zek si gelistirici",
        "business intelligence developer",
        "bi developer",
    ),
    "data scientist": ("veri bilimci", "veri bilim insan", "data scientist"),
    "data engineer": ("veri muhendis", "data engineer"),
    # Software and systems
    "software developer": (
        "yazilim gelistirici",
        "yazilim muhendis",
        "yazilim uzman",
        "software developer",
        "software engineer",
    ),
    "system administrator": (
        "sistem yonetici",
        "system administrator",
        "systems administrator",
    ),
    # Projects and products
    "project manager": ("proje yonetici", "proje mudur", "project manager"),
    "product manager": ("urun yonetici", "urun mudur", "product manager"),
    # People
    "hr specialist": (
        "ik uzman",
        "insan kaynaklari uzman",
        "hr specialist",
        "human resources specialist",
    ),
    "hr manager": (
        "ik mudur",
        "ik yonetici",
        "insan kaynaklari mudur",
        "insan kaynaklari yonetici",
        "hr manager",
        "human resources manager",
    ),
    "recruiter": (
        "ise alim uzman",
        "recruiter",
        "recruitment specialist",
        "talent acquisition specialist",
    ),
    # Accounting and finance
    "accountant": ("muhasebeci", "muhasebe uzman", "accountant", "accounting specialist"),
    "accounting manager": ("muhasebe mudur", "muhasebe yonetici", "accounting manager"),
    "finance specialist": ("finans uzman", "finance specialist"),
    "finance manager": ("finans mudur", "finans yonetici", "finance manager", "financial manager"),
    # Marketing and sales
    "marketing specialist": ("pazarlama uzman", "marketing specialist"),
    "marketing manager": ("pazarlama mudur", "pazarlama yonetici", "marketing manager"),
    "digital marketing specialist": ("dijital pazarlama uzman", "digital marketing specialist"),
    "digital marketing manager": (
        "dijital pazarlama mudur",
        "dijital pazarlama yonetici",
        "digital marketing manager",
    ),
    "sales representative": ("satis temsilci", "sales representative"),
    "sales specialist": ("satis uzman", "sales specialist"),
    "sales consultant": ("satis danisman", "sales consultant"),
    "sales manager": ("satis mudur", "satis yonetici", "sales manager"),
    # Supply chain
    "supply chain specialist": ("tedarik zinciri uzman", "supply chain specialist"),
    "supply chain manager": (
        "tedarik zinciri mudur",
        "tedarik zinciri yonetici",
        "supply chain manager",
    ),
    "supply chain analyst": ("tedarik zinciri analist", "supply chain analyst"),
    "purchasing specialist": (
        "satin alma uzman",
        "satinalma uzman",
        "purchasing specialist",
        "procurement specialist",
    ),
    "purchasing manager": (
        "satin alma mudur",
        "satinalma mudur",
        "purchasing manager",
        "procurement manager",
    ),
    "logistics specialist": ("lojistik uzman", "logistics specialist"),
}
# The same level in the two languages. It counts only beside a title that is the same.
_LEVELS = (
    frozenset({"senior", "kidemli", "sr"}),
    frozenset({"junior", "jr"}),
    frozenset({"intern", "stajyer", "stajyeri"}),
)
_ENDING = r"(?:s|(?:l[ea]r)?(?:[iu]|s[iu])?(?:n?[ea]|n?[iu]n|n[iu]|n?[dt][ea](?:n)?)?)"
_NOT_BEFORE = r"(?<!assistant )(?<!asst )(?<!deputy )(?<!vice )"
_NOT_AFTER = r"(?! (?:yardimci|asistan|assistant|aday))"
_PATTERNS = {
    job: re.compile(rf"\b{_NOT_BEFORE}(?:{'|'.join(names)}){_ENDING}\b{_NOT_AFTER}")
    for job, names in _TITLES.items()
}


def jobs_in(tokens: list[str]) -> dict[str, frozenset[str]]:
    """The known jobs a title names, each with the words of the title that name it.

    ``tokens`` are the words of the title in their order, folded, the short ones included.
    """
    text = " ".join(tokens)
    return {
        job: frozenset(found.group().split())
        for job, pattern in _PATTERNS.items()
        if (found := pattern.search(text))
    }


def same_words(
    role: Mapping[str, frozenset[str]], role_words: frozenset[str], posting: list[str]
) -> frozenset[str]:
    """The words of the CV's title that the posting's title says in the other language.

    Empty when no job is the same: a level alone ("Kıdemli" = "Senior") earns nothing.
    """
    shared = role.keys() & jobs_in(posting).keys()
    if not shared:
        return frozenset()
    said = frozenset(posting)
    levels = [level for level in _LEVELS if level & said]
    return role_words & frozenset().union(*(role[job] for job in shared), *levels)

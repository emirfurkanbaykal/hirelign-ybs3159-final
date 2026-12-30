"""The main (registrable) domain of a page: ``tr.linkedin.com`` is ``linkedin.com`` (E18).

Only this reaches the engine, never a URL. A small public-suffix rule, enough for the sites job
postings are read from: a name under a two-part suffix (``com.tr``, ``co.uk``) keeps three labels,
any other keeps two. ``web`` and ``unknown`` pass through.
"""

import ipaddress
from typing import Final

_SPECIAL: Final = frozenset({"web", "unknown"})
_TWO_PART_SUFFIXES: Final = frozenset(
    {f"{second}.tr" for second in (
        "com", "org", "net", "gov", "edu", "k12", "gen", "web", "biz", "info", "av", "dr",
        "bel", "pol", "tsk", "kep", "name", "tv", "bbs", "mil",
    )}
    | {f"{second}.uk" for second in ("co", "org", "ac", "gov", "ltd", "plc", "me")}
    | {f"{second}.au" for second in ("com", "net", "org", "edu", "gov")}
    | {f"{second}.br" for second in ("com", "net", "org", "gov")}
    | {f"{second}.jp" for second in ("co", "or", "ne", "ac", "go")}
    | {f"{second}.in" for second in ("co", "net", "org", "gov", "ac")}
    | {f"{second}.za" for second in ("co", "org", "net", "gov")}
    | {"com.cn", "com.mx", "com.ar", "com.sg", "com.hk", "co.nz", "co.kr", "com.ua", "com.pl"}
)


def registrable_domain(hostname: str) -> str:
    """The main domain of ``hostname`` (lower case, no trailing dot); ``web``/``unknown`` as is."""
    name = hostname.strip().lower().rstrip(".")
    if name in _SPECIAL:
        return name
    try:
        ipaddress.ip_address(name.strip("[]"))
    except ValueError:
        pass
    else:
        return "unknown"  # an address has no registrable domain
    labels = name.split(".")
    if len(labels) <= 2:
        return name
    keep = 3 if ".".join(labels[-2:]) in _TWO_PART_SUFFIXES else 2
    return ".".join(labels[-keep:])

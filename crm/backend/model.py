from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import Uuid, Float, text
import json, os, secrets, time, hashlib
from datetime import datetime, timezone, timedelta
from pathlib import Path
from sqlalchemy import (
    MetaData,
    Table,
    Column,
    String,
    Integer,
    BigInteger,
    Boolean,
    ForeignKey,
    create_engine,
    event,
    select,
    UniqueConstraint,
    insert,
)
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("CRM_DATA", str(ROOT / "local_data")))
DATA.mkdir(exist_ok=True, parents=True)
url = (
    os.getenv("CRM_DATABASE_URL")
    or "sqlite+aiosqlite:///" + (DATA / "crm-v6.db").as_posix()
)
if not url.startswith(("postgresql+asyncpg://", "sqlite+aiosqlite://")):
    raise RuntimeError(
        "CRM_DATABASE_URL: postgresql+asyncpg veya sqlite+aiosqlite gerekli"
    )
postgres = url.startswith("postgresql")
options = (
    {"connect_args": {"server_settings": {"search_path": "hirelign_crm"}}}
    if postgres
    else {}
)
engine = create_async_engine(url, **options)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine.sync_engine, "connect")
    def sqlite_setup(conn, rec):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=8000")


md = MetaData()


def col(k, typ=String, **opts):
    return Column(k, typ, **opts)


def tab(k, *cols):
    return Table("hl_" + k, md, col("id", primary_key=True), *cols)


def fk(k, table, nullable=False):
    return Column(
        k,
        String,
        ForeignKey(table + ".id", ondelete="CASCADE"),
        nullable=nullable,
        index=True,
    )


def ts():
    return col("t", BigInteger, nullable=False, index=True)


def user():
    return fk("u", "hl_candidates")


def flag():
    return col("is_synthetic", Boolean, nullable=False, default=False)


staff = tab("staff", col("email", unique=True), col("role"), col("digest"))
sessions = tab("sessions", fk("staff", "hl_staff"), ts())
people = tab(
    "candidates",
    ts(),
    col("name"),
    col("channel"),
    col("job"),
    col("src"),
    col("active", Boolean, default=True),
    col("archived", Boolean, default=False),
    col("external_id", Uuid, unique=True),
    flag(),
    col("privacy_at", BigInteger),
    col("v", Integer, default=1),
)
consent = tab("consents", user(), ts(), col("allow", Boolean), col("origin"))
career = tab("declarations", user(), ts(), col("state"))
campaign = tab(
    "campaigns",
    ts(),
    col("target"),
    col("title"),
    col("body"),
    col("state"),
    col("v", Integer, default=1),
    flag(),
)
events = tab(
    "recipients",
    user(),
    fk("c", "hl_campaigns"),
    ts(),
    col("click", BigInteger),
    UniqueConstraint("c", "u"),
)
logs = tab(
    "activities",
    user(),
    ts(),
    col("k"),
    col("score", Float),
    col("target_position", String(120)),
    col("source", String(60)),
    col("trigger", String(12)),
    col("ok", Boolean),
    col("ms", Integer),
    col("tokens", Integer),
    col("rating", Integer),
    col("err"),
    col("eligible", Boolean),
    fk("c", "hl_campaigns", True),
    flag(),
)
skills = tab("skills", col("label", unique=True))
terms = tab(
    "analysis_skills",
    fk("activity", "hl_activities"),
    fk("skill", "hl_skills"),
    col("missing", Boolean),
    UniqueConstraint("activity", "skill"),
)
notes = tab("notes", user(), ts(), col("body"))


def case(k):
    return tab(
        k,
        user(),
        ts(),
        col("title"),
        col("body"),
        col("state"),
        col("owner"),
        col("priority"),
        col("resolution"),
        col("first", BigInteger),
        col("resolved", BigInteger),
        col("v", Integer, default=1),
        flag(),
    )


tickets = case("tickets")
reviews = case("reviews")
messages = tab(
    "messages",
    fk("ticket", "hl_tickets"),
    ts(),
    col("email"),
    col("name"),
    col("mail_status"),
    col("privacy_at", BigInteger),
)
kinds = {
    "ticket": tickets,
    "review": reviews,
    "note": notes,
    "campaign": campaign,
    "career": career,
}
DAY = 86400000
TR = timezone(timedelta(hours=3))


def now():
    return time.time_ns() // 1000000


def uid():
    return secrets.token_hex(12)


def midnight(t):
    return ((t + 10800000) // DAY) * DAY - 10800000


def day(t):
    return datetime.fromtimestamp(t / 1000, TR).date().isoformat()


def digest(p, s):
    return hashlib.scrypt(p.encode(), salt=s.encode(), n=16384, r=8, p=1).hex()


def rows(c, t):
    return [dict(x) for x in c.execute(select(t)).mappings()]


def bulk(c, t, x):
    if x:
        c.execute(insert(t), x)


async def init():
    async with engine.begin() as conn:
        if postgres:
            if not await conn.scalar(
                text("SELECT to_regclass('hirelign_crm.hl_staff') IS NOT NULL")
            ):
                raise RuntimeError(
                    "PostgreSQL için önce motorun CRM Alembic geçişini uygulayın."
                )
        if not postgres:
            await conn.run_sync(md.create_all)
        await conn.run_sync(prepare)


def prepare(c):

    if not c.scalar(select(staff.c.id).limit(1)):
        creds = []
        for role, name in [
            ("admin", "yonetici"),
            ("marketing", "pazarlama"),
            ("support", "destek"),
        ]:
            i = uid()
            p = secrets.token_urlsafe(11)
            email = name + "@hirelign.test"
            c.execute(
                staff.insert().values(id=i, email=email, role=role, digest=digest(p, i))
            )
            creds.append(email + "   " + p)
        (DATA / "demo.txt").write_text("\n".join(creds), "utf8")
    if os.getenv("CRM_SEED", "0" if postgres else "1") == "1" and not c.scalar(
        select(people.c.id).where(people.c.is_synthetic).limit(1)
    ):
        seed(c)
        from .ornek import enrich

        enrich(c)


def seed(c):
    d = json.loads((ROOT / "database/seed.json").read_text("utf8"))
    # Keep relative intervals, finish on the day before the first run.
    delta = midnight(now()) - midnight(max(l["t"] for l in d["logs"])) - DAY

    def shift(v):
        return None if v is None else int(v) + delta

    bulk(
        c,
        people,
        [
            dict(
                id=x["id"],
                name=x["name"],
                job=x["job"],
                src=x["src"],
                t=shift(x["t"]),
                is_synthetic=True,
            )
            for x in d["users"]
        ],
    )
    bulk(
        c,
        consent,
        [
            dict(id=uid(), u=x["id"], t=shift(x["t"]), allow=x["allow"], origin="seed")
            for x in d["users"]
        ],
    )
    for k in ("career", "campaign", "ticket"):
        table = kinds[k]
        batch = []
        for e in d["entries"]:
            if e["type"] != k:
                continue
            y = {
                a: shift(b) if a in ("t", "first", "resolved") else b
                for a, b in e.items()
                if a in table.c
            }
            if k != "career":
                y["is_synthetic"] = True
            batch.append(y)
        bulk(c, table, batch)
    bulk(
        c,
        events,
        [
            dict(e, id=uid(), t=shift(e["t"]), click=shift(e["click"]))
            for e in d["events"]
        ],
    )
    batch = []
    for e in d["logs"]:
        y = {
            k: e.get(k)
            for k in (
                "id",
                "u",
                "k",
                "ok",
                "ms",
                "rating",
                "tokens",
                "eligible",
                "err",
                "c",
            )
        }
        batch.append(dict(y, t=shift(e["t"]), is_synthetic=True))
    bulk(c, logs, batch)
    labels = {x[1] for x in d["words"]}
    known = set(c.scalars(select(skills.c.id)))  # real analyses may have brought some already
    bulk(c, skills, [dict(id=k, label=k) for k in sorted(labels - known)])
    bulk(
        c,
        terms,
        [
            dict(id=uid(), activity=x[7], skill=x[1], missing=bool(x[3]))
            for x in d["words"]
        ],
    )
    bulk(
        c,
        reviews,
        [
            dict(
                id="R" + str(i),
                u=p["id"],
                t=shift(p["t"]) + 1000,
                title="CV inceleme · " + p["job"],
                body="İlan için CV düzenimi değerlendirebilir misiniz?",
                state="Bekliyor",
                priority="Normal",
                owner="",
                is_synthetic=True,
            )
            for i, p in enumerate(d["users"][:35])
        ],
    )

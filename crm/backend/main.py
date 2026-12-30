from .model import *
from fastapi import FastAPI, HTTPException, Request, Depends, Header, BackgroundTasks
from fastapi.responses import RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, ConfigDict
from contextlib import asynccontextmanager
from typing import Literal
from collections import defaultdict, deque
from email.message import EmailMessage
from sqlalchemy.exc import IntegrityError
import asyncio


@asynccontextmanager
async def lifespan(app):
    await init()
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="Hirelign CRM • Test bağlantısı", version="6.0", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    return JSONResponse(
        {"detail": "Zorunlu alanları, onayları ve değer biçimlerini kontrol edin."}, 422
    )


@app.exception_handler(IntegrityError)
async def conflict(req, exc):
    return JSONResponse({"detail": "Kayıt çakıştı. Kimlikleri kontrol edin."}, 409)


def check(ok, msg="Alanları kontrol edin.", status=422):
    if not ok:
        raise HTTPException(status, msg)


async def one(c, t, i):
    r = (await c.execute(select(t).where(t.c.id == i))).mappings().first()
    check(r, "Kayıt bulunamadı.", 404)
    return dict(r)


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Schema):
    email: str = Field(max_length=160)
    password: str = Field(max_length=100)


attempts = defaultdict(deque)


def limit(req):
    a = attempts[req.client.host, req.url.path]
    while a and a[0] < now() - 60000:
        a.popleft()
    check(len(a) < 15, "Çok fazla istek. Bir dakika bekleyin.", 429)
    a.append(now())


def key(token):
    return hashlib.sha256(token.encode()).hexdigest()


async def identity(authorization: str = Header("")):
    token = authorization.removeprefix("Bearer ")
    async with engine.connect() as c:
        role = await c.scalar(
            select(staff.c.role)
            .join(sessions)
            .where(sessions.c.id == key(token), sessions.c.t > now() - 8 * 3600000)
        )
    check(role, "Oturum açın.", 401)
    return role


@app.post("/api/v1/crm/auth/login")
async def login(data: Login, request: Request):
    limit(request)
    async with engine.begin() as c:
        person = (
            (await c.execute(select(staff).where(staff.c.email == data.email.lower())))
            .mappings()
            .first()
        )
        check(
            person
            and secrets.compare_digest(
                person["digest"],
                await asyncio.to_thread(digest, data.password, person["id"]),
            ),
            "Giriş bilgilerini kontrol edin.",
            401,
        )
        token = secrets.token_urlsafe(32)
        await c.execute(sessions.delete().where(sessions.c.t < now() - 8 * 3600000))
        await c.execute(
            sessions.insert().values(id=key(token), staff=person["id"], t=now())
        )
        return {"access_token": token}


@app.post("/api/v1/crm/auth/logout")
async def logout(authorization: str = Header("")):
    async with engine.begin() as c:
        await c.execute(
            sessions.delete().where(
                sessions.c.id == key(authorization.removeprefix("Bearer "))
            )
        )
    return {"ok": True}


async def fetchrows(c, table):
    return [dict(x) for x in (await c.execute(select(table))).mappings()]


async def writebulk(c, table, values):
    if values:
        await c.execute(table.insert(), values)


async def latest(c, table):
    return {x["u"]: x for x in sorted(await fetchrows(c, table), key=lambda x: x["t"])}


async def candidates(c):
    allow = await latest(c, consent)
    state = await latest(c, career)
    users = await fetchrows(c, people)
    for p in users:
        p["allow"] = allow.get(p["id"], {}).get("allow", False)
        p["hold"] = state.get(p["id"], {}).get("state") in ("İş buldum", "Ara verdim")
        p["linked"] = bool(p.pop("external_id", None))
    return users


@app.get("/api/v1/insights/snapshot")
async def snapshot(role=Depends(identity)):
    async with engine.begin() as c:
        if postgres:
            await c.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
        users = await candidates(c)
        by = {p["id"]: p for p in users}
        allowed = {
            "admin": list(kinds),
            "marketing": ["campaign"],
            "support": ["ticket", "review", "note"],
        }[role]
        entries = [
            dict(e, type=k) for k in allowed for e in await fetchrows(c, kinds[k])
        ]
        if role == "marketing":
            for p in users:
                p.update(name="Aday " + p["id"][:8], channel="")
        else:
            mail = {r["ticket"]: r for r in await fetchrows(c, messages)}
            for x in entries:
                if x["type"] == "career":
                    x["title"] = "Kariyer beyanı"
                if x["id"] in mail:
                    x["mail"] = mail[x["id"]]["mail_status"]
        data = await fetchrows(c, logs)
        scans = [x for x in data if x.get("trigger") == "automatic"]
        data = [x for x in data if x.get("trigger") != "automatic"]
        words = []
        if role != "support":
            acts = {x["id"]: x for x in data}
            for row in await fetchrows(c, terms):
                if row["activity"] not in acts:
                    continue
                x = acts[row["activity"]]
                p = by[x["u"]]
                words.append(
                    [
                        day(x["t"]),
                        row["skill"],
                        1,
                        int(row["missing"]),
                        p["src"],
                        x.get("target_position") or p["job"],
                        p["id"],
                    ]
                )
        obj = dict(
            scans=scans,
            role=role,
            users=users,
            logs=data,
            words=words,
            entries=entries,
            events=await fetchrows(c, events) if role != "support" else [],
            clock=now(),
        )
    return JSONResponse(obj, headers={"Cache-Control": "no-store"})


class Edit(Schema):
    type: Literal["contact", "profile", "note", "ticket", "campaign", "review"]
    id: str = ""
    u: str = ""
    v: int = 0
    title: str = Field("", max_length=120)
    name: str = Field("", max_length=80)
    channel: str = Field("", max_length=180)
    archived: bool = False
    allow: bool = False
    body: str = Field("", max_length=1500)
    owner: str = Field("", max_length=50)
    priority: Literal["Normal", "Acil", "Düşük"] = "Normal"
    state: str = ""
    resolution: str = Field("", max_length=600)
    target: str = ""
    scope: Literal["all", "seed", "test"] = "all"


async def recipients(c, target, t, scope):
    result = []
    history = defaultdict(list)
    for l in await fetchrows(c, logs):
        if (
            l.get("trigger") != "automatic"
            and l["k"] == "analysis"
            and l["t"] >= t - 90 * DAY
        ):
            history[l["u"]].append(l)
    for p in await candidates(c):
        if not p["allow"] or p["hold"] or p["archived"] or (not p["active"]):
            continue
        if scope != "all" and p["is_synthetic"] != (scope == "seed"):
            continue
        a = history[p["id"]]
        h = sorted([x["t"] for x in a if x["ok"]], reverse=True)
        if not h:
            s = (
                "Takılan"
                if a
                else "Geçmiş yetersiz"
                if t - p["t"] > 90 * DAY
                else "Yeni"
            )
        elif t - h[0] >= 30 * DAY:
            s = "Pasifleşen"
        elif len(h) > 1 and h[0] - h[1] >= 30 * DAY:
            s = "Geri dönen"
        elif len(h) > 1 and t - h[1] < 30 * DAY:
            s = "Aktif"
        else:
            s = "Keşfeden"
        if s == target:
            result.append(p["id"])
    return result


async def put(c, tab, i, v, fields):
    if not i:
        i = uid()
        await c.execute(tab.insert().values(id=i, t=now(), **fields))
    else:
        result = await c.execute(
            tab.update().where(tab.c.id == i, tab.c.v == v).values(**fields, v=v + 1)
        )
        check(result.rowcount == 1, "Kayıt değişti. Yenileyin.", 409)
    return i


async def permit(c, u, allow, origin):
    await c.execute(
        consent.insert().values(id=uid(), u=u, t=now(), allow=allow, origin=origin)
    )


@app.post("/api/v1/insights/entries")
async def save(x: Edit, role=Depends(identity)):
    k = x.type
    check(
        role == "admin"
        or (role == "marketing" and k == "campaign")
        or (role == "support" and k in ("ticket", "review", "note")),
        "Yetkiniz yok.",
        403,
    )
    async with engine.begin() as c:
        if k in ("profile", "contact"):
            check(x.name and (x.u if k == "profile" else not x.id))
            fields = dict(name=x.name, channel=x.channel, archived=x.archived)
            if k == "profile" and (await one(c, people, x.u))["external_id"]:
                check(
                    (await latest(c, consent)).get(x.u, {}).get("allow", False)
                    == x.allow,
                    "İzin motor tarafından yönetiliyor.",
                    409,
                )
            if k == "contact":
                fields.update(src="CRM", job="")
            i = await put(c, people, x.u if k == "profile" else "", x.v, fields)
            if not (await one(c, people, i))["external_id"]:
                await permit(c, i, x.allow, "CRM")
        elif k == "campaign":
            check(
                x.title
                and x.body
                and (
                    x.target
                    in (
                        "Yeni",
                        "Takılan",
                        "Keşfeden",
                        "Aktif",
                        "Pasifleşen",
                        "Geri dönen",
                    )
                )
            )
            if x.id:
                check((await one(c, campaign, x.id))["state"] == "Taslak")
            i = await put(
                c,
                campaign,
                x.id,
                x.v,
                dict(title=x.title, body=x.body, target=x.target, state="Taslak"),
            )
            await c.execute(events.delete().where(events.c.c == i))
            t = now()
            await writebulk(
                c,
                events,
                [
                    dict(id=uid(), u=u, c=i, t=t)
                    for u in await recipients(c, x.target, t, x.scope)
                ],
            )
        else:
            p = await one(c, people, x.u)
            if k == "note":
                check(x.body)
                i = await put(c, notes, "", 0, dict(u=x.u, body=x.body))
            else:
                tab = kinds[k]
                old = await one(c, tab, x.id) if x.id else {}
                states = (
                    ["Yeni", "İnceleniyor", "Çözüldü", "Kapandı"]
                    if k == "ticket"
                    else ["Bekliyor", "İnceleniyor", "Tamamlandı", "İptal"]
                )
                check(
                    x.title
                    and x.body
                    and (x.state in states)
                    and (old.get("u", x.u) == x.u)
                )
                prev = old.get("state", states[0])
                idx = states.index(x.state)
                check(
                    idx >= states.index(prev)
                    and (k != "review" or prev not in states[2:] or prev == x.state)
                )
                check((not idx or x.owner) and (idx < 2 or x.resolution))
                i = await put(
                    c,
                    tab,
                    x.id,
                    x.v,
                    dict(
                        u=x.u,
                        title=x.title,
                        body=x.body,
                        state=x.state,
                        priority=x.priority,
                        owner=x.owner,
                        resolution=x.resolution,
                        first=old.get("first") or (now() if idx else None),
                        resolved=old.get("resolved") or (now() if idx > 1 else None),
                        is_synthetic=p["is_synthetic"],
                    ),
                )
    return {"id": i}


from . import forms


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/crm/")


app.mount("/crm", StaticFiles(directory=ROOT / "crm", html=True))
app.mount("/test", StaticFiles(directory=ROOT / "website", html=True))

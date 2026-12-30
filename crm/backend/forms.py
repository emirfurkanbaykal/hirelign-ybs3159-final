import asyncio
from .main import (
    app,
    Schema,
    check,
    limit,
    one,
    permit,
    uid,
    now,
    engine,
    people,
    logs,
    skills,
    terms,
    messages,
    career,
    reviews,
    tickets,
    select,
)
from fastapi import Request, Header, Depends, BackgroundTasks
from pydantic import Field
from typing import Literal
from email.message import EmailMessage
import smtplib, ssl, re, os, secrets


class Form(Schema):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(
        min_length=5, max_length=150, pattern="^[^\\s@<>]+@[^\\s@<>]+\\.[^\\s@<>]+$"
    )
    title: str = Field(min_length=2, max_length=110)
    body: str = Field(min_length=5, max_length=1400)
    privacy: Literal[True]
    allow: bool = False
    website: str = ""


def deliver(i, subject, body, reply):
    host = os.getenv("SMTP_HOST")
    if not host:
        return
    try:
        mail = EmailMessage()
        mail["From"] = os.environ["SMTP_FROM"]
        mail["To"] = os.environ["SMTP_TO"]
        mail["Reply-To"] = reply
        mail["Subject"] = "Hirelign · " + subject
        mail.set_content(body + "\n\nKayıt " + i)
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if os.getenv("SMTP_USER"):
                smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            smtp.send_message(mail)
        state = "SMTP kabul etti"
    except Exception:
        state = "Gönderilemedi"
    return state


async def email_notice(i, subject, body, reply):
    state = await asyncio.to_thread(deliver, i, subject, body, reply)
    if not state:
        return
    async with engine.begin() as c:
        await c.execute(
            messages.update().where(messages.c.ticket == i).values(mail_status=state)
        )


async def create(x, req, table):
    limit(req)
    check(not x.website and (not any((ch in x.title + x.name for ch in "\r\n"))))
    t = now()
    u = uid()
    i = uid()
    review = table is reviews
    async with engine.begin() as c:
        await c.execute(
            people.insert().values(
                id=u,
                t=t,
                name=x.name,
                channel=x.email,
                src="Form",
                job=x.title if review else "",
                privacy_at=t,
            )
        )
        await permit(c, u, x.allow, "Form")
        await c.execute(
            table.insert().values(
                id=i,
                u=u,
                t=t,
                title=x.title,
                body=x.body,
                priority="Normal",
                state="Bekliyor" if review else "Yeni",
                owner="",
            )
        )
        if not review:
            await c.execute(
                messages.insert().values(
                    id=uid(),
                    ticket=i,
                    t=t,
                    email=x.email,
                    name=x.name,
                    privacy_at=t,
                    mail_status="Sırada" if os.getenv("SMTP_HOST") else "SMTP kapalı",
                )
            )
    return {"receipt": i, "candidate_id": u}


@app.post("/api/v1/reviews", status_code=201)
async def review(x: Form, request: Request):
    return await create(x, request, reviews)


@app.post("/api/v1/contact", status_code=201)
async def contact(x: Form, request: Request, background: BackgroundTasks):
    result = await create(x, request, tickets)
    text = f"Gönderen: {x.name} <{x.email}>\nKonu: {x.title}\n\n{x.body}"
    background.add_task(email_notice, result["receipt"], x.title, text, x.email)
    return result


def gateway(x_engine_key: str = Header("")):
    secret = os.getenv("ENGINE_KEY", "")
    check(
        len(secret) >= 24
        and secrets.compare_digest(x_engine_key.encode(), secret.encode()),
        "Motor bağlantısı yetkisiz.",
        403,
    )


from uuid import UUID
from .model import consent, DAY
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as lite_insert


class Candidate(Schema):
    external_id: UUID
    name: str = Field(min_length=1, max_length=80)
    job: str = Field("", max_length=90)
    allow: bool = False


@app.post("/api/v1/engine/candidate", dependencies=[Depends(gateway)])
async def candidate(x: Candidate):
    async with engine.begin() as c:
        u = await c.scalar(
            select(people.c.id).where(people.c.external_id == x.external_id)
        )
        if not u:
            u = uid()
            await c.execute(
                people.insert().values(
                    id=u,
                    t=now(),
                    src="Motor",
                    external_id=x.external_id,
                    name=x.name,
                    job=x.job,
                )
            )
            await permit(c, u, x.allow, "Motor")
        elif not x.name.startswith("Aday-"):
            # The CV was saved later: the code becomes the name. A name typed in the CRM stays.
            await c.execute(
                people.update()
                .where(people.c.id == u, people.c.name.startswith("Aday-"))
                .values(name=x.name, v=people.c.v + 1)
            )
        return {"candidate_id": u}


async def linked(c, u):
    row = (
        (
            await c.execute(
                select(people)
                .where(people.c.id == u, people.c.external_id.is_not(None))
                .with_for_update()
            )
        )
        .mappings()
        .first()
    )
    check(row, "Bağlı aday bulunamadı.", 404)
    return row


class Activity(Schema):
    event_id: str = Field(pattern="^[a-zA-Z0-9_-]{1,80}$")
    candidate_id: str
    kind: Literal["analysis", "cv", "opt", "interview", "feedback"]
    success: bool
    ms: int = Field(0, ge=0, le=3600000)
    tokens: int = Field(0, ge=0, le=10000000)
    score: float | None = Field(None, ge=0, le=100, allow_inf_nan=False, strict=True)
    target_position: str | None = Field(None, min_length=1, max_length=120)
    source: str | None = Field(None, min_length=1, max_length=60)
    trigger: Literal["manual", "automatic"] = "manual"
    required: list[str] = Field(default_factory=list, max_length=80)
    missing: list[str] = Field(default_factory=list, max_length=80)


@app.post("/api/v1/engine/activity", dependencies=[Depends(gateway)])
async def activity(x: Activity):
    check(set(x.missing) <= set(x.required))
    if not x.success or x.kind != "analysis":
        check(x.score is None and not x.required)
    if x.trigger == "automatic":
        check(x.kind == "analysis")
    check(all(re.fullmatch(r"[\w #+./&-]{1,60}", s) and s.strip() for s in x.required))
    i = "EV_" + x.event_id
    vals = dict(
        u=x.candidate_id,
        k=x.kind,
        ok=x.success,
        ms=x.ms,
        tokens=x.tokens,
        score=x.score,
        target_position=x.target_position,
        source=x.source,
        trigger=x.trigger,
    )
    mapping = {s: s in x.missing for s in x.required}
    async with engine.begin() as c:
        await linked(c, x.candidate_id)
        old = (await c.execute(select(logs).where(logs.c.id == i))).mappings().first()
        if old:
            prior = dict(
                (
                    await c.execute(
                        select(terms.c.skill, terms.c.missing).where(
                            terms.c.activity == i
                        )
                    )
                ).all()
            )
            check(
                all(old[k] == v for k, v in vals.items()) and prior == mapping,
                "Olay çakışması",
                409,
            )
            return {"id": i, "created": False}
        await c.execute(
            logs.insert().values(
                id=i, t=now(), err="" if x.success else "engine_error", **vals
            )
        )
        for label in sorted(mapping):
            add = pg_insert if engine.dialect.name == "postgresql" else lite_insert
            await c.execute(
                add(skills).values(id=label, label=label).on_conflict_do_nothing()
            )
            await c.execute(
                terms.insert().values(
                    id=uid(), activity=i, skill=label, missing=mapping[label]
                )
            )
    return {"id": i, "created": True}


class State(Schema):
    candidate_id: str
    state: Literal[
        "İş arıyorum", "Başvurdum", "Mülakattayım", "İş buldum", "Ara verdim"
    ]


@app.post("/api/v1/engine/career", dependencies=[Depends(gateway)])
async def declare(x: State):
    async with engine.begin() as c:
        await linked(c, x.candidate_id)
        await c.execute(
            career.insert().values(id=uid(), t=now(), u=x.candidate_id, state=x.state)
        )
    return {"ok": True}


class Permission(Schema):
    allow: bool = Field(strict=True)


@app.put(
    "/api/v1/engine/candidates/{external_id}/consent", dependencies=[Depends(gateway)]
)
async def change_consent(external_id: UUID, x: Permission):
    async with engine.begin() as c:
        u = await c.scalar(
            select(people.c.id)
            .where(people.c.external_id == external_id)
            .with_for_update()
        )
        check(u, "Bağlı aday bulunamadı.", 404)
        previous = (
            (
                await c.execute(
                    select(consent)
                    .where(consent.c.u == u)
                    .order_by(consent.c.t.desc())
                    .limit(1)
                )
            )
            .mappings()
            .first()
        )
        if previous is None or previous["allow"] != x.allow:
            await c.execute(
                consent.insert().values(
                    id=uid(),
                    u=u,
                    t=max(now(), previous["t"] + 1 if previous else 0),
                    allow=x.allow,
                    origin="Motor",
                )
            )
        if not x.allow:
            from .model import events, campaign

            await c.execute(
                events.delete().where(
                    events.c.u == u,
                    events.c.c.in_(
                        select(campaign.c.id).where(campaign.c.state == "Taslak")
                    ),
                )
            )
    return {"allow": x.allow}


@app.delete("/api/v1/engine/candidates/{external_id}", dependencies=[Depends(gateway)])
async def erase(external_id: UUID):
    async with engine.begin() as c:
        removed = await c.execute(
            people.delete().where(people.c.external_id == external_id)
        )
        return {"deleted": removed.rowcount == 1}

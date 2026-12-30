import os, tempfile, asyncio, sys, json, secrets
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx, subprocess


async def run():
    from backend.main import app, init, DATA

    await init()
    await init()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
    ) as c:

        async def req(path, data=None, auth=None, status=200):
            r = await c.request(
                "GET" if data is None else "POST", path, json=data, headers=auth or {}
            )
            assert r.status_code == status, (path, r.status_code, r.text[:150])
            return r.json()

        for name in ("/crm/", "/test/", "/crm/dashboard.js", "/crm/v5.css", "/docs"):
            assert (await c.get("http://test" + name)).status_code == 200
        print("PASS static pages")
        await req("insights/snapshot", status=401)
        roles = []
        for line in (DATA / "demo.txt").read_text().splitlines():
            email, password = line.split()
            token = (await req("crm/auth/login", dict(email=email, password=password)))[
                "access_token"
            ]
            roles.append({"Authorization": "Bearer " + token})
        a, m, s = roles

        async def snap(h=a):
            return await req("insights/snapshot", auth=h)

        d = await snap()
        assert len(d["users"]) == 800 and len(d["words"]) > 10000
        print("PASS seed", len(d["logs"]), len(d["words"]))
        f = dict(
            name="Test Aday",
            email="test@example.invalid",
            title="Satış",
            body="Deneme başvurusu",
            privacy=True,
            allow=True,
        )
        await req("contact", dict(f, privacy=False), status=422)
        await req("contact", dict(f, website="spam"), status=422)
        mail = await req("contact", f, status=201)
        r = await req("reviews", f, status=201)
        d = await snap()
        assert len(d["users"]) == 802
        assert (
            next(e for e in d["entries"] if e["id"] == mail["receipt"])["mail"]
            == "SMTP kapalı"
        )
        x = dict(
            type="review",
            id=r["receipt"],
            v=1,
            u=r["candidate_id"],
            title="Satış",
            body="İnceleme",
            owner="Ekip",
            state="İnceleniyor",
        )
        await req("insights/entries", x, m, 403)
        await req("insights/entries", x, s)
        await req("insights/entries", x, a, 409)
        await req(
            "insights/entries",
            dict(x, state="Tamamlandı", resolution="Kontrol edildi", v=2),
            a,
        )
        t = next(x for x in d["entries"] if x["id"] == mail["receipt"])
        await req(
            "insights/entries",
            dict(
                type="ticket",
                u=t["u"],
                id=t["id"],
                v=1,
                title=t["title"],
                body=t["body"],
                state="Çözüldü",
                owner="Ekip",
                resolution="Tamam",
            ),
            s,
        )
        print("PASS forms, RBAC, version")
        await req(
            "insights/entries",
            dict(
                type="profile",
                u=x["u"],
                id=x["u"],
                v=1,
                name="Test adayı",
                channel=f["email"],
                allow=True,
            ),
            a,
        )
        await req("insights/entries", dict(type="note", u=x["u"], body="Örnek not"), s)
        k = await req(
            "insights/entries",
            dict(
                type="campaign",
                title="Tanışma",
                body="Hoş geldiniz",
                target="Yeni",
                scope="test",
            ),
            m,
        )
        assert len([e for e in (await snap())["events"] if e["c"] == k["id"]]) == 2
        assert not any(e["type"] != "campaign" for e in (await snap(m))["entries"])
        g = {"X-Engine-Key": os.environ["ENGINE_KEY"]}
        b = dict(
            external_id="32f4ae56-b2af-41c3-a8a7-89f522a1d8ed",
            name="Gizem",
            job="Satış",
        )
        await req("engine/candidate", b, status=403)
        u = await req("engine/candidate", b, g)
        assert u == await req("engine/candidate", b, g)
        # The code gives way to the name once a CV is saved; a name never goes back to a code.
        c1 = dict(external_id="8d1f7a52-3c1e-4f0a-9d57-0b6f4f6f2c11", name="Aday-8d1f7a52")
        coded = await req("engine/candidate", c1, g)
        for name in ("Aday-8d1f7a52", "Selin Kaya", "Aday-8d1f7a52", "Başka Ad"):
            assert coded == await req("engine/candidate", dict(c1, name=name), g)
        shown = {p["id"]: p["name"] for p in (await snap())["users"]}
        assert shown[coded["candidate_id"]] == "Selin Kaya"
        gone = await c.delete("engine/candidates/" + c1["external_id"], headers=g)
        assert gone.json()["deleted"]
        l = dict(
            **u,
            event_id="X",
            kind="analysis",
            success=True,
            score=82.5,
            target_position="Satış",
            source="Test",
            required=["CRM", "Excel"],
            missing=["Excel"],
        )
        assert (await req("engine/activity", l, g))["created"]
        assert not (await req("engine/activity", l, g))["created"]
        await req("engine/activity", dict(l, score=101), g, 422)
        await req("engine/activity", dict(l, score=81), g, 409)
        await req("engine/activity", dict(l, trigger="automatic", event_id="Z"), g)
        await req("engine/candidate", dict(b, external_id="bad"), g, 422)
        route = "engine/candidates/" + b["external_id"]
        assert (
            await c.put(route + "/consent", json={"allow": True}, headers=a)
        ).status_code == 403
        assert (
            await c.put(route + "/consent", json={"allow": True}, headers=g)
        ).json()["allow"]
        draft = await req(
            "insights/entries",
            dict(
                type="campaign",
                title="Test",
                body="Test",
                target="Keşfeden",
                scope="test",
            ),
            m,
        )
        assert any(e["c"] == draft["id"] for e in (await snap())["events"])
        assert not (
            await c.put(route + "/consent", json={"allow": False}, headers=g)
        ).json()["allow"]
        assert not any(e["c"] == draft["id"] for e in (await snap())["events"])
        await req("engine/career", dict(**u, state="İş buldum"), g)
        assert next(
            p for p in (await snap(m))["users"] if p["id"] == u["candidate_id"]
        )["hold"]
        assert not any(e["type"] == "career" for e in (await snap(s))["entries"])
        print("PASS consent, campaign, redaction, engine")
        target = DATA / "test.json"
        target.write_text(json.dumps(await snap()), encoding="utf8")
        subprocess.run(["node", "tests/ui.cjs", str(target)], check=True)
        assert (await c.delete(route, headers=s)).status_code == 403
        assert (await c.delete(route, headers=g)).json()["deleted"]
        assert not (await c.delete(route, headers=g)).json()["deleted"]
        d = await snap()
        assert all(e["id"] != u["candidate_id"] for e in d["users"])
        for k in ["logs", "scans", "events", "entries"]:
            assert all(e.get("u") != u["candidate_id"] for e in d[k])
        assert not any(w[6] == u["candidate_id"] for w in d["words"])
        print("PASS score, trigger, consent withdrawal, delete cascade")
        await req("crm/auth/logout", {}, a)
        await req("insights/snapshot", auth=a, status=401)
        print("PASS logout")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=".", ignore_cleanup_errors=True) as tmp:
        os.environ.update(
            CRM_DATA=str(Path(tmp).resolve()),
            CRM_DATABASE_URL="",
            CRM_SEED="1",
            SMTP_HOST="",
            ENGINE_KEY=secrets.token_hex(32),
        )
        asyncio.run(run())

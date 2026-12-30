"""Örnek (is_synthetic) adayların kayıtlarını gerçek kullanıma benzetir.

Yalnız is_synthetic satırlara dokunur; motordan ve formlardan gelen kayıtlar değişmez.
Kişiler kurgudur, adresler example.com altındadır (kimseye ait olamaz).

    python -m backend.ornek      # örnek kayıtları bugüne göre baştan kurar

Komut, örnek kayıtlardan birine elle not, düzenleme ya da taslak alıcısı eklenmişse durur (--zorla ile geçilir).
"""

import random
from collections import defaultdict

from sqlalchemy import bindparam, delete, select, update

from .model import (
    DAY, campaign, career, consent, events, logs, messages, midnight, notes, now, people, reviews, rows, seed,
    terms, tickets,
)  # fmt: skip

HOUR = 3600000
SEEK, APPLIED, TALK, HIRED, PAUSED = (
    "İş arıyorum", "Başvurdum", "Mülakattayım", "İş buldum", "Ara verdim",
)  # fmt: skip
PATH = [SEEK, APPLIED, TALK, HIRED]
# Son durumun ağırlıkları (PATH + Ara verdim) ve son 60 günde yanıt vermeyenlerin payı.
MIX = {
    "aktif": ([36, 34, 22, 5, 3], 0.05),
    "tek": ([54, 26, 10, 5, 5], 0.10),
    "pasif": ([27, 20, 9, 29, 15], 0.20),
    "denemedi": ([70, 12, 4, 4, 10], 0.32),
}
SITES = ["kariyer.net", "linkedin.com", "indeed.com", "secretcv.com", "yenibiris.com", "eleman.net"]
TEAM = ["Bora Aksoy", "Lara Güneş", "Arda Yalçın"]
ISSUES = [
    ("CV dosyası okunamıyor", "PDF'i yüklüyorum ama 'dosya okunamadı' uyarısı çıkıyor. Canva'dan indirmiştim.", "Dosya görsel olarak kaydedilmişti. Metin içeren PDF ile yeniden yüklendi."),
    ("Analiz sonucu gelmiyor", "İlanı analiz ettim, birkaç dakikadır bekleme ekranında kaldı.", "Zaman aşımı görüldü, analiz yeniden çalıştırıldı ve sonuç geldi."),
    ("Ön yazı indirilemiyor", "İndir düğmesine basınca boş bir dosya açılıyor.", "Tarayıcı eklentisi indirmeyi engelliyormuş. Başka tarayıcıda indi."),
    ("Doğrulama bağlantısının süresi doldu", "E-postayı geç gördüm, bağlantı artık çalışmıyor.", "Yeni doğrulama bağlantısı gönderildi."),
    ("Mülakat soruları yüklenmiyor", "Yarın görüşmem var, soru listesi açılmıyor.", "Sayfa önbelleği temizlendi, sorular açıldı."),
    ("İlan metni kabul edilmiyor", "İlanı kopyalayıp yapıştırdım, 'metin çok kısa' diyor.", "Yalnız başlık kopyalanmış. İlanın tamamı yapıştırılınca çalıştı."),
    ("Skorum neden düştü?", "Aynı ilanda dün 71 görünüyordu, bugün 63 oldu. CV'mi değiştirmedim.", "İlan güncellenmiş ve yeni bir zorunlu beceri eklenmiş. Adaya açıklandı."),
    ("Şifremi yenileyemiyorum", "Şifre yenileme e-postası gelmedi, spam klasörüne de baktım.", "Adres kayıtta yanlış yazılmıştı, düzeltildi."),
    ("Eklenti ilanı görmüyor", "LinkedIn'de ilan açıkken eklenti 'ilan bulunamadı' yazıyor.", "Eklentinin eski sürümü kuruluydu, güncellenince düzeldi."),
    ("CV'mde yanlış tarih çıkıyor", "Staj bitiş tarihim üretilen CV'de bir yıl geri görünüyor.", "Kayıtlı CV'deki tarih düzeltildi, belge yeniden üretildi."),
    ("Hesap silme hakkında", "İleride hesabımı silersem kayıtlı CV'm ve ilanlarım da silinir mi?", "Hesap silme adımları ve silinen veriler anlatıldı."),
    ("İngilizce CV üretebilir miyim?", "Yurt dışındaki bir ilana başvuracağım, CV'm Türkçe.", "Belge dili seçeneği gösterildi."),
    ("Kaydettiğim ilan kaybolmuş", "Geçen hafta kaydettiğim ilanı listede bulamıyorum.", "İlan gizlenenler arasındaydı, geri alındı."),
    ("Türkçe karakterler bozuk", "PDF'te ş ve ğ harfleri kare olarak görünüyor.", "Belge yeni yazı tipiyle tekrar üretildi, sorun giderildi."),
]  # fmt: skip
ASKS = [
    "Bu pozisyona başvuracağım ama iş deneyimim az. Projelerimi öne almalı mıyım?",
    "CV'm iki sayfa, tek sayfaya indirmem gerekir mi? Neleri çıkarabilirim?",
    "Sektör değiştiriyorum. Önceki işimi bu ilana göre nasıl anlatmalıyım?",
    "Birkaç başvurudan yanıt alamadım. CV'de eksik görünen bir şey var mı?",
    "Özet bölümüm çok genel duruyor, daha net yazmak istiyorum.",
    "Bir yıllık ara vermiştim. Bunu CV'de belirtmeli miyim?",
    "Beceriler bölümünde sıralama önemli mi? İlandaki başlıklara göre mi dizmeliyim?",
    "Yeni mezunum, staj ve kulüp deneyimlerimi hangi sırayla yazmalıyım?",
]
REPLIES = [
    "Deneyim bölümü öne alındı, özet kısaltıldı. Adayla paylaşıldı.",
    "Ölçülebilir sonuçlar eklenmesi önerildi. Örnek cümleler iletildi.",
    "Tek sayfalık düzen önerildi, tekrar eden maddeler işaretlendi.",
    "Beceriler ilandaki sıraya göre düzenlendi, aday onayladı.",
]
ASCII = str.maketrans("çğıöşüâî", "cgiosuai")


# Günün saatlerine göre kullanım: gece çok az, öğleden sonra ve akşam yoğun.
CLOCK = [15, 7, 3, 1, 1, 2, 5, 12, 28, 50, 65, 70, 60, 62, 70, 70, 65, 55, 45, 50, 65, 70, 55, 32]
# İşlem başına ortanca süre (sn) ve token. analysis, cv, opt motorun gerçek kayıtlarına yakındır; diğerleri tahmin.
COST = {"cv": (13, 6400), "analysis": (8.5, 5600), "opt": (24, 14500), "interview": (9, 2600), "feedback": (6, 1700)}
CAMPAIGNS = {  # başlık, mesaj, hedefin payı, tıklama oranı, saat
    "K0": ("İlk ilanını incele", "CV'n hazır. Beğendiğin bir ilanı ekleyip uyum raporunu birkaç dakikada görebilirsin.", 0.90, 0.17, 10.5),
    "K1": ("SQL atölyesi", "İlanlarda en çok aranan becerilerden SQL için ücretsiz çevrimiçi atölyeye katıl.", 0.80, 0.11, 11),
    "K2": ("Güz dönemi staj hazırlığı", "Güz stajı ilanları açılıyor. CV'ni şimdiden bir ilanla karşılaştır.", 0.75, 0.10, 14),
    "K3": ("CV yenileme", "CV'ni son güncellediğinden beri yeni deneyimlerin oldu mu? Birkaç satırla tazeleyelim.", 0.88, 0.13, 10),
    "K4": ("Mülakat haftası", "Bu hafta mülakat sorularıyla prova yap, yanıtlarına geri bildirim al.", 0.85, 0.12, 12.5),
    "K5": ("Yeni mezun buluşması", "Yeni mezunlar için çevrimiçi buluşma: ilk iş başvurusunda sık yapılan hatalar.", 0.72, 0.09, 11.5),
}  # fmt: skip
URGENT = {"Doğrulama bağlantısının süresi doldu", "Mülakat soruları yüklenmiyor", "Şifremi yenileyemiyorum", "Analiz sonucu gelmiyor"}


def human(r, t, low, high):
    """t'ye yakın, insanların uyanık olduğu bir an. Hafta sonunun bir kısmı hafta içine kayar."""
    for _ in range(25):
        start = midnight(int(t))
        weekday = ((start + 3 * HOUR) // DAY + 3) % 7  # 0 pazartesi
        if weekday > 4 and r.random() < 0.35:
            start += r.choice([-2, 2]) * DAY
        moment = start + (r.choices(range(24), CLOCK)[0] + r.random()) * HOUR
        if low <= moment <= high:
            return int(moment)
    return int(r.uniform(low, high))


def desk(r, t):
    """Ekibin yanıt anı: 08.30–21.00 dışına düşerse sonraki açılışa kayar."""
    start = midnight(int(t))
    hour = (t - start) / HOUR
    if hour < 8.5:
        return int(start + (8.5 + r.random()) * HOUR)
    if hour > 21:
        return int(start + DAY + (8.5 + r.random()) * HOUR)
    return int(t)


def cost(r, kind, ok, err=""):
    seconds, tokens = COST[kind]
    if ok:
        return int(1000 * seconds * r.lognormvariate(0, 0.38)), int(tokens * r.lognormvariate(0, 0.22))
    if err == "timeout":
        return int(r.uniform(30000, 45000)), int(r.uniform(300, 1200))
    return int(r.uniform(400, 5000)), 0


def usage(c, r, t):
    """Kayıt ve kullanım zamanları, özellik kullanımı, süreler ve hatalar."""
    folk = sorted((p for p in rows(c, people) if p["is_synthetic"]), key=lambda p: p["id"])
    mine = defaultdict(list)
    for x in sorted((x for x in rows(c, logs) if x["is_synthetic"]), key=lambda x: int(x["id"][1:])):
        mine[x["u"]].append(x)
    changed, dropped, extra = [], [], []

    def write(x, moment, ok=None, err=None):
        ok = x["ok"] if ok is None else ok
        err = "" if ok else err or r.choices(
            ["timeout", "llm_unavailable", "invalid_input"], [55, 25, 20])[0]
        ms, tokens = cost(r, x["k"], ok, err)
        changed.append(dict(key=x["id"], at=int(moment), good=ok, code=err, took=ms, used=tokens, link=None))

    for p in folk:
        joined = human(r, p["t"], t - 400 * DAY, t - HOUR)
        c.execute(update(people).where(people.c.id == p["id"]).values(t=joined, job=title(p["job"])))
        c.execute(update(consent).where(consent.c.u == p["id"]).values(t=joined))
        items = mine[p["id"]]
        if not items:
            continue
        cv, groups = items[0], []
        for x in items[1:]:
            if x["k"] == "analysis":
                groups.append([x])
            else:
                groups[-1].append(x)
        ready = joined + r.uniform(2, 14) * 60000
        if r.random() < 0.12 and joined < t - 4 * DAY:
            ready = human(r, joined + r.uniform(1, 3) * DAY, joined + HOUR, t - HOUR)
        ready = int(min(ready, t - 40 * 60000))
        write(cv, ready)
        if r.random() < 0.08:  # ilk dosya okunamadı, ikincisi kabul edildi
            err = r.choices(["file_unreadable", "invalid_input"], [75, 25])[0]
            ms, _ = cost(r, "cv", False, err)
            extra.append(dict(
                id="X" + p["id"], u=p["id"], t=int(max(joined + 1000, ready - r.uniform(60, 100) * 1000)), k="cv",
                ok=False, ms=ms, tokens=0, err=err, is_synthetic=True,
            ))  # fmt: skip

        # Aralıklar kayıt tarihinden bağımsızdır; bugünden sonraya düşenler henüz yaşanmamıştır.
        optimizes, rehearses, answers = r.random() < 0.74, r.random() < 0.40, r.random() < 0.55
        moments, at = [], ready
        for i in range(len(groups)):
            if i == 0:
                gap = r.uniform(3, 25) / 1440 if r.random() < 0.88 else r.uniform(1, 11)
            elif i == 1:
                gap = r.uniform(0.02, 6) if r.random() < 0.36 else r.uniform(7, 40)
            else:
                gap = r.expovariate(1 / 15) + 0.05
            aim = at + gap * DAY
            if aim > t - HOUR:
                break
            at = int(aim) if gap < 0.2 else human(r, aim, at + HOUR, t - HOUR)
            moments.append(at)
        age = (t - joined) / DAY
        if len(moments) > 1 and age > 100 and moments[-1] < t - 60 * DAY and r.random() < 0.34:
            moments[-1] = human(r, t - r.uniform(1, 85) * DAY, moments[-2] + HOUR, t - HOUR)  # geri dönenler
        for i, group in enumerate(groups):
            if i >= len(moments):
                dropped += [x["id"] for x in group]
                continue
            asked = False
            for x in group:
                if x["k"] == "analysis":
                    write(x, moments[i])
                elif x["k"] == "opt" and optimizes:
                    write(x, moments[i] + r.uniform(1, 9) * 60000)
                elif x["k"] == "interview" and rehearses and r.random() < 0.7:
                    asked = r.random() > 0.025
                    write(x, moments[i] + r.uniform(10, 18) * 60000, asked)
                elif x["k"] == "feedback" and asked and answers:
                    write(x, moments[i] + r.uniform(21, 38) * 60000)
                else:
                    dropped.append(x["id"])
    c.execute(
        update(logs).where(logs.c.id == bindparam("key")).values(
            t=bindparam("at"), ok=bindparam("good"), err=bindparam("code"), ms=bindparam("took"),
            tokens=bindparam("used"), c=bindparam("link"),
        ),
        changed,
    )  # fmt: skip
    for i in range(0, len(dropped), 500):
        c.execute(delete(logs).where(logs.c.id.in_(dropped[i : i + 500])))
    if extra:
        c.execute(logs.insert(), extra)

    # Neredeyse hiç eksik çıkmayan beceriler: kişilerin bir kısmının CV'sinde gerçekten yoktur
    owner = {x["id"]: x["u"] for x in rows(c, logs)}
    synthetic = {p["id"] for p in folk}
    words = sorted((w for w in rows(c, terms) if owner[w["activity"]] in synthetic), key=lambda w: w["id"])
    count = defaultdict(lambda: [0, 0])
    for w in words:
        count[w["skill"]][0] += 1
        count[w["skill"]][1] += w["missing"]
    rare = {k: r.uniform(0.10, 0.24) for k, (n, miss) in sorted(count.items()) if miss / n < 0.10}
    lacks, flips = {}, []
    for w in sorted(words, key=lambda w: (w["skill"], owner[w["activity"]], w["activity"])):
        if w["skill"] in rare:
            who = (w["skill"], owner[w["activity"]])
            if who not in lacks:
                lacks[who] = r.random() < rare[w["skill"]]
            if lacks[who] and not w["missing"]:
                flips.append(w["id"])
    for i in range(0, len(flips), 500):
        c.execute(update(terms).where(terms.c.id.in_(flips[i : i + 500])).values(missing=True))


def title(job):
    return " ".join(w[:1].upper() + w[1:] for w in job.split())


def daytime(r, t, low, high):
    """Aynı gün, 08.00–23.00 arası bir an (Türkiye saati); [low, high] dışına çıkmaz."""
    return int(min(max(midnight(int(t)) + r.uniform(8, 23) * HOUR, low), high))


def statements(r, start, hits, tries, t):
    """Bir adayın beyan geçmişi: [(an, durum)], eskiden yeniye."""
    recent = [h for h in hits if h > t - 30 * DAY]
    kind = "aktif" if len(recent) > 1 else "tek" if recent else "pasif" if hits else "denemedi"
    weights, silent = MIX[kind]
    age = (t - start) / DAY
    if age < 2:
        silent = 0.45  # yeni kaydolanların bir kısmı soruyu henüz görmedi
    final = r.choices([*PATH, PAUSED], weights)[0]
    if age < 10 and final in (TALK, HIRED, PAUSED):
        final = SEEK if age < 4 else APPLIED
    quiet = r.random() < silent
    if quiet and (age < 75 or r.random() < 0.4):
        return []
    last = max([start, *hits, *tries])
    # Son yanıt: sessizlerde 60 günden eski, diğerlerinde çoğu son üç haftada.
    if quiet:
        end = t - r.uniform(62, min(age, 150)) * DAY
        final = r.choices([SEEK, APPLIED, HIRED], [60, 30, 10 if last < end else 0])[0]
    else:
        end = t - min(r.triangular(0, 55, 6), age * 0.8) * DAY
        if final in (HIRED, PAUSED):  # sonuç, son kullanımdan sonra gelir
            end = max(end, min(last + r.uniform(0.2, 1) * (t - last), t))
    made = [(end, final)]
    stage = PATH.index(final) if final in PATH else r.choice([0, 0, 1, 1, 2])
    if final in (HIRED, PAUSED):
        # Kullanımı aylar önce bitenler sonucu o zaman bildirdi, sonra bir kez doğruladı.
        first = last + r.uniform(4, 35) * DAY
        if first < end - 25 * DAY:
            made.append((first, final))
    moment = made[-1][0]
    while True:
        moment -= r.uniform(12, 38) * DAY
        if moment <= start:
            break
        # İş bulan biri önceki yanıtında en az başvurmuştur.
        stage = max(0, stage - (r.choice([1, 1, 2]) if stage == 3 else r.choice([0, 1, 1])))
        made.append((moment, PATH[stage]))
    if final == HIRED and len({s for _, s in made}) == 1:
        first = min(m for m, _ in made)
        if first - start > DAY:
            made.append((start + r.uniform(0.35, 0.9) * (first - start), r.choice([APPLIED, TALK])))
            made.sort(reverse=True)
    return [(daytime(r, m, start + 60000, t - 60000), s) for m, s in reversed(made)]


def enrich(c, t=None):
    r = random.Random(2212)
    t = t or now()
    usage(c, r, t)
    folk = sorted((p for p in rows(c, people) if p["is_synthetic"]), key=lambda p: p["id"])
    ids = {p["id"] for p in folk}
    acts = sorted((x for x in rows(c, logs) if x["is_synthetic"] and x["u"] in ids), key=lambda x: x["id"])
    hits, tries = defaultdict(list), defaultdict(list)
    for x in acts:
        if x["k"] == "analysis":
            tries[x["u"]].append(x["t"])
            if x["ok"]:
                hits[x["u"]].append(x["t"])

    # İletişim bilgisi
    seen, mails = set(), {}
    for p in folk:
        base = p["name"].replace("I", "ı").replace("İ", "i").lower().translate(ASCII).replace(" ", ".")
        mail, n = base, 1
        while mail in seen:
            n += 1
            mail = base + str(n)
        seen.add(mail)
        mails[p["id"]] = mail + "@example.com"
    c.execute(
        update(people).where(people.c.id == bindparam("key")).values(channel=bindparam("mail")),
        [dict(key=k, mail=v) for k, v in mails.items()],
    )

    # Kariyer beyanları
    mine = select(people.c.id).where(people.c.is_synthetic)
    c.execute(delete(career).where(career.c.u.in_(mine)))
    history = {p["id"]: statements(r, p["t"], hits[p["id"]], tries[p["id"]], t) for p in folk}
    fresh = [(u, m, s) for u, made in history.items() for m, s in made]
    c.execute(
        career.insert(), [dict(id=f"B{i:05d}", u=u, t=m, state=s) for i, (u, m, s) in enumerate(fresh)]
    )

    # İletişim izni isteğe bağlı ve boş başlar: kişilerin yarısından azı verir
    allowed = set()
    for x in sorted(rows(c, consent), key=lambda x: x["u"]):
        if x["u"] in ids:
            allow = r.random() < 0.46
            if allow:
                allowed.add(x["u"])
            c.execute(update(consent).where(consent.c.id == x["id"]).values(allow=allow))

    # Kampanyalar: izinli, kayıtlı ve o sırada iş arayan kişilere; tıklayanların çoğu zaten etkin olanlar
    clicks, sent = defaultdict(list), []
    c.execute(delete(events).where(events.c.c.in_(list(CAMPAIGNS))))
    for k in sorted((k for k in rows(c, campaign) if k["id"] in CAMPAIGNS), key=lambda k: k["t"]):
        name, body, share, rate, hour = CAMPAIGNS[k["id"]]
        at = int(midnight(k["t"]) + hour * HOUR)
        c.execute(update(campaign).where(campaign.c.id == k["id"]).values(title=name, body=body, t=at))
        for p in folk:
            before = [s for m, s in history[p["id"]] if m <= at]
            if p["id"] not in allowed or p["t"] > at - DAY or (before and before[-1] in (HIRED, PAUSED)):
                continue
            if r.random() > share:
                continue
            soon = any(at < h < at + 25 * DAY for h in hits[p["id"]])
            click = None
            if r.random() < rate * (2.2 if soon else 0.65):
                click = int(at + min(r.expovariate(1 / 7), 60) * HOUR)
                if click > t:
                    click = None
            if click:
                clicks[p["id"]].append((click, k["id"]))
            sent.append(dict(id=k["id"] + p["id"], u=p["id"], c=k["id"], t=at, click=click))
    if sent:
        c.execute(events.insert(), sent)
    for x in acts:
        if x["k"] == "analysis" and x["ok"]:
            near = [(m, k) for m, k in clicks[x["u"]] if m <= x["t"] < m + 30 * DAY]
            if near:
                c.execute(update(logs).where(logs.c.id == x["id"]).values(c=max(near)[1]))

    # Uyum skoru, hedef ve ilan kaynağı
    asked = defaultdict(lambda: [0, 0])
    for w in rows(c, terms):
        asked[w["activity"]][0] += 1
        asked[w["activity"]][1] += bool(w["missing"])
    job = {p["id"]: p["job"] for p in folk}
    found = []
    for x in acts:
        if x["k"] != "analysis":
            continue
        total, missing = asked[x["id"]]
        score = None
        if x["ok"] and total:
            score = float(round(min(97, max(12, 96 - 88 * missing / total + r.gauss(0, 5)))))
        site = r.choices(SITES, [38, 33, 11, 8, 6, 4])[0]
        stars = None
        if x["ok"] and r.random() < 0.23:  # görüş bildirenlerin puanı sonuçla az da olsa ilişkili
            low = (score or 60) < 45
            stars = r.choices([1, 2, 3, 4, 5], [9, 13, 23, 31, 24] if low else [3, 6, 13, 33, 45])[0]
        found.append(dict(key=x["id"], score=score, target=job[x["u"]], site=site, stars=stars))
    if found:
        c.execute(
            update(logs)
            .where(logs.c.id == bindparam("key"))
            .values(score=bindparam("score"), target_position=bindparam("target"), source=bindparam("site"),
                    rating=bindparam("stars")),
            found,
        )

    # Destek talepleri; yaklaşık dörtte biri sitedeki iletişim formundan
    asks = sorted((x for x in rows(c, tickets) if x["is_synthetic"]), key=lambda x: x["id"])
    c.execute(delete(messages).where(messages.c.ticket.in_([x["id"] for x in asks])))
    names = {p["id"]: p["name"] for p in folk}
    # Sorun kullanım sırasında çıkar: talep, kişinin bir işleminden az sonra açılır.
    spots = [x for x in acts if x["t"] < t - 30 * HOUR]
    limits = {"Acil": (2, 8), "Normal": (8, 24), "Düşük": (24, 72)}
    waiting = [0.6, 1.7, 3.1, 5.2]  # saat önce açılmış, henüz bakılmamış
    working = [4, 7, 12, 19, 27, 50]  # incelemede
    for i, x in enumerate(asks):
        title_, body, fixed = r.choice(ISSUES)
        priority = "Acil" if title_ in URGENT and r.random() < 0.38 else r.choices(["Normal", "Düşük"], [78, 22])[0]
        first = done = None
        if i < len(waiting) + len(working):
            fresh_ = i < len(waiting)
            hours = waiting[i] if fresh_ else working[i - len(waiting)]
            made = int(t - hours * HOUR)
            who = r.choice([p for p in folk if p["t"] < made - HOUR])["id"]
            if fresh_ or hours < 20:
                priority = "Normal" if priority == "Acil" else priority
            if not fresh_:
                first = int(min(made + r.uniform(0.3, 2.5) * HOUR, t - 60000))
            state = "Yeni" if fresh_ else "İnceleniyor"
        else:
            spot = r.choice(spots)
            who, made = spot["u"], int(spot["t"] + r.uniform(2, 45) * 60000)
            reply, solve = limits[priority]
            first = desk(r, made + min(r.lognormvariate(-1.25, 0.75), 3) * reply * HOUR)
            done = desk(r, first + min(r.lognormvariate(-1.35, 0.8), 3) * solve * HOUR)
            done = min(done, t - 60000)
            first = min(first, done - 60000)
            state = "Kapandı" if done < t - 7 * DAY or r.random() < 0.3 else "Çözüldü"
        c.execute(
            update(tickets).where(tickets.c.id == x["id"]).values(
                u=who, t=made, title=title_, body=body, resolution=fixed if done else "", state=state,
                priority=priority, owner=r.choice(TEAM) if first else "", first=first, resolved=done,
            )
        )  # fmt: skip
        if r.random() < 0.25:
            c.execute(messages.insert().values(
                id="M" + x["id"], ticket=x["id"], t=made, email=mails[who], name=names[who],
                mail_status="SMTP kapalı", privacy_at=made,
            ))  # fmt: skip

    # CV inceleme talepleri: son 75 güne yayılır, eskiler sonuçlanmıştır
    wanted = sorted((x for x in rows(c, reviews) if x["is_synthetic"]), key=lambda x: x["id"])
    pool = [p for p in folk if hits[p["id"]]]
    for x, p in zip(wanted, r.sample(pool, min(len(pool), len(wanted)))):
        low = max(p["t"] + HOUR, t - 75 * DAY)
        made = human(r, r.uniform(low, t), low, t - 60000)
        old = (t - made) / DAY
        state = (
            r.choices(["Tamamlandı", "İptal"], [91, 9])[0] if old > 6
            else r.choices(["Bekliyor", "İnceleniyor", "Tamamlandı"], [50, 35, 15])[0]
        )  # fmt: skip
        begun = None if state == "Bekliyor" else min(desk(r, made + r.uniform(1, 30) * HOUR), int(t - 30000))
        ended = min(desk(r, begun + r.uniform(3, 60) * HOUR), int(t)) if state in ("Tamamlandı", "İptal") else None
        c.execute(
            update(reviews).where(reviews.c.id == x["id"]).values(
                u=p["id"], t=made, title="CV inceleme · " + p["job"], body=r.choice(ASKS), state=state,
                owner=r.choice(TEAM) if begun else "", first=begun, resolved=ended,
                resolution={"Tamamlandı": r.choice(REPLIES), "İptal": "Aday talebini geri çekti."}.get(state, ""),
            )
        )  # fmt: skip


def rebuild(c, force=False):
    """Örnek kayıtları silip seed.json'dan bugüne göre yeniden kurar. Gerçek kayıtlara dokunmaz."""
    mine = select(people.c.id).where(people.c.is_synthetic)
    touched = [
        c.execute(select(notes.c.id).where(notes.c.u.in_(mine)).limit(1)).first(),
        c.execute(select(people.c.id).where(people.c.is_synthetic, people.c.v > 1).limit(1)).first(),
        c.execute(select(tickets.c.id).where(tickets.c.u.in_(mine), tickets.c.v > 1).limit(1)).first(),
        c.execute(select(reviews.c.id).where(reviews.c.u.in_(mine), reviews.c.v > 1).limit(1)).first(),
        c.execute(
            select(events.c.id).join(campaign, events.c.c == campaign.c.id)
            .where(events.c.u.in_(mine), ~campaign.c.is_synthetic).limit(1)
        ).first(),
        c.execute(select(tickets.c.id).where(tickets.c.u.in_(mine), ~tickets.c.id.like("T%")).limit(1)).first(),
    ]  # fmt: skip
    if any(touched) and not force:
        raise SystemExit("Örnek kayıtlarda elle yapılmış değişiklik var. Silinmemesi için durduruldu.")
    c.execute(delete(people).where(people.c.is_synthetic))
    c.execute(delete(campaign).where(campaign.c.is_synthetic))
    seed(c)
    enrich(c)


if __name__ == "__main__":
    import asyncio
    import sys

    from .model import engine

    async def main():
        async with engine.begin() as c:
            await c.run_sync(rebuild, "--zorla" in sys.argv)
        await engine.dispose()

    asyncio.run(main())
    print("Örnek kayıtlar yenilendi.")

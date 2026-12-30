import webbrowser, threading
from backend.main import app, init, DATA
import uvicorn


def running():
    """8020'de bu CRM zaten açık mı? (ana klasördeki BASLAT.cmd ile açılmış olabilir)"""
    import urllib.request

    try:
        with urllib.request.urlopen("http://127.0.0.1:8020/openapi.json", timeout=5) as r:
            return b"Hirelign CRM" in r.read()
    except OSError:
        return False


if __name__ == "__main__":
    if running():
        print("CRM zaten açık. İkinci kez başlatılmadı: http://127.0.0.1:8020/crm/")
        webbrowser.open("http://127.0.0.1:8020/crm/")
        raise SystemExit(0)
    import asyncio
    from backend.model import engine

    async def prepare():
        await init()
        await engine.dispose()

    asyncio.run(prepare())
    print("Hirelign CRM   http://127.0.0.1:8020/crm/")
    print("Formlar        http://127.0.0.1:8020/test/")
    print("API            http://127.0.0.1:8020/docs")
    if (DATA / "demo.txt").exists():
        print("Yerel test hesaplari (ekran paylasirken gizleyin):")
        print((DATA / "demo.txt").read_text("utf8"))
    threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:8020/crm/")).start()
    uvicorn.run(app, host="127.0.0.1", port=8020)

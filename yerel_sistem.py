"""Hirelign'i bu bilgisayarda başlatır, durdurur ve durumunu gösterir (yalnız Windows, yalnız localhost).

    python yerel_sistem.py baslat [--ekransiz] [--demo]   (demo: OpenAI anahtarı istemez, hazır yanıtlar kullanır)
    python yerel_sistem.py durdur
    python yerel_sistem.py durum
    python yerel_sistem.py eposta     (son hesap e-postasındaki bağlantıyı tarayıcıda açar)

Yalnız kendi başlattığı iki süreci yönetir: süreç numarası, başlama anıyla birlikte .calisma klasöründe
tutulur. Bir port başka bir programdaysa o programa dokunmaz. Anahtarları okumaz ve yazmaz.
"""

import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / ".calisma"
RECORD = WORK / "surecler.json"
ENGINE = ROOT / "uygulama"
CRM = ROOT / "crm"
SITE, PANEL, SCREEN = "http://localhost:8000/", "http://localhost:8000/panel/", "http://127.0.0.1:8020/crm/"
SERVICES = {
    # ad: klasör, uvicorn uygulaması, port, hazır sayılması için yanıt vermesi gereken adresler
    "crm": (CRM, "backend.main:app", 8020, [SCREEN]),
    "motor": (ENGINE, "app.main:app", 8000, ["http://127.0.0.1:8000/health", "http://127.0.0.1:8000/health/ready", "http://127.0.0.1:8000/panel/"]),
}
READY_SECONDS = 90
STOP_SECONDS = 20
# Üst süreçten yalnız bunlar geçer: OPENAI_API_KEY, OPENAI_BASE_URL, DATABASE_URL gibi bir değer
# başka bir yerden sessizce devreye giremez. Ayarlar her servisin kendi .env dosyasından okunur.
PASSED = (
    "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "PATH", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE",
    "HOMEPATH", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE", "OS", "USERNAME", "USERDOMAIN", "COMPUTERNAME",
)  # fmt: skip
PANGO = (r"C:\msys64\ucrt64\bin", r"C:\msys64\mingw64\bin")
NO_WINDOW, NEW_GROUP, BREAKAWAY = 0x08000000, 0x00000200, 0x01000000

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = wintypes.HANDLE




def environment() -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key.upper() in PASSED}
    env |= {"PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    folder = next((p for p in PANGO if Path(p, "libpango-1.0-0.dll").is_file()), None)
    if folder:
        env["WEASYPRINT_DLL_DIRECTORIES"] = folder
    return env


def born(pid: int) -> int | None:
    """Sürecin başlama anı; süreç yoksa ya da bittiyse None. Numara yeniden kullanılırsa an farklı olur."""
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    handle = wintypes.HANDLE(handle)
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:
            return None
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return None
        return (times[0].dwHighDateTime << 32) + times[0].dwLowDateTime
    finally:
        kernel32.CloseHandle(handle)


def recorded() -> dict[str, dict[str, int]]:
    """Kayıttaki süreçlerden hâlâ bizim olanlar."""
    try:
        data = json.loads(RECORD.read_text("utf-8"))
        return {k: v for k, v in data.items() if k in SERVICES and born(v["pid"]) == v["born"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def write_record(data: dict[str, dict[str, int]]) -> None:
    WORK.mkdir(exist_ok=True)
    draft = RECORD.with_suffix(".tmp")
    draft.write_text(json.dumps(data), "utf-8")
    draft.replace(RECORD)


def owner_of(port: int) -> str | None:
    """Portu dinleyen süreç: 'numara (ad)', kimse yoksa None."""
    listing = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, errors="replace", check=False)
    for line in listing.stdout.splitlines():
        part = line.split()
        if len(part) == 5 and part[1].rsplit(":", 1)[-1] == str(port) and part[2].endswith(":0"):
            task = subprocess.run(["tasklist", "/FI", f"PID eq {part[4]}", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace", check=False)
            name = task.stdout.strip().split('"')[1] if '"' in task.stdout else "?"
            return f"{part[4]} ({name})"
    return None


def answers(url: str) -> bool:
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=5) as reply:
            return reply.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


def healthy(name: str) -> bool:
    return all(answers(url) for url in SERVICES[name][3])


def python_of(folder: Path) -> Path:
    return folder / ".venv" / "Scripts" / "python.exe"


def tail(name: str, lines: int = 12) -> str:
    """Günlüğün sonu. Bağlantı ya da e-posta içeren satırlar gösterilmez: içinde tek kullanımlık kod olabilir."""
    try:
        rows = (WORK / f"{name}.log").read_text("utf-8", "replace").splitlines()
    except OSError:
        return "  (günlük yok)"
    safe = [row for row in rows if not re.search(r"token=|reset=|@|key", row, re.I)]
    return "\n".join("  " + row[:200] for row in safe[-lines:])


def launch(name: str, demo: bool = False) -> dict[str, int]:
    folder, target, port, _ = SERVICES[name]
    log = WORK / f"{name}.log"
    if log.exists() and log.stat().st_size > 5_000_000:
        log.replace(log.with_suffix(".eski.log"))
    command = [str(python_of(folder)), "-m", "uvicorn", target, "--host", "127.0.0.1", "--port", str(port)]
    if demo and name == "motor":  # gerçek uygulama, yalnız dil modeli yerine hazır yanıtlar; veritabanı geçicidir
        command = [str(python_of(folder)), "-m", "scripts.demo_server", "--port", str(port)]
    with log.open("ab") as out:
        for extra in (BREAKAWAY, 0):  # izin verilirse başlatan pencerenin iş kümesinden de ayrılır
            try:
                process = subprocess.Popen(  # noqa: S603
                    command, cwd=folder, env=environment(), stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                    creationflags=NO_WINDOW | NEW_GROUP | extra, close_fds=True,
                )  # fmt: skip
                break
            except PermissionError:
                if not extra:
                    raise
    return {"pid": process.pid, "born": born(process.pid) or 0}


def start(screens: bool, demo: bool = False) -> int:
    WORK.mkdir(exist_ok=True)
    for folder in (ENGINE, CRM):
        if not python_of(folder).is_file():
            print(f"Sanal ortam bulunamadı: {folder.name}\\.venv. Önce KURULUM.cmd dosyasını çalıştır.")
            return 1
        if not (folder / ".env").is_file():
            print(f"Ayar dosyası yok: {folder.name}\\.env. Önce: py -3.12 yerel_hazirlik.py --init")
            return 1
    ours = recorded()
    for name, (_, _, port, _) in SERVICES.items():
        holder = None if name in ours else owner_of(port)
        if holder:
            print(f"{port} numaralı port başka bir programda: {holder}. Ona dokunulmadı.")
            print("O programı kendin kapat, sonra BASLAT.cmd dosyasını yeniden çalıştır.")
            return 2
    if "motor" not in ours:
        done = subprocess.run([str(python_of(ENGINE)), "-m", "alembic", "upgrade", "head"], cwd=ENGINE, env=environment(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # fmt: skip
        if done.returncode:
            print("Motorun veritabanı hazırlanamadı:\n" + "\n".join("  " + x[:200] for x in done.stderr.splitlines()[-6:]))
            return 1
    for name in SERVICES:
        if name not in ours:
            ours[name] = launch(name, demo)
            write_record(ours)
    limit = time.monotonic() + READY_SECONDS
    waiting = set(SERVICES)
    while waiting and time.monotonic() < limit:
        for name in sorted(waiting):
            if born(ours[name]["pid"]) != ours[name]["born"]:
                print(f"{name} açılırken kapandı. Günlüğün sonu ({WORK / (name + '.log')}):\n{tail(name)}")
                return 1
            if healthy(name):
                waiting.discard(name)
                print(f"{name} hazır.")
        time.sleep(0.4)
    if waiting:
        for name in waiting:
            print(f"{name} {READY_SECONDS} saniyede hazır olmadı. Günlüğün sonu:\n{tail(name)}")
        return 1
    print(f"\nTanıtım sitesi : {SITE}\nWeb paneli     : {PANEL}\nCRM            : {SCREEN}\n\nKapatmak için DURDUR.cmd")
    if screens:
        webbrowser.open(SITE)
        webbrowser.open(SCREEN)
    return 0


def ask_to_stop(pid: int) -> None:
    """Sürecin gizli konsoluna Ctrl+Break yollar: uvicorn işini bitirip kapanır."""
    kernel32.FreeConsole()
    if kernel32.AttachConsole(pid):
        kernel32.GenerateConsoleCtrlEvent(1, pid)


def stop() -> int:
    ours = recorded()
    if not ours:
        print("Bu klasörün başlattığı çalışan servis yok.")
    left = dict(ours)
    for item in ours.values():  # ayrı süreçte: bu pencerenin konsolu değişmesin
        subprocess.run([sys.executable, str(Path(__file__)), "_kapat", str(item["pid"])], creationflags=NO_WINDOW, check=False)
    limit = time.monotonic() + STOP_SECONDS
    while left and time.monotonic() < limit:
        left = {k: v for k, v in left.items() if born(v["pid"]) == v["born"]}
        time.sleep(0.2)
    for name, item in left.items():
        subprocess.run(["taskkill", "/PID", str(item["pid"]), "/T", "/F"], capture_output=True, check=False)
        print(f"{name} zamanında kapanmadı, sonlandırıldı.")
    for name in ours:
        if name not in left:
            print(f"{name} kapandı.")
    write_record({})
    for name, (_, _, port, _) in SERVICES.items():
        holder = owner_of(port)
        if holder:
            print(f"{port} portunu hâlâ başka bir program kullanıyor: {holder}. ({name} değil, dokunulmadı.)")
    return 0


def status() -> int:
    ours = recorded()
    for name, (_, _, port, _) in SERVICES.items():
        text = "çalışıyor ve sağlıklı" if name in ours and healthy(name) else "çalışıyor, yanıt vermiyor" if name in ours else "kapalı"
        print(f"{name}: {text} (port {port})")
    return 0 if len(ours) == len(SERVICES) else 1


def open_mail() -> int:
    """E-posta gönderilmediği için (MAIL_TO_CONSOLE) son hesap bağlantısını tarayıcıda açar, ekrana yazmaz."""
    try:
        text = (WORK / "motor.log").read_text("utf-8", "replace")
    except OSError:
        text = ""
    links = re.findall(r"http://localhost:8000/\S*(?:token|reset)=\S+", text)
    if not links:
        print("Bekleyen bir hesap bağlantısı bulunamadı.")
        return 1
    webbrowser.open(links[-1])
    print("Son hesap e-postasındaki bağlantı tarayıcıda açıldı.")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) == 3 and sys.argv[1] == "_kapat":
        ask_to_stop(int(sys.argv[2]))
        return 0
    parser = argparse.ArgumentParser(description="Hirelign yerel sistem")
    parser.add_argument("komut", choices=["baslat", "durdur", "durum", "eposta"])
    parser.add_argument("--demo", action="store_true", help="OpenAI anahtarı olmadan, hazır yanıtlarla aç")
    parser.add_argument("--ekransiz", action="store_true", help="tarayıcı açma")
    args = parser.parse_args()
    if args.komut == "baslat":
        return start(not args.ekransiz, args.demo)
    return {"durdur": stop, "durum": status, "eposta": open_mail}[args.komut]()


if __name__ == "__main__":
    raise SystemExit(main())

"""Hirelign için çevrimdışı anahtar kaydı. Ağ bağlantısı kurmaz."""
from pathlib import Path
import os
import re
import tempfile
import runpy

ROOT = Path(__file__).resolve().parent
PATTERN = re.compile(r"^\s*(?:export\s+)?OPENAI_API_KEY\s*=", re.I)


class SetupError(Exception):
    pass


def contains_key(value):
    return bool(value.strip().strip("'\"").strip())


def save_key(secret):
    secret = secret.strip()
    if not re.fullmatch(r"sk-[A-Za-z0-9_.-]{16,}", secret):
        raise SetupError("Biçimi kontrol et. Yalnızca OpenAI API anahtarını yapıştır.")
    engine = ROOT / "uygulama"
    target = engine / ".env"
    if engine.resolve() != engine or target.is_symlink() or not (engine / "app/main.py").is_file():
        raise SetupError("Motor klasörü bulunamadı veya beklenmeyen bir bağlantı var.")
    if os.environ.get('OPENAI_API_KEY') and os.environ['OPENAI_API_KEY'] != secret:
        raise SetupError("Windows ortamında farklı bir OPENAI_API_KEY var. Mevcut ayarı korumak için yazma durduruldu.")
    if not target.exists():
        try:
            runpy.run_path(str(ROOT / "yerel_hazirlik.py"))["initialize"]()
        except SystemExit:
            raise SetupError("Kısmi kurulum veya mevcut veri bulundu. Sunucu ayarlarını koruyarak önce yerel kurulumu tamamla.") from None
    previous = target.read_bytes()
    lines = previous.decode("utf-8").splitlines()
    indexes = [i for i, line in enumerate(lines) if PATTERN.match(line)]
    if len(indexes)>1:
        raise SetupError("Birden fazla anahtar satırı var. Dosya değiştirilmedi.")
    if indexes:
        idx = indexes[0]
        if contains_key(lines[idx].split("=", 1)[1]):
            raise SetupError("Bu klasörde zaten bir OpenAI anahtarı var. Üzerine yazılmadı.")
        lines[idx] = "OPENAI_API_KEY=" + secret
    else:
        lines.append("OPENAI_API_KEY=" + secret)
    fd, tmp = tempfile.mkstemp(prefix=".env.", dir=engine)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(("\n".join(lines) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        if target.read_bytes() != previous:
            raise SetupError("Kurulum sırasında ayarlar değişti. Tekrar kontrol et.")
        os.replace(tmp, target)
    finally:
        Path(tmp).unlink(missing_ok=True)


def main():
    import tkinter as tk
    from tkinter import ttk, messagebox
    window = tk.Tk()
    window.title("Hirelign | Yerel API ayarı")
    window.resizable(False, False)
    pane = ttk.Frame(window, padding=22)
    pane.pack()
    ttk.Label(pane, text="OpenAI API anahtarı", font=("Segoe UI", 14, "bold")).pack(anchor="w")
    ttk.Label(pane, text="Anahtar yalnız bu bilgisayardaki uygulama/.env dosyasına yazılır.\nDosya düz metindir. Klasörü ayarlarıyla birlikte paylaşma.\nKaydetmek API isteği göndermez. Uygulamadaki gerçek istekler ücretli olabilir.", justify="left").pack(anchor="w", pady=12)
    box=ttk.Entry(pane, width=62, show="*", exportselection=False)
    box.pack(fill="x")
    box.focus_set()
    def submit(event=None):
        try:
            save_key(box.get())
        except SetupError as exc:
            messagebox.showwarning("Kontrol gerekiyor", str(exc), parent=window)
        except Exception:
            messagebox.showerror("Kurulum tamamlanamadı", "Yazma iznini ve klasör yapısını kontrol et. Anahtarı sohbetle paylaşma.", parent=window)
        else:
            box.delete(0,"end")
            messagebox.showinfo("Hazır", "Anahtar yerelde kaydedildi. Bağlantı henüz sınanmadı. Motor açıksa yeniden başlat.", parent=window)
            window.destroy()
    window.bind("<Return>",submit)
    window.bind("<Escape>",lambda _:window.destroy())
    ttk.Button(pane,text="Yerelde kaydet",command=submit).pack(anchor="e",pady=(16,0))
    window.mainloop()


if __name__ == "__main__":
    main()

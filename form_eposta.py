"""CRM'deki "Bize ulaşın" mesajlarının e-posta ayarı. Yalnız yerel dosyaya yazar, ağa bağlanmaz."""
from pathlib import Path
import os
import re
import tempfile

CRM = Path(__file__).resolve().parent / "crm"
INBOX = "hirelign@gmail.com"
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class SetupError(Exception):
    pass


def save(sender, password, folder=CRM):
    sender, password = sender.strip(), re.sub(r"\s", "", password)
    if not ADDRESS.fullmatch(sender):
        raise SetupError("Gönderen Gmail adresini kontrol et.")
    if not re.fullmatch(r"[a-z]{16}", password):
        raise SetupError("Uygulama şifresi 16 küçük harftir. Normal Gmail şifren burada çalışmaz.")
    target = folder / ".env"
    if target.is_symlink() or not target.is_file():
        raise SetupError("CRM'in .env dosyası bulunamadı. Önce BASLAT.cmd ile kurulumu tamamla.")
    values = {
        "SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587", "SMTP_FROM": sender,
        "SMTP_TO": INBOX, "SMTP_USER": sender, "SMTP_PASSWORD": password,
    }
    previous = target.read_bytes()
    kept = [x for x in previous.decode("utf-8-sig").splitlines() if x.split("=", 1)[0].strip() not in values]
    fd, tmp = tempfile.mkstemp(prefix=".env.", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(("\n".join(kept + [f"{k}={v}" for k, v in values.items()]) + "\n").encode("utf-8"))
        if target.read_bytes() != previous:
            raise SetupError("Ayarlar bu sırada değişti. Yeniden dene.")
        os.replace(tmp, target)
    finally:
        Path(tmp).unlink(missing_ok=True)


def main():
    import tkinter as tk
    from tkinter import ttk, messagebox

    window = tk.Tk()
    window.title("Hirelign | Form e-postası")
    window.resizable(False, False)
    pane = ttk.Frame(window, padding=22)
    pane.pack()
    ttk.Label(pane, text="Bize ulaşın mesajları", font=("Segoe UI", 14, "bold")).pack(anchor="w")
    ttk.Label(pane, justify="left", text=(
        f"Mesajlar {INBOX} adresine gönderilir.\n"
        "Uygulama şifresini Google Hesabı > Güvenlik > Uygulama şifreleri bölümünden al\n"
        "(iki adımlı doğrulama açık olmalı).\n"
        "Bilgiler yalnız bu bilgisayardaki crm/.env dosyasına düz metin yazılır."
    )).pack(anchor="w", pady=12)
    ttk.Label(pane, text="Gönderen Gmail adresi").pack(anchor="w")
    sender = ttk.Entry(pane, width=62)
    sender.insert(0, INBOX)
    sender.pack(fill="x", pady=(0, 10))
    ttk.Label(pane, text="Uygulama şifresi (16 harf)").pack(anchor="w")
    secret = ttk.Entry(pane, width=62, show="*", exportselection=False)
    secret.pack(fill="x")
    secret.focus_set()

    def submit(event=None):
        try:
            save(sender.get(), secret.get())
        except SetupError as exc:
            messagebox.showwarning("Kontrol gerekiyor", str(exc), parent=window)
        except Exception:
            messagebox.showerror("Kaydedilemedi", "Yazma iznini ve klasör yapısını kontrol et.", parent=window)
        else:
            secret.delete(0, "end")
            messagebox.showinfo("Hazır", "Kaydedildi. Şimdi DURDUR.cmd, sonra BASLAT.cmd çalıştır.", parent=window)
            window.destroy()

    window.bind("<Return>", submit)
    window.bind("<Escape>", lambda _: window.destroy())
    ttk.Button(pane, text="Yerelde kaydet", command=submit).pack(anchor="e", pady=(16, 0))
    window.mainloop()


if __name__ == "__main__":
    main()

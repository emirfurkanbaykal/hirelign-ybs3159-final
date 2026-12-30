"""The service e-mails of an account: the link that proves an address, and the one for a password.

Plain text, Turkish, no tracking, no promotion: they are messages the person asked for.
"""


def verify_message(link: str) -> tuple[str, str]:
    return (
        "Hirelign: e-posta adresini doğrula",
        "Hirelign hesabı açmak için bu adresi kullandın.\n\n"
        f"Adresini doğrulamak için bağlantıya tıkla (48 saat geçerli):\n{link}\n\n"
        "Bu isteği sen yapmadıysan yok sayabilirsin: doğrulanmayan hesap kullanılamaz.",
    )


def reset_message(link: str) -> tuple[str, str]:
    return (
        "Hirelign: şifreni yenile",
        "Hirelign hesabın için şifre yenileme isteği aldık.\n\n"
        "Yeni şifre belirlemek için bağlantıya tıkla (1 saat geçerli, bir kez kullanılır):\n"
        f"{link}\n\n"
        "Bu isteği sen yapmadıysan hiçbir şey yapma: şifren değişmedi.",
    )

"""The vault service: a CV and one job alert that a person chose to keep, sealed."""

from app.services.vault.sealer import Sealer
from app.services.vault.service import VaultService

__all__ = ["Sealer", "VaultService"]

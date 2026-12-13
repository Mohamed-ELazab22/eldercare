"""Imports every model module so their tables are registered on Base.metadata.

Alembic (migrations/env.py) and the tests import this module; add new model modules here.
"""

from app.modules.auth.models import RefreshToken, User
from app.modules.profiles.models import PatientProfile, ProviderProfile

__all__ = ["PatientProfile", "ProviderProfile", "RefreshToken", "User"]

"""Request body for account deactivation."""

from app.modules.auth.schemas import AnyPassword, StrictModel


class DeactivateRequest(StrictModel):
    password: AnyPassword

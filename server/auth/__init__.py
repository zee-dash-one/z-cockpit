"""Autenticação e autorização do z-cockpit (ver .docs/seguranca.md)."""

from server.auth.core import (  # noqa: F401
    authorize,
    can,
    optional_principal,
    permissions_for,
    register_provider,
    require_human_owner,
    require_principal,
    validate_config,
)
from server.auth.principal import OWNER_ID, Principal  # noqa: F401

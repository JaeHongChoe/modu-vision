"""Standalone pytest profiles use the same isolated stores and disk as backend tests.

Installed-service and customer-life rehearsals run outside pytest.
"""
from backend.conftest import steady_disk  # noqa: F401

"""Database-per-tenant switching.

Every gym (tenant) has its own SQLite file in tenants/. For the duration of a request we point the
thread-local "default" connection at that file, so ALL existing code (atomic blocks, caches keyed by
DB name, management commands) works unchanged and gyms can never see each other's data.
"""
import copy
import threading
from contextlib import contextmanager

from django.db import connections
from django.db.utils import load_backend

_state = threading.local()


def current_tenant():
    return getattr(_state, "tenant", None)


@contextmanager
def use_db(path, tenant=None):
    cfg = copy.deepcopy(connections.settings["default"])
    cfg["NAME"] = str(path)
    backend = load_backend(cfg["ENGINE"])
    new_conn = backend.DatabaseWrapper(cfg, "default")
    original = connections["default"]
    previous_tenant = current_tenant()
    connections["default"] = new_conn
    _state.tenant = tenant
    try:
        yield new_conn
    finally:
        new_conn.close()
        connections["default"] = original
        _state.tenant = previous_tenant


@contextmanager
def use_tenant(tenant):
    with use_db(tenant.db_path, tenant) as conn:
        yield conn


class TenantRouter:
    """The tenant registry always lives in the main database ("registry" alias)."""

    def db_for_read(self, model, **hints):
        return "registry" if model._meta.app_label == "tenants" else None

    db_for_write = db_for_read

    def allow_relation(self, obj1, obj2, **hints):
        return None

    def allow_migrate(self, db, app_label, **hints):
        return None

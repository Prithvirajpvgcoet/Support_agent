"""Authentication and authorization policy for API routes."""

from .errors import Problem


def require_permission(db, customer, permission):
    """Require a named permission, preserving the demo's staff identity model.

    Permissions are data, not route-specific role conditionals.  This makes it
    possible to add real identity-provider subject mapping later without
    rewriting every handler.
    """
    allowed = db.execute(
        'SELECT 1 FROM staff_roles sr JOIN role_permissions rp ON rp.role=sr.role '
        'WHERE sr.staff_id=? AND rp.permission=? LIMIT 1',
        (customer['id'], permission),
    ).fetchone()
    if not allowed:
        raise Problem(403, 'Permission required: ' + permission, code='forbidden')


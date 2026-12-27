"""
be/core/rbac_models.py
SQLAlchemy ORM models for Role-Based Access Control (RBAC).
Supports both SQLite and PostgreSQL.
"""
from datetime import datetime
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    CheckConstraint,
    Boolean,
)
from sqlalchemy.orm import relationship

from db import Base

# D-077: a user holds at most one role per area. "hrflow" roles carry HRFlow keys,
# "apps" roles carry Contracts and Support Desk keys (see permission_catalog.is_app_key).
ROLE_AREA_HRFLOW = "hrflow"
ROLE_AREA_APPS = "apps"
ROLE_AREAS = (ROLE_AREA_HRFLOW, ROLE_AREA_APPS)
_AREA_CHECK_SQL = "area IN ('hrflow', 'apps')"


class PermissionDB(Base):
    __tablename__ = "permissions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    key = Column(String(100), unique=True, nullable=False, index=True)
    description = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    roles = relationship("RoleDB", secondary="role_permissions", back_populates="permissions", overlaps="role_permission_entries,permission,role")


class RoleDB(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), unique=True, nullable=False, index=True)
    system_key = Column(String(50), unique=True, nullable=True, index=True)
    is_locked = Column(Boolean, nullable=False, default=False)
    description = Column(String(255), nullable=True)
    area = Column(String(16), nullable=False, default=ROLE_AREA_HRFLOW, server_default=ROLE_AREA_HRFLOW)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(_AREA_CHECK_SQL, name="ck_roles_area"),
        # Target of the composite key on user_roles, so a role only sits in its own area's slot.
        UniqueConstraint("id", "area", name="uq_roles_id_area"),
    )

    permissions = relationship("PermissionDB", secondary="role_permissions", back_populates="roles", overlaps="role_permission_entries,permission,role")
    user_roles = relationship(
        "UserRoleDB",
        back_populates="role",
        cascade="all, delete-orphan",
        foreign_keys="UserRoleDB.role_id",
        primaryjoin="RoleDB.id == UserRoleDB.role_id",
    )


class RolePermissionDB(Base):
    __tablename__ = "role_permissions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False, index=True)
    permission_id = Column(Integer, ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("role_id", "permission_id", name="uq_role_permission"),
    )

    role = relationship("RoleDB", backref="role_permission_entries", overlaps="permissions,roles")
    permission = relationship("PermissionDB", backref="role_permission_entries", overlaps="permissions,roles")


class UserRoleDB(Base):
    __tablename__ = "user_roles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False, index=True)
    # Copied from the role on assignment; the composite key below keeps it equal to roles.area.
    area = Column(String(16), nullable=False, default=ROLE_AREA_HRFLOW, server_default=ROLE_AREA_HRFLOW)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "role_id", name="uq_user_role"),
        # D-077: one role per user and area (replaces the single-role rule of D-011/D-012).
        UniqueConstraint("user_id", "area", name="uq_user_roles_user_area"),
        CheckConstraint(_AREA_CHECK_SQL, name="ck_user_roles_area"),
        ForeignKeyConstraint(
            ["role_id", "area"], ["roles.id", "roles.area"],
            name="fk_user_roles_role_area", ondelete="CASCADE",
        ),
    )

    user = relationship("UserDB", back_populates="user_roles")
    role = relationship(
        "RoleDB",
        back_populates="user_roles",
        foreign_keys=[role_id],
        primaryjoin="UserRoleDB.role_id == RoleDB.id",
    )


try:
    import models_db  # noqa: E402, F401
except ImportError:
    pass

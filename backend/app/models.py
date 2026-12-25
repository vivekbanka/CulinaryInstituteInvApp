from datetime import datetime 
import uuid

import sqlalchemy as sa
from typing import Any, Dict, List, Optional, ClassVar
from pydantic import EmailStr
from sqlmodel import Field, Relationship, SQLModel,Column,TIMESTAMP, text
from sqlalchemy.orm import relationship


# Shared properties
class UserBase(SQLModel):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    is_active: bool = True
    is_superuser: bool = False
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on creation
class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=40)


class UserRegister(SQLModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=8, max_length=40)
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on update, all are optional
class UserUpdate(UserBase):
    email: EmailStr | None = Field(default=None, max_length=255)  # type: ignore
    password: str | None = Field(default=None, min_length=8, max_length=40)


class UserUpdateMe(SQLModel):
    full_name: str | None = Field(default=None, max_length=255)
    email: EmailStr | None = Field(default=None, max_length=255)


class UpdatePassword(SQLModel):
    current_password: str = Field(min_length=8, max_length=40)
    new_password: str = Field(min_length=8, max_length=40)


# Database model, database table inferred from class name
class User(UserBase, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    hashed_password: str


# Properties to return via API, id is always required
class UserPublic(UserBase):
    id: uuid.UUID


class UsersPublic(SQLModel):
    data: list[UserPublic]
    count: int


# Item Category shared propeties

class ItemCategoryBase(SQLModel):
    item_category_name: str = Field(min_length=1, max_length=255)
    item_category_code: str = Field(min_length=1, max_length=100)
    item_category_isactive: bool = Field(default=True)

class ItemCategoryCreate(ItemCategoryBase):
    """Model for creating a new category"""
    pass

class ItemCategoryUpdate(SQLModel):
    """Model for updating an existing category"""
    item_category_code: str | None= Field(default=None, min_length=1, max_length=100)
    item_category_name: str | None = Field(default=None, max_length=255)
    item_category_isactive: bool| None = Field(default=None)

class ItemCategory(ItemCategoryBase, table=True):
    item_category_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    item_category_name: str = Field(max_length=255)
    item_category_code: str = Field(max_length=100)
     # Audit fields
    created_at: datetime = Field(default_factory=lambda: datetime.now(), nullable=False)
    updated_at: datetime | None = Field(default=None, nullable=True)
    
    # Foreign keys
    created_by_id: uuid.UUID = Field(foreign_key="user.id", nullable=False)
    updated_by_id: uuid.UUID | None= Field(foreign_key="user.id", nullable=True)

     # Relationships
    created_by: User = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[ItemCategory.created_by_id]"}
    )
    updated_by: User | None = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[ItemCategory.updated_by_id]"}
    )
     # Relationship to subcategories
    subcategories: List["ItemSubCategory"] = Relationship(
        back_populates="category", 
        sa_relationship_kwargs={"cascade": "all, delete-orphan"}
    )


class ItemCategoryPublic(ItemCategoryBase):
    """Model for public API responses"""
    item_category_id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by_id: uuid.UUID
    updated_by_id: Optional[uuid.UUID] = None


class ItemCategoriesPublic(SQLModel):
    """Container for multiple categories"""
    data: List[ItemCategoryPublic]
    count: int




class ItemSubCategoryBase(SQLModel):
    item_subcategory_name: str = Field(min_length=1, max_length=255)
    item_subcategory_code: str = Field(min_length=1, max_length=100)
    item_subcategory_isactive: bool = Field(default=True)
    # Foreign key to parent category
    item_category_id: uuid.UUID = Field(foreign_key="itemcategory.item_category_id")


class ItemSubCategoryCreate(ItemSubCategoryBase):
    """Model for creating a new subcategory"""
    pass


class ItemSubCategoryUpdate(SQLModel):
    """Model for updating an existing subcategory"""
    item_subcategory_name: str | None = Field(default=None, max_length=255)
    item_subcategory_code: str | None = Field(default=None, min_length=1, max_length=100)
    item_subcategory_isactive: bool | None = Field(default=None)
    item_category_id: uuid.UUID | None = Field(default=None)


class ItemSubCategory(ItemSubCategoryBase, table=True):
    item_subcategory_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    item_subcategory_name: str = Field(max_length=255)
    item_subcategory_code: str = Field(max_length=100)
    
    # Audit fields
    created_at: datetime = Field(default_factory=lambda: datetime.now(), nullable=False)
    updated_at: datetime | None = Field(default=None, nullable=True)
    
    # Foreign keys
    created_by_id: uuid.UUID = Field(foreign_key="user.id", nullable=False)
    updated_by_id: uuid.UUID | None = Field(foreign_key="user.id", nullable=True)

    # Relationships
    created_by: User = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[ItemSubCategory.created_by_id]"}
    )
    updated_by: User | None = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[ItemSubCategory.updated_by_id]"}
    )
    # # Define the relationship to ItemCategory without expecting a back_populates
    # category: ItemCategory = Relationship(
    #     sa_relationship_kwargs={"foreign_keys": "[ItemSubCategory.item_category_id]"}
    # )
    category: "ItemCategory" = Relationship(
        back_populates="subcategories",
        sa_relationship_kwargs={"foreign_keys": "[ItemSubCategory.item_category_id]"}
    )
   
    
   


# # Add this to the ItemCategory class to establish the relationship
# ItemCategory.subcategories: List[ItemSubCategory] = Relationship(
#     back_populates="category", sa_relationship_kwargs={"cascade": "all, delete-orphan"}
# )


class ItemSubCategoryPublic(ItemSubCategoryBase):
    """Model for public API responses"""
    item_subcategory_id: uuid.UUID
    item_category_name: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by_id: uuid.UUID
    updated_by_id: Optional[uuid.UUID] = None
    # Use the Forward Reference for the category to avoid circular imports
    category: Optional["ItemCategoryPublic"] = None
    
    class Config:
        orm_mode = True


class ItemSubCategoriesPublic(SQLModel):
    """Container for multiple subcategories"""
    data: List[ItemSubCategoryPublic]
    count: int


# For a more complete response that includes the parent category information
class ItemSubCategoryWithCategory(ItemSubCategoryPublic):
    """Model for public API responses with category details"""
    category: Optional["ItemCategoryPublic"] = None




class RolesBase(SQLModel):
    role_name: str = Field(min_length=1, max_length=255)
    role_is_active :bool = Field(default = True)

class RolesCreate(RolesBase):
    """ Model for creating Roles"""
    pass

class RolesUpdate(SQLModel):
    """Model to update roles information"""
    role_name: str | None = Field(min_length=1, max_length=255)
    role_is_active :bool | None = Field(default = None)

class Roles(RolesBase, table=True):
    __tablename__ = "roles"
    role_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    role_name: str = Field(max_length=255)
    role_is_active :bool = Field(default = True)
     # Audit fields
    created_at: datetime = Field(default_factory=lambda: datetime.now(), nullable=False)
    updated_at: datetime | None = Field(default=None, nullable=True)
    
    # Foreign keys
    created_by_id: uuid.UUID = Field(foreign_key="user.id", nullable=False)
    updated_by_id: uuid.UUID | None= Field(foreign_key="user.id", nullable=True)

     # Relationships
    created_by: User = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Roles.created_by_id]"}
    )
    updated_by: User | None = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Roles.updated_by_id]"}
    )

class RolesPublic(RolesBase):
    """Model for the Public API response"""
    role_id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by_id: uuid.UUID
    updated_by_id: Optional[uuid.UUID] = None

class RolesPublicList(SQLModel):
    """Container for multiple categories"""
    data: List[RolesPublic]
    count: int

class RolesClaimsBase(SQLModel):
    role_claim_type: str = Field(min_length=1, max_length=100)
    role_claim_value: str = Field(min_length=1, max_length=100)
    role_claim_isactive: bool | None = Field(default = None)
    role_id: uuid.UUID = Field()

class RolesClaimsCreate(RolesClaimsBase):
    """Create Roles Claims"""
    pass

class RolesClaimsUpdate(RolesClaimsBase):
    role_claim_type: str = Field(min_length=1, max_length=100)
    role_claim_value: str = Field(min_length=1, max_length=100)
    role_claim_isactive: bool | None = Field(default = None)


class RoleClaims(RolesClaimsBase, table=True):
    __tablename__ = "roleclaims"
    
    role_claim_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    
    # Audit fields
    created_at: datetime = Field(default_factory=lambda: datetime.now(), nullable=False)
    updated_at: datetime | None = Field(default=None, nullable=True)
    
    # Foreign keys
    created_by_id: uuid.UUID = Field(foreign_key="user.id", nullable=False)
    updated_by_id: uuid.UUID | None = Field(foreign_key="user.id", nullable=True)
    role_id: uuid.UUID = Field(foreign_key="roles.role_id", nullable=False)

    # Relationships without back_populates
    created_by: User = Relationship(
        sa_relationship_kwargs={
            "primaryjoin": "RoleClaims.created_by_id == User.id",
            "foreign_keys": "[RoleClaims.created_by_id]"
        }
    )
    updated_by: User | None = Relationship(
        sa_relationship_kwargs={
            "primaryjoin": "RoleClaims.updated_by_id == User.id",
            "foreign_keys": "[RoleClaims.updated_by_id]"
        }
    )
    role: Roles = Relationship()  # Using default relationship to roles



class RolesClaimsPublic(RolesClaimsBase):
    """Model for public API Response"""
    role_claim_id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by_id: uuid.UUID
    updated_by_id: Optional[uuid.UUID] = None

class RolesClaimsPublicList(SQLModel):
    """Container for multiple subcategories"""
    data: List[RolesClaimsPublic]
    count: int

class UserRoleBase(SQLModel):
    """Base model for user role association"""
    is_active: bool = Field(default=True)


class UserRoleCreate(UserRoleBase):
    """Model for creating a user role association"""
    user_id: uuid.UUID
    role_id: uuid.UUID


class UserRoleUpdate(SQLModel):
    """Model for updating a user role association"""
    is_active: bool | None = Field(default=None)

class UserRole(UserRoleBase, table=True):
    __tablename__ = "userrole"
    
    # Primary key
    user_role_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    
    # Foreign keys
    user_id: uuid.UUID = Field(foreign_key="user.id", nullable=False)
    role_id: uuid.UUID = Field(foreign_key="roles.role_id", nullable=False)
    created_by_id: uuid.UUID = Field(foreign_key="user.id", nullable=False)
    updated_by_id: uuid.UUID | None = Field(foreign_key="user.id", nullable=True)
    
    # Audit fields
    created_at: datetime = Field(default_factory=lambda: datetime.now(), nullable=False)
    updated_at: datetime | None = Field(default=None, nullable=True)
    
    # Relationships - explicitly specify which foreign key to use for each relationship
    user: User = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[UserRole.user_id]"}
    )
    role: Roles = Relationship()
    created_by: User = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[UserRole.created_by_id]"}
    )
    updated_by: User | None = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[UserRole.updated_by_id]"}
    )

class UserRolePublic(UserRoleBase):
    """Model for public API responses"""
    user_role_id: uuid.UUID
    user_id: uuid.UUID
    role_id: uuid.UUID
    created_at: datetime
    updated_at: datetime | None = None
    created_by_id: uuid.UUID
    updated_by_id: uuid.UUID | None = None


class UserRolesPublic(SQLModel):
    """Container for multiple user role associations"""
    data: list[UserRolePublic]
    count: int



class LocationsBase(SQLModel):
    location_name: str = Field(min_length=1, max_length=255)
    location_is_active: bool = Field(default=True)

class LocationsCreate(LocationsBase):
    """ Model for creating Locations"""
    pass

class LocationsUpdate(SQLModel):
    """Model to update locations information"""
    location_name: str | None = Field(min_length=1, max_length=255)
    location_is_active: bool | None = Field(default=None)

class Locations(LocationsBase, table=True):
    __tablename__ = "locations"
    location_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    location_name: str = Field(max_length=255)
    location_is_active: bool = Field(default=True)
    
    # Audit fields
    created_at: datetime = Field(default_factory=lambda: datetime.now(), nullable=False)
    updated_at: datetime | None = Field(default=None, nullable=True)
    
    # Foreign keys
    created_by_id: uuid.UUID = Field(foreign_key="user.id", nullable=False)
    updated_by_id: uuid.UUID | None = Field(foreign_key="user.id", nullable=True)

    # Relationships
    created_by: User = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Locations.created_by_id]"}
    )
    updated_by: User = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Locations.updated_by_id]"}
    )

class LocationsPublic(LocationsBase):
    """Model for the Public API response"""
    location_id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by_id: uuid.UUID
    updated_by_id: Optional[uuid.UUID] = None

class LocationsPublicList(SQLModel):
    """Container for multiple locations"""
    data: List[LocationsPublic]
    count: int


# Semester Models

class SemestersBase(SQLModel):
    semester_name: str = Field(min_length=1, max_length=255)
    start_date: datetime = Field(nullable=False)
    end_date: datetime = Field(nullable=False)
    is_active: bool = Field(default=True)

class SemestersCreate(SemestersBase):
    """ Model for creating Semesters"""
    pass

class SemestersUpdate(SQLModel):
    """Model to update semesters information"""
    semester_name: str | None = Field(min_length=1, max_length=255, default=None)
    start_date: datetime | None = Field(default=None)
    end_date: datetime | None = Field(default=None)
    is_active: bool | None = Field(default=None)

class Semesters(SemestersBase, table=True):
    __tablename__ = "semesters"
    semester_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)

    # Audit fields
    created_at: datetime = Field(default_factory=lambda: datetime.now(), nullable=False)
    updated_at: datetime | None = Field(default=None, nullable=True)

    # Foreign keys
    created_by_id: uuid.UUID = Field(foreign_key="user.id", nullable=False)
    updated_by_id: uuid.UUID | None = Field(foreign_key="user.id", nullable=True)

    # Relationships
    created_by: "User" = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Semesters.created_by_id]"}
    )
    updated_by: "User" = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Semesters.updated_by_id]"}
    )


class SemestersPublic(SemestersBase):
    """Model for the Public API response"""
    semester_id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by_id: uuid.UUID
    updated_by_id: Optional[uuid.UUID] = None

class SemestersPublicList(SQLModel):
    """Container for multiple semesters"""
    data: List[SemestersPublic]
    count: int



# Course Models

class CoursesBase(SQLModel):
    course_name: str = Field(min_length=1, max_length=255)
    course_description: str = Field(default="")
    is_active: bool = Field(default=True)
    # Level 1-5 (database check) and owning program. Nullable for courses created before Phase 2.
    level: int | None = Field(default=None, ge=1, le=5)
    program_id: uuid.UUID | None = Field(default=None, foreign_key="programs.id", index=True)

class CoursesCreate(CoursesBase):
    """ Model for creating Courses"""

class CoursesUpdate(SQLModel):
    """Model to update courses information"""
    course_name: str | None = Field(min_length=1, max_length=255, default=None)
    course_description: str | None = Field(default=None)
    is_active: bool | None = Field(default=None)
    level: int | None = Field(default=None, ge=1, le=5)
    program_id: uuid.UUID | None = Field(default=None)

class CoursesPublic(CoursesBase):
    """Model for the Public API response"""
    course_id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by_id: uuid.UUID
    updated_by_id: Optional[uuid.UUID] = None

class CoursesPublicList(SQLModel):
    """Container for multiple courses"""
    data: List[CoursesPublic]
    count: int


class Courses(CoursesBase, table=True):
    __tablename__ = "courses"
    __table_args__ = (
        sa.CheckConstraint("level IS NULL OR level BETWEEN 1 AND 5", name="ck_courses_level"),
    )
    course_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)

    
    # Audit fields
    created_at: datetime = Field(default_factory=lambda: datetime.now(), nullable=False)
    updated_at: datetime | None = Field(default=None, nullable=True)
    
    # Foreign keys for audit
    created_by_id: uuid.UUID = Field(foreign_key="user.id", nullable=False)
    updated_by_id: uuid.UUID = Field(foreign_key="user.id", nullable=True)

    # Relationships
   
    created_by: "User" = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Courses.created_by_id]"}
    )
    updated_by: "User" = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Courses.updated_by_id]"}
    )



# Supplier Models

class SuppliersBase(SQLModel):
    supplier_name: str = Field(min_length=1, max_length=255)
    code: str | None = Field(default=None, max_length=10, unique=True)
    contact_person: str | None = Field(default=None, max_length=255)
    phone_number: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = Field(default=None)
    is_active: bool = Field(default=True)

class SuppliersCreate(SuppliersBase):
    """ Model for creating Suppliers"""
    pass

class SuppliersUpdate(SQLModel):
    """Model to update suppliers information"""
    supplier_name: str | None = Field(min_length=1, max_length=255, default=None)
    code: str | None = Field(default=None, max_length=10)
    contact_person: str | None = Field(default=None, max_length=255)
    phone_number: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = Field(default=None)
    is_active: bool | None = Field(default=None)

class Suppliers(SuppliersBase, table=True):
    __tablename__ = "suppliers"
    supplier_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    
    # Audit fields
    created_at: datetime = Field(default_factory=lambda: datetime.now(), nullable=False)
    updated_at: datetime | None = Field(default=None, nullable=True)
    
    # Foreign keys for audit
    created_by_id: uuid.UUID = Field(foreign_key="user.id", nullable=False)
    updated_by_id: uuid.UUID | None = Field(foreign_key="user.id", nullable=True)

    # Relationships
    created_by: "User" = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Suppliers.created_by_id]"}
    )
    updated_by: "User" = Relationship(
        sa_relationship_kwargs={"foreign_keys": "[Suppliers.updated_by_id]"}
    )

class SuppliersPublic(SuppliersBase):
    """Model for the Public API response"""
    supplier_id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by_id: uuid.UUID
    updated_by_id: Optional[uuid.UUID] = None

class SuppliersPublicList(SQLModel):
    """Container for multiple suppliers"""
    data: List[SuppliersPublic]
    count: int







# Generic message
class Message(SQLModel):
    message: str


# JSON payload containing access token
class Token(SQLModel):
    access_token: str
    token_type: str = "bearer"


# Contents of JWT token
class TokenPayload(SQLModel):
    """
    Model representing the decoded JWT payload
    """
    sub: Optional[str] = None
    exp: Optional[int] = None
    iat: Optional[int] = None
    is_superuser: Optional[bool] = False
    is_active: Optional[bool] = True
    roles: Optional[List[Dict[str, str]]] = []
    claims: Optional[Dict[str, List[str]]] = {}


class NewPassword(SQLModel):
    token: str
    new_password: str = Field(min_length=8, max_length=40)


# ---------------------------------------------------------------------------
# Phase 1: units, packs, inventory items, supplier items, prices, stock
# Conventions: `id` UUID PK, `is_active`, created/updated at/by (by = NULL for
# system-seeded rows). Quantities are Decimal in the item's base unit (g, ml, piece).
# ---------------------------------------------------------------------------
import enum
from datetime import date
from decimal import Decimal

import sqlalchemy as sa
from pydantic import field_validator

QTY = {"max_digits": 18, "decimal_places": 6}
MONEY = {"max_digits": 12, "decimal_places": 4}


def _now() -> datetime:
    return datetime.now()


class AuditFields(SQLModel):
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=_now, nullable=False)
    updated_at: datetime | None = Field(default=None)
    created_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    updated_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")


class AuditPublic(SQLModel):
    id: uuid.UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime | None = None


def _lower_strip(value: Any) -> Any:
    return value.strip().lower() if isinstance(value, str) else value


class Dimension(str, enum.Enum):
    mass = "mass"
    volume = "volume"
    count = "count"


# --- Units -----------------------------------------------------------------
class UnitBase(SQLModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=100)
    dimension: Dimension = Field(sa_type=sa.String(10))
    factor_to_base: Decimal = Field(gt=0, **QTY)

    _norm_code = field_validator("code", mode="before")(_lower_strip)


class UnitCreate(UnitBase):
    pass


class UnitUpdate(SQLModel):
    code: str | None = Field(default=None, min_length=1, max_length=20)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    factor_to_base: Decimal | None = Field(default=None, gt=0, **QTY)

    _norm_code = field_validator("code", mode="before")(_lower_strip)


class Unit(UnitBase, AuditFields, table=True):
    __tablename__ = "units"
    __table_args__ = (
        sa.UniqueConstraint("code", name="uq_units_code"),
        sa.CheckConstraint("factor_to_base > 0", name="ck_units_factor_positive"),
        sa.CheckConstraint("dimension in ('mass','volume','count')", name="ck_units_dimension"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    is_system: bool = Field(default=False)


class UnitPublic(UnitBase, AuditPublic):
    is_system: bool


class UnitsPublic(SQLModel):
    data: list[UnitPublic]
    count: int


# --- Pack types --------------------------------------------------------------
class PackTypeBase(SQLModel):
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=255)

    _norm_code = field_validator("code", mode="before")(_lower_strip)


class PackTypeCreate(PackTypeBase):
    pass


class PackTypeUpdate(SQLModel):
    code: str | None = Field(default=None, min_length=1, max_length=30)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=255)

    _norm_code = field_validator("code", mode="before")(_lower_strip)


class PackType(PackTypeBase, AuditFields, table=True):
    __tablename__ = "pack_types"
    __table_args__ = (sa.UniqueConstraint("code", name="uq_pack_types_code"),)
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)


class PackTypePublic(PackTypeBase, AuditPublic):
    pass


class PackTypesPublic(SQLModel):
    data: list[PackTypePublic]
    count: int


# --- Unit aliases (import cleanup) -------------------------------------------
class UnitAliasBase(SQLModel):
    alias: str = Field(min_length=1, max_length=50)
    unit_id: uuid.UUID | None = Field(default=None, foreign_key="units.id")
    pack_type_id: uuid.UUID | None = Field(default=None, foreign_key="pack_types.id")

    _norm_alias = field_validator("alias", mode="before")(_lower_strip)


class UnitAliasCreate(UnitAliasBase):
    pass


class UnitAliasUpdate(SQLModel):
    alias: str | None = Field(default=None, min_length=1, max_length=50)
    unit_id: uuid.UUID | None = None
    pack_type_id: uuid.UUID | None = None

    _norm_alias = field_validator("alias", mode="before")(_lower_strip)


class UnitAlias(UnitAliasBase, AuditFields, table=True):
    __tablename__ = "unit_aliases"
    __table_args__ = (
        sa.UniqueConstraint("alias", name="uq_unit_aliases_alias"),
        sa.CheckConstraint(
            "(unit_id IS NULL) <> (pack_type_id IS NULL)", name="ck_unit_aliases_one_target"
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)


class UnitAliasPublic(UnitAliasBase, AuditPublic):
    pass


class UnitAliasesPublic(SQLModel):
    data: list[UnitAliasPublic]
    count: int


# --- Inventory items ---------------------------------------------------------
class InventoryItemBase(SQLModel):
    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=500)
    item_subcategory_id: uuid.UUID | None = Field(
        default=None, foreign_key="itemsubcategory.item_subcategory_id"
    )
    base_unit_id: uuid.UUID = Field(foreign_key="units.id")
    density_g_per_ml: Decimal | None = Field(default=None, gt=0, **QTY)


class InventoryItemCreate(InventoryItemBase):
    pass


class InventoryItemUpdate(SQLModel):
    code: str | None = Field(default=None, min_length=1, max_length=50)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=500)
    item_subcategory_id: uuid.UUID | None = None
    density_g_per_ml: Decimal | None = Field(default=None, gt=0, **QTY)


class InventoryItem(InventoryItemBase, AuditFields, table=True):
    __tablename__ = "inventory_items"
    __table_args__ = (sa.UniqueConstraint("code", name="uq_inventory_items_code"),)
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)


class InventoryItemPublic(InventoryItemBase, AuditPublic):
    base_unit_code: str | None = None
    levels: list[int] = []  # allowed course levels; empty = all levels


class InventoryItemsPublic(SQLModel):
    data: list[InventoryItemPublic]
    count: int


# --- Supplier items (item <-> supplier, with purchase pack) -------------------
class SupplierItemBase(SQLModel):
    supplier_id: uuid.UUID = Field(foreign_key="suppliers.supplier_id")
    supplier_sku: str | None = Field(default=None, max_length=50)
    priority: int = Field(default=1, ge=1, le=2)
    pack_type_id: uuid.UUID = Field(foreign_key="pack_types.id")
    inner_count: int = Field(default=1, ge=1)
    inner_qty: Decimal = Field(gt=0, **QTY)
    inner_unit_id: uuid.UUID = Field(foreign_key="units.id")
    min_order_packs: Decimal = Field(default=Decimal(1), gt=0, **QTY)
    order_increment: Decimal = Field(default=Decimal(1), gt=0, **QTY)
    pack_label: str | None = Field(default=None, max_length=100)


class SupplierItemCreate(SupplierItemBase):
    pass


class SupplierItemUpdate(SQLModel):
    supplier_sku: str | None = Field(default=None, max_length=50)
    priority: int | None = Field(default=None, ge=1, le=2)
    pack_type_id: uuid.UUID | None = None
    inner_count: int | None = Field(default=None, ge=1)
    inner_qty: Decimal | None = Field(default=None, gt=0, **QTY)
    inner_unit_id: uuid.UUID | None = None
    min_order_packs: Decimal | None = Field(default=None, gt=0, **QTY)
    order_increment: Decimal | None = Field(default=None, gt=0, **QTY)
    pack_label: str | None = Field(default=None, max_length=100)


class SupplierItem(SupplierItemBase, AuditFields, table=True):
    __tablename__ = "supplier_items"
    __table_args__ = (
        sa.UniqueConstraint("supplier_id", "item_id", name="uq_supplier_items_supplier_item"),
        sa.CheckConstraint("priority in (1, 2)", name="ck_supplier_items_priority"),
        sa.CheckConstraint("inner_count >= 1 AND inner_qty > 0", name="ck_supplier_items_pack"),
        sa.CheckConstraint(
            "min_order_packs > 0 AND order_increment > 0", name="ck_supplier_items_order_rules"
        ),
        sa.Index(
            "uq_supplier_items_one_primary",
            "item_id",
            unique=True,
            postgresql_where=sa.text("priority = 1 AND is_active"),
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    item_id: uuid.UUID = Field(foreign_key="inventory_items.id", index=True)
    # Server-computed: inner_count x inner_qty converted to the item's base unit.
    pack_qty_base: Decimal = Field(gt=0, **QTY)


class SupplierItemPublic(SupplierItemBase, AuditPublic):
    item_id: uuid.UUID
    pack_qty_base: Decimal
    pack_display: str | None = None
    current_price: Decimal | None = None


class SupplierItemsPublic(SQLModel):
    data: list[SupplierItemPublic]
    count: int


# --- Supplier item prices (history; never overwritten) ------------------------
class SupplierItemPriceCreate(SQLModel):
    unit_price: Decimal = Field(ge=0, **MONEY)
    effective_from: date


class SupplierItemPrice(AuditFields, table=True):
    __tablename__ = "supplier_item_prices"
    __table_args__ = (
        sa.CheckConstraint("unit_price >= 0", name="ck_prices_non_negative"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="ck_prices_dates"
        ),
        sa.Index(
            "uq_prices_one_current",
            "supplier_item_id",
            unique=True,
            postgresql_where=sa.text("effective_to IS NULL"),
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    supplier_item_id: uuid.UUID = Field(foreign_key="supplier_items.id", index=True)
    unit_price: Decimal = Field(**MONEY)
    effective_from: date
    effective_to: date | None = None


class SupplierItemPricePublic(SQLModel):
    id: uuid.UUID
    supplier_item_id: uuid.UUID
    unit_price: Decimal
    effective_from: date
    effective_to: date | None
    created_at: datetime
    created_by_id: uuid.UUID | None


class SupplierItemPricesPublic(SQLModel):
    data: list[SupplierItemPricePublic]
    count: int


# --- Stock -------------------------------------------------------------------
class StockTxnType(str, enum.Enum):
    opening = "opening"
    receive = "receive"
    consume = "consume"
    adjust = "adjust"
    transfer_in = "transfer_in"
    transfer_out = "transfer_out"
    waste = "waste"


class StockLevel(SQLModel, table=True):
    __tablename__ = "stock_levels"
    __table_args__ = (
        sa.UniqueConstraint("item_id", "location_id", name="uq_stock_levels_item_location"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    item_id: uuid.UUID = Field(foreign_key="inventory_items.id")
    location_id: uuid.UUID = Field(foreign_key="locations.location_id")
    on_hand: Decimal = Field(default=Decimal(0), **QTY)
    par_level: Decimal | None = Field(default=None, ge=0, **QTY)
    updated_at: datetime = Field(default_factory=_now)


class StockLevelPublic(SQLModel):
    id: uuid.UUID
    item_id: uuid.UUID
    item_code: str
    item_name: str
    base_unit_code: str
    location_id: uuid.UUID
    location_name: str
    on_hand: Decimal
    par_level: Decimal | None
    below_par: bool
    updated_at: datetime


class StockLevelsPublic(SQLModel):
    data: list[StockLevelPublic]
    count: int


class StockCount(SQLModel, table=True):
    __tablename__ = "stock_counts"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    location_id: uuid.UUID = Field(foreign_key="locations.location_id")
    note: str | None = Field(default=None, max_length=500)
    counted_at: datetime = Field(default_factory=_now)
    created_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")


class StockTransaction(SQLModel, table=True):
    """Append-only ledger. A database trigger blocks UPDATE and DELETE."""

    __tablename__ = "stock_transactions"
    __table_args__ = (
        sa.CheckConstraint(
            "txn_type in ('opening','receive','consume','adjust','transfer_in','transfer_out','waste')",
            name="ck_stock_txn_type",
        ),
        sa.CheckConstraint("qty <> 0", name="ck_stock_txn_nonzero"),
        sa.Index("ix_stock_txn_item_location", "item_id", "location_id", "created_at"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    item_id: uuid.UUID = Field(foreign_key="inventory_items.id")
    location_id: uuid.UUID = Field(foreign_key="locations.location_id")
    qty: Decimal = Field(**QTY)
    balance_after: Decimal = Field(**QTY)
    txn_type: StockTxnType = Field(sa_type=sa.String(20))
    ref_type: str | None = Field(default=None, max_length=30)
    ref_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=_now)
    created_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")


class StockTransactionPublic(SQLModel):
    id: uuid.UUID
    item_id: uuid.UUID
    item_code: str
    item_name: str
    base_unit_code: str
    location_id: uuid.UUID
    location_name: str
    qty: Decimal
    balance_after: Decimal
    txn_type: StockTxnType
    ref_type: str | None
    ref_id: uuid.UUID | None
    note: str | None
    created_at: datetime
    created_by_id: uuid.UUID | None
    created_by_name: str | None


class StockTransactionsPublic(SQLModel):
    data: list[StockTransactionPublic]
    count: int


class StockAdjustmentCreate(SQLModel):
    item_id: uuid.UUID
    location_id: uuid.UUID
    qty: Decimal = Field(**QTY)  # signed, in the item's base unit
    txn_type: StockTxnType = StockTxnType.adjust
    note: str | None = Field(default=None, max_length=500)


class StockCountLine(SQLModel):
    item_id: uuid.UUID
    counted_qty: Decimal = Field(ge=0, **QTY)


class StockCountCreate(SQLModel):
    location_id: uuid.UUID
    note: str | None = Field(default=None, max_length=500)
    lines: list[StockCountLine] = Field(min_length=1)


class StockCountResult(SQLModel):
    stock_count_id: uuid.UUID
    adjusted: int
    unchanged: int


class ParLevelUpdate(SQLModel):
    item_id: uuid.UUID
    location_id: uuid.UUID
    par_level: Decimal | None = Field(default=None, ge=0, **QTY)


class UsageEntry(SQLModel):
    kind: str
    id: uuid.UUID
    label: str


class UsagePublic(SQLModel):
    in_use: bool
    entries: list[UsageEntry]


class PackPreviewEntry(SQLModel):
    supplier_item_id: uuid.UUID
    item_code: str
    item_name: str
    old_pack_qty_base: Decimal
    new_pack_qty_base: Decimal


class AliasResolution(SQLModel):
    text: str
    resolved: bool
    pack_type_code: str | None = None
    inner_count: int | None = None
    inner_qty: Decimal | None = None
    unit_code: str | None = None
    message: str | None = None


# ---------------------------------------------------------------------------
# Phase 2: academic structure (programs, offerings, faculty and director
# assignment, item level rules). See docs/brain/roadmap.md.
# ---------------------------------------------------------------------------


# --- Programs ----------------------------------------------------------------
class ProgramBase(SQLModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)

    _norm_code = field_validator("code", mode="before")(
        lambda v: v.strip().upper() if isinstance(v, str) else v
    )


class ProgramCreate(ProgramBase):
    pass


class ProgramUpdate(SQLModel):
    code: str | None = Field(default=None, min_length=1, max_length=20)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)

    _norm_code = field_validator("code", mode="before")(
        lambda v: v.strip().upper() if isinstance(v, str) else v
    )


class Program(ProgramBase, AuditFields, table=True):
    __tablename__ = "programs"
    __table_args__ = (sa.UniqueConstraint("code", name="uq_programs_code"),)
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)


class PersonRef(SQLModel):
    user_id: uuid.UUID
    full_name: str | None = None
    email: str


class ProgramPublic(ProgramBase, AuditPublic):
    directors: list[PersonRef] = []


class ProgramsPublic(SQLModel):
    data: list[ProgramPublic]
    count: int


class ProgramDirector(AuditFields, table=True):
    """Which Directors run a program. Removing one sets is_active to false."""

    __tablename__ = "program_directors"
    __table_args__ = (
        sa.UniqueConstraint("program_id", "user_id", name="uq_program_directors"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    program_id: uuid.UUID = Field(foreign_key="programs.id", index=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)


class PersonAssign(SQLModel):
    user_id: uuid.UUID


# --- Course offerings ----------------------------------------------------------
class CourseOfferingBase(SQLModel):
    semester_id: uuid.UUID = Field(foreign_key="semesters.semester_id", index=True)
    course_id: uuid.UUID = Field(foreign_key="courses.course_id", index=True)
    location_id: uuid.UUID = Field(foreign_key="locations.location_id")
    student_count: int = Field(default=0, ge=0)
    start_week: int = Field(default=1, ge=1)
    end_week: int = Field(default=1, ge=1)


class CourseOfferingCreate(CourseOfferingBase):
    pass


class CourseOfferingUpdate(SQLModel):
    location_id: uuid.UUID | None = None
    student_count: int | None = Field(default=None, ge=0)
    start_week: int | None = Field(default=None, ge=1)
    end_week: int | None = Field(default=None, ge=1)


class CourseOffering(CourseOfferingBase, AuditFields, table=True):
    __tablename__ = "course_offerings"
    __table_args__ = (
        sa.CheckConstraint("student_count >= 0", name="ck_offerings_students"),
        sa.CheckConstraint(
            "start_week >= 1 AND end_week >= start_week", name="ck_offerings_weeks"
        ),
        sa.Index(
            "uq_offerings_semester_course_location",
            "semester_id",
            "course_id",
            "location_id",
            unique=True,
            postgresql_where=sa.text("is_active"),
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)


class CourseOfferingPublic(CourseOfferingBase, AuditPublic):
    semester_name: str
    course_name: str
    course_level: int | None
    program_id: uuid.UUID | None
    program_name: str | None
    location_name: str
    faculty: list[PersonRef] = []


class CourseOfferingsPublic(SQLModel):
    data: list[CourseOfferingPublic]
    count: int


class OfferingFaculty(AuditFields, table=True):
    """Which faculty teach an offering. Removing one sets is_active to false."""

    __tablename__ = "offering_faculty"
    __table_args__ = (
        sa.UniqueConstraint("offering_id", "user_id", name="uq_offering_faculty"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    offering_id: uuid.UUID = Field(foreign_key="course_offerings.id", index=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)


# --- Item level rules (Cuisine "levels allowed") -------------------------------
class ItemLevelRule(AuditFields, table=True):
    """Course levels that may order an item. No active rows = every level."""

    __tablename__ = "item_level_rules"
    __table_args__ = (
        sa.UniqueConstraint("item_id", "level", name="uq_item_level_rules"),
        sa.CheckConstraint("level BETWEEN 1 AND 5", name="ck_item_level_rules_level"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    item_id: uuid.UUID = Field(foreign_key="inventory_items.id", index=True)
    level: int = Field(ge=1, le=5)


class ItemLevelsUpdate(SQLModel):
    levels: list[int] = Field(default=[])

    @field_validator("levels")
    @classmethod
    def _check_levels(cls, v: list[int]) -> list[int]:
        if any(level < 1 or level > 5 for level in v):
            raise ValueError("Levels must be between 1 and 5")
        return sorted(set(v))


# ---------------------------------------------------------------------------
# Phase 3: recipes. Quantities are per student, in any unit convertible to the
# item's base unit (services/recipes.py converts them). See docs/brain/roadmap.md.
# ---------------------------------------------------------------------------


# --- Recipes -------------------------------------------------------------------
class RecipeBase(SQLModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    program_id: uuid.UUID | None = Field(default=None, foreign_key="programs.id")


class RecipeCreate(RecipeBase):
    pass


class RecipeUpdate(SQLModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    program_id: uuid.UUID | None = None


class Recipe(RecipeBase, AuditFields, table=True):
    __tablename__ = "recipes"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    owner_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    copied_from_id: uuid.UUID | None = Field(default=None, foreign_key="recipes.id")


class RecipePublic(RecipeBase, AuditPublic):
    owner_id: uuid.UUID
    owner: PersonRef | None = None
    program_name: str | None = None
    copied_from_id: uuid.UUID | None = None
    ingredient_count: int = 0
    can_edit: bool = False  # for the current user


class RecipesPublic(SQLModel):
    data: list[RecipePublic]
    count: int


class RecipeCopy(SQLModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    program_id: uuid.UUID | None = None


# --- Recipe ingredients ----------------------------------------------------------
class RecipeIngredientBase(SQLModel):
    item_id: uuid.UUID = Field(foreign_key="inventory_items.id", index=True)
    qty_per_student: Decimal = Field(gt=0, **QTY)
    unit_id: uuid.UUID = Field(foreign_key="units.id")
    note: str | None = Field(default=None, max_length=255)


class RecipeIngredient(RecipeIngredientBase, AuditFields, table=True):
    """One ingredient line. Removing it from the grid sets is_active to false."""

    __tablename__ = "recipe_ingredients"
    __table_args__ = (
        sa.CheckConstraint("qty_per_student > 0", name="ck_recipe_ingredients_qty"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    recipe_id: uuid.UUID = Field(foreign_key="recipes.id", index=True)
    sort_order: int = Field(default=0)


class RecipeIngredientIn(RecipeIngredientBase):
    """A grid row. With `id` it updates that line; without, it adds one."""

    id: uuid.UUID | None = None


class RecipeIngredientsUpdate(SQLModel):
    ingredients: list[RecipeIngredientIn] = Field(default=[], max_length=500)


class RecipeIngredientPublic(RecipeIngredientBase):
    id: uuid.UUID
    sort_order: int
    item_code: str
    item_name: str
    item_is_active: bool
    unit_code: str
    base_unit_code: str
    qty_base_per_student: Decimal | None = None  # None when the unit can't convert


class RecipeDetailPublic(RecipePublic):
    ingredients: list[RecipeIngredientPublic] = []


class RecipeTotalLine(SQLModel):
    item_id: uuid.UUID
    item_code: str
    item_name: str
    item_is_active: bool
    base_unit_code: str
    qty_base_per_student: Decimal
    total_base: Decimal
    # Priority-1 supplier pack, when the item has one (no prices: Faculty see this)
    pack_label: str | None = None
    pack_qty_base: Decimal | None = None
    packs: Decimal | None = None


class RecipeTotalsPublic(SQLModel):
    recipe_id: uuid.UUID
    students: int
    lines: list[RecipeTotalLine]


# --- Course plans (template: course week → recipes) ---------------------------------
class CoursePlanRecipe(AuditFields, table=True):
    """A recipe planned for one week of a course. Week 1 is the offering's start
    week. New order requests are pre-filled from the plan. Removing one sets
    is_active to false."""

    __tablename__ = "course_plan_recipes"
    __table_args__ = (
        sa.CheckConstraint("week_no >= 1", name="ck_course_plan_recipes_week"),
        sa.Index(
            "uq_course_plan_recipes",
            "course_id",
            "week_no",
            "recipe_id",
            unique=True,
            postgresql_where=sa.text("is_active"),
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    course_id: uuid.UUID = Field(foreign_key="courses.course_id", index=True)
    week_no: int = Field(ge=1)
    recipe_id: uuid.UUID = Field(foreign_key="recipes.id", index=True)
    sort_order: int = Field(default=0)


class CoursePlanRecipePublic(SQLModel):
    id: uuid.UUID
    week_no: int
    recipe_id: uuid.UUID
    recipe_name: str
    recipe_is_active: bool
    sort_order: int


class CoursePlanPublic(SQLModel):
    course_id: uuid.UUID
    course_name: str
    level: int | None
    program_id: uuid.UUID | None
    program_name: str | None
    weeks: int  # longest active offering or highest planned week (at least 1)
    can_edit: bool
    recipes: list[CoursePlanRecipePublic]


class CoursePlanWeekIn(SQLModel):
    """The week's recipes in order; replaces what the week had."""

    recipe_ids: list[uuid.UUID] = Field(default=[], max_length=50)


# ---------------------------------------------------------------------------
# Phase 4: faculty order requests, consolidated weekly orders, purchasing and
# receiving. Quantities are in the item's base unit. See docs/brain/roadmap.md.
# ---------------------------------------------------------------------------


class RequestStatus(str, enum.Enum):
    draft = "draft"
    submitted = "submitted"
    returned = "returned"
    consolidated = "consolidated"


class LineSource(str, enum.Enum):
    recipe = "recipe"
    manual = "manual"


class OrderStatus(str, enum.Enum):
    draft = "draft"
    finalized = "finalized"
    purchasing_approved = "purchasing_approved"
    ordered = "ordered"
    received = "received"
    cancelled = "cancelled"


# --- Order requests (one per offering and week) ---------------------------------
class OrderRequest(AuditFields, table=True):
    __tablename__ = "order_requests"
    __table_args__ = (
        sa.CheckConstraint("week_no >= 1", name="ck_order_requests_week"),
        sa.CheckConstraint(
            "status in ('draft','submitted','returned','consolidated')",
            name="ck_order_requests_status",
        ),
        sa.CheckConstraint(
            "(offering_id IS NULL) <> (event_id IS NULL)",
            name="ck_order_requests_owner",
        ),
        sa.Index(
            "uq_order_requests_offering_week",
            "offering_id",
            "week_no",
            unique=True,
            postgresql_where=sa.text("is_active"),
        ),
        sa.Index(
            "uq_order_requests_event",
            "event_id",
            unique=True,
            postgresql_where=sa.text("is_active AND event_id IS NOT NULL"),
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # A request belongs to a course offering or to an event, never both.
    offering_id: uuid.UUID | None = Field(
        default=None, foreign_key="course_offerings.id", index=True
    )
    event_id: uuid.UUID | None = Field(default=None, foreign_key="events.id", index=True)
    week_no: int = Field(ge=1)
    status: RequestStatus = Field(default=RequestStatus.draft, sa_type=sa.String(20))
    submitted_at: datetime | None = None
    submitted_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    return_note: str | None = Field(default=None, max_length=1000)
    order_id: uuid.UUID | None = Field(default=None, foreign_key="orders.id", index=True)
    # Set when the week's use was taken out of stock (Phase 5 consumption).
    consumed_at: datetime | None = None
    consumed_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")


class OrderRequestRecipe(AuditFields, table=True):
    """A recipe chosen on a request. Removing it sets is_active to false."""

    __tablename__ = "order_request_recipes"
    __table_args__ = (
        sa.CheckConstraint("student_count >= 0", name="ck_order_request_recipes_students"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    request_id: uuid.UUID = Field(foreign_key="order_requests.id", index=True)
    recipe_id: uuid.UUID = Field(foreign_key="recipes.id")
    student_count: int = Field(ge=0)


class OrderRequestLine(AuditFields, table=True):
    """Recipe lines are recalculated (old ones deactivated) whenever the request's
    recipes or student counts change; manual lines are entered by hand."""

    __tablename__ = "order_request_lines"
    __table_args__ = (
        sa.CheckConstraint("qty > 0", name="ck_order_request_lines_qty"),
        sa.CheckConstraint(
            "(source = 'recipe') = (request_recipe_id IS NOT NULL)",
            name="ck_order_request_lines_source",
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    request_id: uuid.UUID = Field(foreign_key="order_requests.id", index=True)
    item_id: uuid.UUID = Field(foreign_key="inventory_items.id")
    qty: Decimal = Field(gt=0, **QTY)  # base unit
    source: LineSource = Field(sa_type=sa.String(10))
    request_recipe_id: uuid.UUID | None = Field(
        default=None, foreign_key="order_request_recipes.id"
    )
    note: str | None = Field(default=None, max_length=255)


# --- Orders (one per program, semester and week) -----------------------------------
class Order(AuditFields, table=True):
    __tablename__ = "orders"
    __table_args__ = (
        sa.CheckConstraint("week_no >= 1", name="ck_orders_week"),
        sa.CheckConstraint(
            "status in ('draft','finalized','purchasing_approved','ordered','received','cancelled')",
            name="ck_orders_status",
        ),
        sa.Index(
            "uq_orders_program_semester_week",
            "program_id",
            "semester_id",
            "week_no",
            unique=True,
            postgresql_where=sa.text("status <> 'cancelled'"),
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    program_id: uuid.UUID = Field(foreign_key="programs.id", index=True)
    semester_id: uuid.UUID = Field(foreign_key="semesters.semester_id", index=True)
    week_no: int = Field(ge=1)
    status: OrderStatus = Field(default=OrderStatus.draft, sa_type=sa.String(20))
    consolidated_at: datetime | None = None
    consolidated_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    finalized_at: datetime | None = None
    finalized_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    approved_at: datetime | None = None
    approved_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    ordered_at: datetime | None = None
    ordered_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    received_at: datetime | None = None
    received_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    note: str | None = Field(default=None, max_length=1000)


class OrderLine(AuditFields, table=True):
    """One item at one location. Pack contents, label and price are copied here,
    so later master-data changes never alter the order."""

    __tablename__ = "order_lines"
    __table_args__ = (
        sa.CheckConstraint(
            "requested_qty >= 0 AND on_hand_used >= 0 AND net_qty >= 0",
            name="ck_order_lines_qty",
        ),
        sa.CheckConstraint(
            "calculated_packs >= 0 AND packs >= 0 AND received_packs >= 0",
            name="ck_order_lines_packs",
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    order_id: uuid.UUID = Field(foreign_key="orders.id", index=True)
    item_id: uuid.UUID = Field(foreign_key="inventory_items.id")
    location_id: uuid.UUID = Field(foreign_key="locations.location_id")
    requested_qty: Decimal = Field(**QTY)
    on_hand_used: Decimal = Field(default=Decimal(0), **QTY)
    net_qty: Decimal = Field(**QTY)
    supplier_item_id: uuid.UUID | None = Field(
        default=None, foreign_key="supplier_items.id"
    )
    pack_qty_base: Decimal | None = Field(default=None, **QTY)
    pack_label: str | None = Field(default=None, max_length=100)
    calculated_packs: Decimal = Field(default=Decimal(0), **QTY)
    packs: Decimal = Field(default=Decimal(0), **QTY)  # after adjustment
    unit_price_snapshot: Decimal | None = Field(default=None, **MONEY)
    manual_adjustment: bool = Field(default=False)
    note: str | None = Field(default=None, max_length=500)
    received_packs: Decimal = Field(default=Decimal(0), **QTY)
    purchase_order_id: uuid.UUID | None = Field(
        default=None, foreign_key="purchase_orders.id", index=True
    )


class OrderLineSource(SQLModel, table=True):
    """Which request lines make up an order line (traceability)."""

    __tablename__ = "order_line_sources"
    __table_args__ = (
        sa.UniqueConstraint(
            "order_line_id", "request_line_id", name="uq_order_line_sources"
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    order_line_id: uuid.UUID = Field(foreign_key="order_lines.id", index=True)
    request_line_id: uuid.UUID = Field(foreign_key="order_request_lines.id")


class OrderLineAdjustment(SQLModel, table=True):
    """Append-only record of every manual change to an order line's packs."""

    __tablename__ = "order_line_adjustments"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    order_line_id: uuid.UUID = Field(foreign_key="order_lines.id", index=True)
    old_packs: Decimal = Field(**QTY)
    new_packs: Decimal = Field(**QTY)
    note: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=_now)
    created_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")


# --- API schemas: requests ----------------------------------------------------------
class OrderRequestOpen(SQLModel):
    offering_id: uuid.UUID
    week_no: int = Field(ge=1)


class RequestRecipeIn(SQLModel):
    recipe_id: uuid.UUID
    student_count: int | None = Field(default=None, ge=0, le=10000)  # None: offering's count


class RequestRecipeUpdate(SQLModel):
    student_count: int = Field(ge=0, le=10000)


class ManualLineIn(SQLModel):
    item_id: uuid.UUID
    qty: Decimal = Field(gt=0, **QTY)
    unit_id: uuid.UUID
    note: str | None = Field(default=None, max_length=255)


class ReturnNote(SQLModel):
    note: str = Field(min_length=1, max_length=1000)


class RequestRecipePublic(SQLModel):
    id: uuid.UUID
    recipe_id: uuid.UUID
    recipe_name: str
    recipe_is_active: bool
    student_count: int


class RequestLinePublic(SQLModel):
    id: uuid.UUID
    item_id: uuid.UUID
    qty: Decimal
    source: LineSource
    request_recipe_id: uuid.UUID | None = None
    note: str | None = None


class RequestItemTotal(SQLModel):
    """All of a request's lines for one item, merged."""

    item_id: uuid.UUID
    item_code: str
    item_name: str
    base_unit_code: str
    qty: Decimal
    lines: list[RequestLinePublic]


class OrderRequestPublic(SQLModel):
    id: uuid.UUID
    offering_id: uuid.UUID | None = None
    event_id: uuid.UUID | None = None  # set for an event's request
    week_no: int
    status: RequestStatus
    is_active: bool
    course_name: str  # the event's name for an event request
    course_level: int | None
    program_id: uuid.UUID | None
    program_name: str | None
    semester_id: uuid.UUID
    semester_name: str
    location_id: uuid.UUID
    location_name: str
    offering_students: int  # the event's portions for an event request
    created_at: datetime
    created_by: PersonRef | None = None
    submitted_at: datetime | None = None
    submitted_by: PersonRef | None = None
    return_note: str | None = None
    order_id: uuid.UUID | None = None
    line_count: int = 0
    can_edit: bool = False


class OrderRequestDetail(OrderRequestPublic):
    recipes: list[RequestRecipePublic] = []
    items: list[RequestItemTotal] = []
    course_week: int = 1  # week of the course (1 = the offering's start week)
    plan_recipe_ids: list[uuid.UUID] = []  # the course plan's recipes for this week


class OrderRequestsPublic(SQLModel):
    data: list[OrderRequestPublic]
    count: int


# --- API schemas: board and orders ----------------------------------------------------
class ConsolidateIn(SQLModel):
    program_id: uuid.UUID
    semester_id: uuid.UUID
    week_no: int = Field(ge=1)


class OrderPublic(SQLModel):
    id: uuid.UUID
    program_id: uuid.UUID
    program_name: str
    semester_id: uuid.UUID
    semester_name: str
    week_no: int
    status: OrderStatus
    note: str | None = None
    created_at: datetime
    consolidated_at: datetime | None = None
    consolidated_by: PersonRef | None = None
    finalized_at: datetime | None = None
    approved_at: datetime | None = None
    ordered_at: datetime | None = None
    received_at: datetime | None = None
    line_count: int = 0
    request_count: int = 0
    total_cost: Decimal | None = None  # None for users who can't see prices


class OrdersPublic(SQLModel):
    data: list[OrderPublic]
    count: int


class BoardRow(SQLModel):
    offering_id: uuid.UUID
    course_name: str
    course_level: int | None
    location_name: str
    student_count: int
    faculty: list[PersonRef] = []
    request: OrderRequestPublic | None = None


class FromPlansResult(SQLModel):
    """What "Order from course plans" did for each course running that week."""

    created: list[str] = []  # requests created from the plan and submitted
    already: list[str] = []  # already submitted or consolidated: left alone
    drafts_left: list[str] = []  # draft or returned request exists: left alone
    no_plan: list[str] = []  # nothing planned for that course week
    errors: list[str] = []  # plan couldn't be calculated (request not created)


class EventBoardRow(SQLModel):
    event_id: uuid.UUID
    name: str
    event_type: str
    event_date: date
    location_name: str
    portions: int
    status: str
    request: OrderRequestPublic | None = None


class OrderBoard(SQLModel):
    program_id: uuid.UUID
    semester_id: uuid.UUID
    week_no: int
    rows: list[BoardRow]
    events: list[EventBoardRow] = []
    order: OrderPublic | None = None


class OrderLinePublic(SQLModel):
    id: uuid.UUID
    item_id: uuid.UUID
    item_code: str
    item_name: str
    section: str | None
    base_unit_code: str
    location_id: uuid.UUID
    location_name: str
    requested_qty: Decimal
    on_hand_used: Decimal
    net_qty: Decimal
    supplier_item_id: uuid.UUID | None
    supplier_name: str | None
    supplier_sku: str | None
    pack_label: str | None
    pack_qty_base: Decimal | None
    calculated_packs: Decimal
    packs: Decimal
    manual_adjustment: bool
    note: str | None
    received_packs: Decimal
    unit_price: Decimal | None = None  # hidden without price access
    line_cost: Decimal | None = None
    events: list[str] = []  # names of the events whose requests are in this line


class OrderDetail(OrderPublic):
    lines: list[OrderLinePublic] = []
    requests: list[OrderRequestPublic] = []


class LineAdjustIn(SQLModel):
    packs: Decimal = Field(ge=0, **QTY)
    note: str = Field(min_length=1, max_length=500)


class ReceiveLineIn(SQLModel):
    line_id: uuid.UUID
    packs: Decimal = Field(gt=0, **QTY)  # received in this delivery


class ReceiveIn(SQLModel):
    lines: list[ReceiveLineIn] = Field(default=[], max_length=2000)
    complete: bool = False
    note: str | None = Field(default=None, max_length=500)


class OrderNoteIn(SQLModel):
    note: str | None = Field(default=None, max_length=1000)


# --- Events (ad-hoc events ordered with their program's weekly order) --------------------
# docs/brain/plans/event-orders.md. Recipe quantities are read per portion.
class EventType(str, enum.Enum):
    open_house = "open_house"
    graduation = "graduation"
    catering = "catering"
    competition = "competition"
    demo = "demo"
    other = "other"


class EventStatus(str, enum.Enum):
    planned = "planned"  # no request yet, or a draft / returned one
    requested = "requested"  # request submitted or on the week's order
    done = "done"  # request consumed
    cancelled = "cancelled"


class EventBase(SQLModel):
    name: str = Field(min_length=1, max_length=255)
    event_type: EventType = Field(default=EventType.other, sa_type=sa.String(20))
    program_id: uuid.UUID = Field(foreign_key="programs.id", index=True)
    location_id: uuid.UUID = Field(foreign_key="locations.location_id")
    event_date: date
    portions: int = Field(default=0, ge=0, le=100000)
    budget: Decimal | None = Field(default=None, ge=0, **MONEY)
    contact: str | None = Field(default=None, max_length=255)
    note: str | None = Field(default=None, max_length=1000)


class EventCreate(EventBase):
    need_by_date: date | None = None  # default: the event date


class EventUpdate(SQLModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    event_type: EventType | None = None
    program_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    event_date: date | None = None
    need_by_date: date | None = None
    portions: int | None = Field(default=None, ge=0, le=100000)
    budget: Decimal | None = Field(default=None, ge=0, **MONEY)
    contact: str | None = Field(default=None, max_length=255)
    note: str | None = Field(default=None, max_length=1000)


class Event(EventBase, AuditFields, table=True):
    """The order week is the semester week holding need_by_date."""

    __tablename__ = "events"
    __table_args__ = (
        sa.CheckConstraint("need_by_date <= event_date", name="ck_events_dates"),
        sa.CheckConstraint("portions >= 0", name="ck_events_portions"),
        sa.CheckConstraint("week_no >= 1", name="ck_events_week"),
        sa.CheckConstraint("budget IS NULL OR budget >= 0", name="ck_events_budget"),
        sa.CheckConstraint(
            "status in ('planned','requested','done','cancelled')",
            name="ck_events_status",
        ),
        sa.CheckConstraint(
            "event_type in ('open_house','graduation','catering','competition','demo','other')",
            name="ck_events_type",
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    need_by_date: date
    semester_id: uuid.UUID = Field(foreign_key="semesters.semester_id", index=True)
    week_no: int = Field(ge=1)
    status: EventStatus = Field(default=EventStatus.planned, sa_type=sa.String(20))


class EventStaff(AuditFields, table=True):
    """Faculty who may edit the event's request. Removing one sets is_active to false."""

    __tablename__ = "event_staff"
    __table_args__ = (
        sa.UniqueConstraint("event_id", "user_id", name="uq_event_staff"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    event_id: uuid.UUID = Field(foreign_key="events.id", index=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)


class EventStaffIn(SQLModel):
    user_ids: list[uuid.UUID] = Field(default=[], max_length=50)


class EventPublic(EventBase, AuditPublic):
    need_by_date: date
    semester_id: uuid.UUID
    semester_name: str
    week_no: int
    week_ends: date
    status: EventStatus
    program_name: str
    location_name: str
    staff: list[PersonRef] = []
    request_id: uuid.UUID | None = None
    request_status: RequestStatus | None = None
    order_id: uuid.UUID | None = None
    order_status: OrderStatus | None = None
    cost: Decimal | None = None  # estimated or actual; None without price access
    can_manage: bool = False  # edit, cancel, assign staff
    can_request: bool = False  # edit the event's request


class EventsPublic(SQLModel):
    data: list[EventPublic]
    count: int


class EventCostLine(SQLModel):
    item_id: uuid.UUID
    item_code: str
    item_name: str
    base_unit_code: str
    qty: Decimal  # what the event asked for, base unit
    cost: Decimal | None = None  # None: no supplier or no price


class EventCost(SQLModel):
    """Estimated (today's prices) until the request is on an order, then actual:
    the event's share of each order line (split by requested quantity) × frozen price."""

    event_id: uuid.UUID
    kind: str  # estimated | actual | none
    total: Decimal
    unpriced_lines: int
    portions: int
    per_portion: Decimal | None = None
    budget: Decimal | None = None
    over_budget: bool = False
    lines: list[EventCostLine] = []


# --- Phase 5: purchase orders -----------------------------------------------------------
class PurchaseOrderStatus(str, enum.Enum):
    draft = "draft"
    sent = "sent"
    cancelled = "cancelled"


class PurchaseOrder(AuditFields, table=True):
    """One supplier's share of the approved orders of a semester week. Its lines are
    the order lines pointing to it (order_lines.purchase_order_id)."""

    __tablename__ = "purchase_orders"
    __table_args__ = (
        sa.CheckConstraint("week_no >= 1", name="ck_purchase_orders_week"),
        sa.CheckConstraint(
            "status in ('draft','sent','cancelled')", name="ck_purchase_orders_status"
        ),
        sa.Index(
            "uq_purchase_orders_draft_supplier_week",
            "supplier_id",
            "semester_id",
            "week_no",
            unique=True,
            postgresql_where=sa.text("status = 'draft'"),
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    number: int | None = Field(
        default=None,
        sa_column=sa.Column(
            sa.Integer, sa.Identity(start=1001), unique=True, nullable=False
        ),
    )
    supplier_id: uuid.UUID = Field(foreign_key="suppliers.supplier_id", index=True)
    semester_id: uuid.UUID = Field(foreign_key="semesters.semester_id", index=True)
    week_no: int = Field(ge=1)
    status: PurchaseOrderStatus = Field(
        default=PurchaseOrderStatus.draft, sa_type=sa.String(20)
    )
    expected_date: date | None = None
    sent_at: datetime | None = None
    sent_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    note: str | None = Field(default=None, max_length=1000)


class PurchaseOrderGenerateIn(SQLModel):
    semester_id: uuid.UUID
    week_no: int = Field(ge=1)


class PurchaseOrderUpdate(SQLModel):
    expected_date: date | None = None
    note: str | None = Field(default=None, max_length=1000)


class PurchaseOrderLinePublic(SQLModel):
    order_line_id: uuid.UUID
    order_id: uuid.UUID
    program_name: str
    item_code: str
    item_name: str
    location_name: str
    supplier_sku: str | None
    pack_label: str | None
    packs: Decimal
    received_packs: Decimal
    unit_price: Decimal | None
    line_cost: Decimal | None


class PurchaseOrderPublic(SQLModel):
    id: uuid.UUID
    number: int
    supplier_id: uuid.UUID
    supplier_name: str
    supplier_code: str | None
    semester_id: uuid.UUID
    semester_name: str
    week_no: int
    status: PurchaseOrderStatus
    expected_date: date | None
    sent_at: datetime | None
    note: str | None
    created_at: datetime
    line_count: int
    total_cost: Decimal
    fully_received: bool


class PurchaseOrderDetail(PurchaseOrderPublic):
    lines: list[PurchaseOrderLinePublic] = []
    supplier_email: str | None = None
    supplier_phone: str | None = None
    supplier_contact: str | None = None


class PurchaseOrdersPublic(SQLModel):
    data: list[PurchaseOrderPublic]
    count: int


class PurchaseOrderGenerateResult(SQLModel):
    purchase_orders: list[PurchaseOrderPublic]
    lines_assigned: int
    lines_without_supplier: int


# --- Phase 5: consumption -------------------------------------------------------------------
class ConsumptionRow(SQLModel):
    request_id: uuid.UUID
    event_id: uuid.UUID | None = None  # set for an event; course_name is its name
    program_name: str
    course_name: str
    course_level: int | None
    location_name: str
    semester_name: str
    week_no: int
    week_ends: date  # for an event: the event date
    order_status: OrderStatus | None
    state: str  # waiting_delivery | due | upcoming | consumed
    consumed_at: datetime | None = None
    required_lines: int = 0
    shortfall_lines: int = 0


class ConsumptionList(SQLModel):
    data: list[ConsumptionRow]
    count: int


class ConsumptionResult(SQLModel):
    requests_consumed: int
    transactions: int
    shortfall_lines: int


# --- Phase 5: transfers between locations -----------------------------------------------
class StockTransfer(AuditFields, table=True):
    __tablename__ = "stock_transfers"
    __table_args__ = (
        sa.CheckConstraint(
            "from_location_id <> to_location_id", name="ck_stock_transfers_locations"
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    from_location_id: uuid.UUID = Field(foreign_key="locations.location_id")
    to_location_id: uuid.UUID = Field(foreign_key="locations.location_id")
    note: str | None = Field(default=None, max_length=500)


class StockTransferLine(SQLModel, table=True):
    __tablename__ = "stock_transfer_lines"
    __table_args__ = (
        sa.CheckConstraint("qty > 0", name="ck_stock_transfer_lines_qty"),
        sa.UniqueConstraint("transfer_id", "item_id", name="uq_stock_transfer_lines"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    transfer_id: uuid.UUID = Field(foreign_key="stock_transfers.id", index=True)
    item_id: uuid.UUID = Field(foreign_key="inventory_items.id")
    qty: Decimal = Field(gt=0, **QTY)  # base unit


class StockTransferLineIn(SQLModel):
    item_id: uuid.UUID
    qty: Decimal = Field(gt=0, **QTY)


class StockTransferIn(SQLModel):
    from_location_id: uuid.UUID
    to_location_id: uuid.UUID
    note: str | None = Field(default=None, max_length=500)
    lines: list[StockTransferLineIn] = Field(min_length=1, max_length=500)


class StockTransferLinePublic(SQLModel):
    item_id: uuid.UUID
    item_code: str
    item_name: str
    base_unit_code: str
    qty: Decimal


class StockTransferPublic(SQLModel):
    id: uuid.UUID
    from_location_name: str
    to_location_name: str
    note: str | None
    created_at: datetime
    created_by: PersonRef | None = None
    lines: list[StockTransferLinePublic] = []


class StockTransfersPublic(SQLModel):
    data: list[StockTransferPublic]
    count: int


# --- Phase 5: dashboard ---------------------------------------------------------------------
class CostRow(SQLModel):
    """Order cost for one week, program, course level and location (packs × price;
    a line shared by several levels is split by requested quantity)."""

    week_no: int
    program_id: uuid.UUID
    program_name: str
    level: int | None
    is_event: bool = False  # event requests are their own series (level None)
    location_name: str
    cost: Decimal


class CostReport(SQLModel):
    semester_id: uuid.UUID
    rows: list[CostRow]
    total: Decimal


class PriceChange(SQLModel):
    supplier_item_id: uuid.UUID
    item_code: str
    item_name: str
    supplier_name: str
    pack_label: str | None
    old_price: Decimal
    new_price: Decimal
    change_pct: Decimal
    effective_from: date


# --- Reports ---------------------------------------------------------------------------
class ProgramReportRow(SQLModel):
    """One item across the chosen weeks: quantities in the item's base unit, packs
    ordered and cost at the price frozen on each order."""

    item_id: uuid.UUID
    item_code: str
    item_name: str
    subcategory_name: str | None
    unit: str
    requested_qty: Decimal
    on_hand_used: Decimal
    net_qty: Decimal
    packs: Decimal
    pack_label: str | None  # None when the weeks used different packs
    supplier_name: str | None  # "Several" when the weeks used different suppliers
    unit_price: Decimal | None  # average price per pack
    cost: Decimal | None  # None when no line has a price
    unpriced_packs: Decimal  # packs with no supplier price (not in cost)
    weeks: list[int]


class ProgramReportCategory(SQLModel):
    name: str
    rows: list[ProgramReportRow]
    cost: Decimal


class ProgramReportOrder(SQLModel):
    order_id: uuid.UUID
    week_no: int
    status: str


class ProgramReport(SQLModel):
    program_id: uuid.UUID
    program_name: str
    semester_id: uuid.UUID
    semester_name: str
    week_from: int
    week_to: int
    orders: list[ProgramReportOrder]
    categories: list[ProgramReportCategory]
    total: Decimal
    item_count: int


class DistributionRow(SQLModel):
    """One item for one level (or event) at a location, in the item's base unit."""

    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit: str
    needed: Decimal
    from_stock: Decimal
    from_delivery: Decimal
    short: Decimal
    status: str  # complete | short | not_received


class DistributionCourse(SQLModel):
    name: str
    program_name: str
    count: int  # students, or portions for an event


class DistributionGroup(SQLModel):
    """One course level (level None = course without a level) or one event."""

    label: str
    level: int | None
    is_event: bool
    courses: list[DistributionCourse]
    rows: list[DistributionRow]


class DistributionLeftover(SQLModel):
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit: str
    qty: Decimal


class DistributionLocation(SQLModel):
    location_id: uuid.UUID
    location_name: str
    groups: list[DistributionGroup]
    leftovers: list[DistributionLeftover]  # delivered beyond what was needed


class DistributionOrder(SQLModel):
    order_id: uuid.UUID
    program_name: str
    status: str


class DistributionReport(SQLModel):
    semester_id: uuid.UUID
    semester_name: str
    week_no: int
    purchase_order_id: uuid.UUID | None
    purchase_order_number: int | None
    supplier_name: str | None
    partial: bool  # a delivery is still open: packs missing on an order not closed
    orders: list[DistributionOrder]
    locations: list[DistributionLocation]


# --- Monthly stock audit -----------------------------------------------------------------
class StockAuditStatus(str, enum.Enum):
    draft = "draft"
    counting = "counting"
    submitted = "submitted"
    posted = "posted"
    cancelled = "cancelled"


class StockAuditReason(str, enum.Enum):
    count_error = "count_error"
    waste_spoilage = "waste_spoilage"
    unrecorded_use = "unrecorded_use"
    receiving_error = "receiving_error"
    transfer_error = "transfer_error"
    unexplained = "unexplained"


class StockAudit(AuditFields, table=True):
    """One count of one location for one month. draft → counting (expected stock
    snapshot) → submitted → posted (adjust transactions); or cancelled."""

    __tablename__ = "stock_audits"
    __table_args__ = (
        sa.CheckConstraint(
            "status in ('draft','counting','submitted','posted','cancelled')",
            name="ck_stock_audits_status",
        ),
        sa.CheckConstraint("extract(day from period) = 1", name="ck_stock_audits_period"),
        sa.Index(
            "uq_stock_audits_location_period",
            "location_id",
            "period",
            unique=True,
            postgresql_where=sa.text("status <> 'cancelled'"),
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    location_id: uuid.UUID = Field(foreign_key="locations.location_id", index=True)
    period: date  # first day of the month
    status: StockAuditStatus = Field(default=StockAuditStatus.draft, sa_type=sa.String(20))
    blind: bool = Field(default=False)
    note: str | None = Field(default=None, max_length=1000)
    review_note: str | None = Field(default=None, max_length=1000)
    started_at: datetime | None = None
    started_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    submitted_at: datetime | None = None
    submitted_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    posted_at: datetime | None = None
    posted_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")


class StockAuditLine(SQLModel, table=True):
    __tablename__ = "stock_audit_lines"
    __table_args__ = (
        sa.UniqueConstraint("audit_id", "item_id", name="uq_stock_audit_lines_item"),
        sa.CheckConstraint(
            "counted_qty IS NULL OR counted_qty >= 0", name="ck_stock_audit_lines_counted"
        ),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    audit_id: uuid.UUID = Field(foreign_key="stock_audits.id", index=True)
    item_id: uuid.UUID = Field(foreign_key="inventory_items.id")
    expected_qty: Decimal = Field(**QTY)  # on hand when counting started (or the item was added)
    counted_qty: Decimal | None = Field(default=None, **QTY)
    skipped: bool = Field(default=False)  # deliberately not counted: no adjustment
    unit_cost: Decimal | None = Field(default=None, **QTY)  # per base unit, at the snapshot
    reason_code: StockAuditReason | None = Field(default=None, sa_type=sa.String(30))
    note: str | None = Field(default=None, max_length=500)
    added_by_hand: bool = Field(default=False)
    counted_at: datetime | None = None
    counted_by_id: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    posted_qty: Decimal | None = Field(default=None, **QTY)
    adjust_txn_id: uuid.UUID | None = Field(default=None, foreign_key="stock_transactions.id")
    created_at: datetime = Field(default_factory=_now)


class StockAuditCreate(SQLModel):
    location_id: uuid.UUID
    period: date  # any day of the month
    blind: bool = False
    note: str | None = Field(default=None, max_length=1000)


class StockAuditLineIn(SQLModel):
    item_id: uuid.UUID
    counted_qty: Decimal | None = Field(default=None, ge=0, **QTY)
    skipped: bool = False
    reason_code: StockAuditReason | None = None
    note: str | None = Field(default=None, max_length=500)


class StockAuditLinesIn(SQLModel):
    lines: list[StockAuditLineIn] = Field(min_length=1, max_length=2000)


class StockAuditAddItem(SQLModel):
    item_id: uuid.UUID


class StockAuditReview(SQLModel):
    note: str | None = Field(default=None, max_length=1000)


class StockAuditLinePublic(SQLModel):
    id: uuid.UUID
    item_id: uuid.UUID
    item_code: str
    item_name: str
    category_name: str
    unit: str
    expected_qty: Decimal | None  # None while hidden (blind count)
    counted_qty: Decimal | None
    skipped: bool
    variance: Decimal | None
    variance_pct: Decimal | None
    unit_cost: Decimal | None
    value: Decimal | None
    needs_reason: bool
    reason_code: StockAuditReason | None
    note: str | None
    added_by_hand: bool
    counted_by_name: str | None
    posted_qty: Decimal | None


class StockAuditPublic(SQLModel):
    id: uuid.UUID
    location_id: uuid.UUID
    location_name: str
    period: date
    status: StockAuditStatus
    blind: bool
    note: str | None
    review_note: str | None
    lines_total: int
    lines_done: int  # counted or skipped
    gains_value: Decimal | None  # None while hidden
    losses_value: Decimal | None
    net_value: Decimal | None
    overdue: bool
    created_at: datetime
    started_at: datetime | None
    started_by_name: str | None
    submitted_at: datetime | None
    submitted_by_id: uuid.UUID | None
    submitted_by_name: str | None
    posted_at: datetime | None
    posted_by_name: str | None
    can_count: bool
    can_approve: bool
    expected_hidden: bool


class StockAuditsPublic(SQLModel):
    data: list[StockAuditPublic]
    count: int


class StockAuditDetail(StockAuditPublic):
    lines: list[StockAuditLinePublic]
    variance_pct_limit: int
    variance_value_limit: int


class StockAuditDue(SQLModel):
    location_id: uuid.UUID
    location_name: str
    period: date
    audit_id: uuid.UUID | None
    status: StockAuditStatus | None
    overdue: bool

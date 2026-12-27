"""Personal-account registration and plan-role configuration (二开)."""

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PersonalAccountConf(BaseModel):
    """Personal registration layered on the existing tenant and role policy.

    Disabled by default so standard deployments keep the original registration
    path. When enabled, the personal tenant, department, plan roles (menus),
    same-name plan groups and GROUP credit rules must already exist; registration
    fails closed instead of creating or falling back to the default tenant.
    """

    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(default=False, description="Enable personal-tenant registration and plan roles")
    tenant_code: str = Field(default="personal", description="Tenant code owning personal accounts")
    default_department_code: str = Field(
        default="personal-users", description="Department new personal accounts join as their primary department"
    )
    default_plan_role_name: str = Field(default="personal-free", description="Plan role assigned at registration")
    plan_role_names: list[str] = Field(
        default_factory=lambda: ["personal-free", "personal-pro", "personal-ultra"],
        description="Tenant role names counted as personal plan roles",
    )

    @field_validator("tenant_code", "default_department_code", "default_plan_role_name")
    @classmethod
    def validate_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Personal account identifiers must not be blank")
        return stripped

    @field_validator("plan_role_names")
    @classmethod
    def validate_plan_role_names(cls, value: list[str]) -> list[str]:
        names = [name.strip() for name in value]
        if not names or any(not name for name in names):
            raise ValueError("Personal plan role names must not be empty")
        if len(set(names)) != len(names):
            raise ValueError("Personal plan role names must be unique")
        return names

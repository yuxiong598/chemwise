from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.laboratory import LaboratoryRole
from app.models.user import UserRole
from app.schemas.face import FaceImage
from app.schemas.user import PasswordReset


class LaboratoryAccountUpdate(PasswordReset):
    username: Annotated[str, StringConstraints(strip_whitespace=True)] = Field(min_length=1, max_length=50)


class LaboratoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)
    account: LaboratoryAccountUpdate | None = None


class LaboratoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class LaboratoryListItem(LaboratoryOut):
    account_username: str | None
    account_enabled: bool | None


class LaboratoryAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    username: str
    enabled: bool


class LaboratoryAccountStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class LaboratoryMemberConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    image_base64: FaceImage | None = None


class LaboratoryMemberRole(LaboratoryMemberConfirmation):
    role: LaboratoryRole


class LaboratoryMemberCandidate(BaseModel):
    user_id: int
    username: str
    real_name: str
    user_no: str | None
    account_role: UserRole


class LaboratoryMemberOut(LaboratoryMemberCandidate):
    role: LaboratoryRole
    face_registered: bool
    has_pending_loans: bool

from typing import Literal
from pydantic import BaseModel

UserRole = Literal["admin", "agent", "staff"]


class LoginRequest(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    email: str
    role: UserRole


class LoginResponse(BaseModel):
    accessToken: str
    user: UserOut
"""天平串口参数；商家协议为 8N1，默认沿用旧程序 9600/R CRLF。"""
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class BalanceConnect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    port: str = Field(min_length=1, max_length=80)
    baudrate: Literal[1200, 2400, 4800, 9600] = 9600
    mode: Literal["command", "continuous"] = "command"
    command_ending: Literal["crlf", "cr", "none"] = "crlf"
    protocol: Literal["ascii", "a7_reverse"] = "ascii"
    default_unit: Literal["g", "kg", "mg"] = "kg"
    allow_net_as_gross: bool = False
    windows_compat: bool = True


class BalanceSession(BaseModel):
    connection_id: UUID


class BalanceSettings(BalanceConnect):
    port: str = Field(default="COM3", min_length=1, max_length=80)
    enabled: bool = True

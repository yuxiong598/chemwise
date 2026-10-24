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


class AgentPort(BaseModel):
    model_config = ConfigDict(extra='forbid')
    port: str = Field(min_length=1, max_length=80)
    description: str = Field(max_length=200)


class AgentReading(BaseModel):
    model_config = ConfigDict(extra='ignore', allow_inf_nan=False)
    connected: bool
    sequence: int = Field(ge=0, le=2147483647)
    weight_g: float | None = Field(default=None, ge=-999999.9999, le=999999.9999)
    stable: bool = False
    fresh: bool = False
    usable: bool = False
    kind: Literal['gross', 'net', 'unknown'] = 'unknown'
    raw_line: str = Field(default='', max_length=200)
    error: str = Field(default='', max_length=255)
    age_seconds: float | None = Field(default=None, ge=0, le=86400)
    compatibility_used: bool = False


class AgentPoll(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ports: list[AgentPort] = Field(max_length=64)
    ack: UUID | None = None
    session_id: UUID | None = None
    reading: AgentReading | None = None
    error: str = Field(default='', max_length=255)

"""The jobs a delivery worker runs one at a time, in order (AD-5). Shared, as both systems' workers take the same
jobs."""

from dataclasses import dataclass


@dataclass(frozen=True)
class DeliverJob:
    job_number: int
    window: object
    text: str


@dataclass(frozen=True)
class EraseJob:
    job_number: int
    window: object
    character_count: int


@dataclass(frozen=True)
class EnterJob:
    job_number: int
    window: object


@dataclass(frozen=True)
class CopyJob:
    text: str


type DeliveryJob = DeliverJob | EraseJob | EnterJob | CopyJob

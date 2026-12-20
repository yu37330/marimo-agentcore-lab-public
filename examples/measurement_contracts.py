"""測定種別ごとに粒度と単位を固定する合成データ契約。"""
from datetime import date
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Equipment=Annotated[str,StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,24}$")]
SampleId=Annotated[str,StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Count=Annotated[int,Field(strict=True,ge=0,le=1_000_000)]
Positive=Annotated[float,Field(strict=True,gt=0,le=1e6,allow_inf_nan=False)]
Nonnegative=Annotated[float,Field(strict=True,ge=0,le=1e6,allow_inf_nan=False)]
Temperature=Annotated[float,Field(strict=True,ge=-100,le=1000,allow_inf_nan=False)]

class StrictRecord(BaseModel):
    model_config=ConfigDict(extra="forbid")

class Quality(StrictRecord):
    day: date
    equipment: Equipment
    inspected: Count
    defective: Count

    @model_validator(mode="after")
    def check_counts(self):
        if self.defective>self.inspected:
            raise ValueError("defective exceeds inspected")
        return self

class Cycle(StrictRecord):
    day: date
    equipment: Equipment
    sample_id: SampleId
    duration_s: Positive

class Sensor(StrictRecord):
    day: date
    equipment: Equipment
    sample_id: SampleId
    temperature_c: Temperature | None
    vibration_mm_s: Nonnegative | None
    current_a: Nonnegative | None

class MeasurementBundle(StrictRecord):
    schema_version: Literal["factory-measurements-v1"]="factory-measurements-v1"
    synthetic_only: Literal[True]=True
    as_of: date
    equipment: Annotated[list[Equipment],Field(min_length=1,max_length=32)]
    quality: Annotated[list[Quality],Field(max_length=10000)]=Field(default_factory=list)
    cycles: Annotated[list[Cycle],Field(max_length=20000)]=Field(default_factory=list)
    sensors: Annotated[list[Sensor],Field(max_length=20000)]=Field(default_factory=list)

    @model_validator(mode="after")
    def check_keys(self):
        if len(set(self.equipment))!=len(self.equipment):
            raise ValueError("Duplicate equipment")
        for kind,rows in (("quality",self.quality),("cycles",self.cycles),("sensors",self.sensors)):
            seen=set()
            for r in rows:
                if r.day>self.as_of or r.equipment not in self.equipment:
                    raise ValueError("Future or unknown equipment observation")
                key=(r.day,r.equipment,getattr(r,"sample_id",None))
                if key in seen:
                    raise ValueError(f"Duplicate {kind} observation")
                seen.add(key)
        return self

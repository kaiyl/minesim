from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

Confidence = Literal["high", "medium", "low"]


class Param(BaseModel):
    # Every number carries where it came from, so the UI can show provenance.
    model_config = ConfigDict(extra="forbid")

    value: float
    unit: str
    source: str
    confidence: Confidence
    range: tuple[float, float] | None = None
    note: str | None = None


class Stage(BaseModel):
    # Who owns the stage and which systems hold its data: the people to talk to and where the numbers live.
    model_config = ConfigDict(extra="forbid")

    label: str
    owner: str
    owner_kpi: str
    data_systems: list[str]


class MineInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    type: str
    method: str
    description: str


class Time(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheduled_hours: Param
    shift_change_hours: Param
    blast_clearance_hours: Param
    meal_break_hours: Param


class Ore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    in_situ_grade: Param


class Development(Stage):
    rate_m_per_day: Param
    required_m_per_kt_ore: Param
    waste_t_per_m: Param
    waste_to_surface_fraction: Param


class Stoping(Stage):
    active_stopes: Param
    stope_tonnes: Param
    drill_blast_days: Param
    muck_days: Param
    backfill_days: Param
    cure_days: Param
    dilution: Param
    dilution_grade: Param


class Loading(Stage):
    loader_count: Param
    bucket_rated_t: Param
    bucket_fill: Param
    cycle_min: Param
    availability: Param
    operating_efficiency: Param


class Hauling(Stage):
    truck_count: Param
    payload_rated_t: Param
    payload_fill: Param
    cycle_min: Param
    availability: Param
    operating_efficiency: Param


class Hoisting(Stage):
    rated_tph: Param
    availability: Param


class Milling(Stage):
    rated_tph: Param
    availability: Param
    recovery: Param


class Stages(BaseModel):
    model_config = ConfigDict(extra="forbid")

    development: Development
    stoping: Stoping
    loading: Loading
    hauling: Hauling
    hoisting: Hoisting
    milling: Milling


class Costs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fixed_per_day: Param
    mining_variable_per_t: Param
    diesel_l_per_t_hauled: Param
    diesel_price_per_l: Param
    backfill_per_t_ore: Param
    milling_variable_per_t: Param


class Market(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gold_price_per_oz: Param


class Emissions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diesel_kg_co2e_per_l: Param


class MineProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mine: MineInfo
    time: Time
    ore: Ore
    stages: Stages
    costs: Costs
    market: Market
    emissions: Emissions
    lever_costs: dict[str, Param] = {}


def load_profile(path: str | Path) -> MineProfile:
    with open(path) as f:
        return MineProfile.model_validate(yaml.safe_load(f))

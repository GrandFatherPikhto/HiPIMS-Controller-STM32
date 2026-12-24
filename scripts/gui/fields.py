"""Field catalogue and labels for the HiPIMS GUI (no Qt imports)."""

from __future__ import annotations

from dataclasses import dataclass

from hipims import protocol as p


@dataclass(frozen=True)
class FieldSpec:
    label: str
    addr: int
    kind: str


# kind: enable | period | delay | width | deadtime
GENERAL_FIELDS: list[FieldSpec] = [
    FieldSpec("Period (общий), мкс", p.REG_PERIOD, "period"),
]

LEG_A_FIELDS: list[FieldSpec] = [
    FieldSpec("Leg A enable", p.REG_LEGA_ENABLE, "enable"),
    FieldSpec("Leg A width, мкс", p.REG_LEGA_WIDTH, "width"),
]

LEG_B_FIELDS: list[FieldSpec] = [
    FieldSpec("Leg B enable", p.REG_LEGB_ENABLE, "enable"),
    FieldSpec("Leg B delay, мкс", p.REG_LEGB_DELAY, "delay"),
    FieldSpec("Leg B width, мкс", p.REG_LEGB_WIDTH, "width"),
]

ANODE_FIELDS: list[FieldSpec] = [
    FieldSpec("Anode enable", p.REG_ANODE_ENABLE, "enable"),
    FieldSpec("Anode period, мкс", p.REG_ANODE_PERIOD, "width"),
    FieldSpec("Anode delay, мкс", p.REG_ANODE_DELAY, "delay"),
    FieldSpec("Anode duration, мкс", p.REG_ANODE_DURATION, "width"),
    FieldSpec("Anode deadtime, нс", p.REG_ANODE_DEADTIME, "deadtime"),
]

CHANNEL_HEADERS = ["Enable", "Delay, мкс", "Width, мкс"]
CHANNEL_SPECS: list[list[FieldSpec]] = [
    [
        FieldSpec("Enable", p.ch_enable(ch), "enable"),
        FieldSpec("Delay, мкс", p.ch_delay(ch), "delay"),
        FieldSpec("Width, мкс", p.ch_width(ch), "width"),
    ]
    for ch in range(p.PROBE_CHANNELS)
]

ALL_SPECS: list[FieldSpec] = (
    GENERAL_FIELDS
    + LEG_A_FIELDS
    + LEG_B_FIELDS
    + ANODE_FIELDS
    + [spec for row in CHANNEL_SPECS for spec in row]
)
SPEC_BY_ADDR: dict[int, FieldSpec] = {spec.addr: spec for spec in ALL_SPECS}
ALL_ADDRS: list[int] = sorted(SPEC_BY_ADDR)

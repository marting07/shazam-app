"""Validate the small, browser-visible phase 17 study, never the raw index."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from collision_study import SAMPLE, SIZES
from lab_collisions import HOP, MAX_TRACKS, QUOTAS, RATE, SECONDS, VERSION


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Votes(Record):
    correct: int = Field(default=0, ge=0)
    missed: int = Field(default=0, ge=0)
    wrong: int = Field(default=0, ge=0)
    falseAccept: int = Field(ge=0, le=SAMPLE)


class Group(Record):
    size: int
    indexed: int
    postings: int
    clean: Votes
    noise: Votes


class Density(Record):
    quota: int
    distinct: int
    shared: int
    peaks: int
    sizes: list[Group]


class Key(Record):
    key: int = Field(ge=0, lt=1 << 36)
    anchor: int = Field(ge=0, le=1+3*RATE//HOP)
    hits: list[tuple[int, int]] = Field(min_length=2, max_length=16)


class Demo(Record):
    source: int
    start: int = Field(ge=0, le=(SECONDS-3)*RATE)
    names: list[str] = Field(min_length=2, max_length=512)
    rows: list[Key] = Field(min_length=8, max_length=32)


class CollisionReport(Record):
    version: int
    sample: int
    total: int = Field(gt=SIZES[-1], le=MAX_TRACKS)
    statuses: dict[Literal["ok", "short", "decode", "silent"], int]
    densities: list[Density]
    demo: Demo

    def checked(self):
        if (self.version != VERSION or self.sample != SAMPLE or sum(self.statuses.values()) != self.total
                or any(v < 0 for v in self.statuses.values())
                or tuple(d.quota for d in self.densities) != QUOTAS):
            raise ValueError("Invalid collision study")
        for d in self.densities:
            if (tuple(g.size for g in d.sizes) != (*SIZES, self.total)
                    or not 0 <= d.shared <= d.distinct <= d.sizes[-1].postings <= d.peaks*10
                    or not 0 < d.peaks <= self.total*(SECONDS*4+1)*d.quota):
                raise ValueError("Invalid key counts")
            previous = 0
            for g in d.sizes:
                if not SAMPLE <= g.indexed <= min(g.size, self.statuses.get("ok", 0)) or g.postings < previous:
                    raise ValueError("Invalid catalog size")
                previous = g.postings
                for row in (g.clean, g.noise):
                    if row.correct+row.missed+row.wrong != SAMPLE:
                        raise ValueError("Incomplete query results")
        demo = self.demo
        if (any(not s or len(s) > 255 or "/" in s or "\\" in s for s in demo.names)
                or len(set(demo.names)) != len(demo.names)
                or len({r.key for r in demo.rows}) != len(demo.rows)):
            raise ValueError("Invalid trace names or keys")
        for row in demo.rows:
            ids = {i for i, _ in row.hits}
            if (demo.source not in ids or len(ids) < 2
                    or any(not 0 <= i < len(demo.names) or not 0 <= t <= 1+SECONDS*RATE//HOP
                           for i, t in row.hits)):
                raise ValueError("Invalid shared posting")
        return self.model_dump()

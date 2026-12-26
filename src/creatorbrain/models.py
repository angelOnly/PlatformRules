"""检索返回的篇目、章节和依据。"""
from datetime import date

from pydantic import BaseModel


class SectionLink(BaseModel):
    section_id: str
    heading: str


class Hit(BaseModel):
    code: str
    title: str
    kind: str
    platforms: list[str]
    verified: date
    section_id: str
    heading: str
    excerpt: str
    matched: list[str]
    other_sections: list[SectionLink]


class Results(BaseModel):
    version: str
    platforms: list[str]
    count: int
    hits: list[Hit]
    note: str


class Evidence(BaseModel):
    mark: str
    location: str
    published: str
    event: str
    supports: str


class Reading(BaseModel):
    version: str
    section_id: str
    code: str
    title: str
    heading: str
    kind: str
    platforms: list[str]
    verified: date
    markdown: str
    sources: list[Evidence]
    sections: list[SectionLink]
    status: str
    note: str

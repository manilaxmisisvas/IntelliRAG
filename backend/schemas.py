from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .config import cfg

Id = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Title(Input):
    title: str = Field(min_length=1, max_length=100)


class Pin(Input):
    is_pinned: bool


class Rating(Input):
    rating: Literal[-1, 1]


class Preferences(Input):
    theme: Literal["light", "dark", "system"]


class Prompt(Input):
    question: str = Field(min_length=1, max_length=cfg.max_query_length)
    conversation_id: Id
    document_ids: list[Id] = Field(default_factory=list, max_length=50)
    mode: Literal["documents", "general"] = "documents"


class Conversation(BaseModel):
    id: Id
    title: str
    is_pinned: bool
    created_at: int
    updated_at: int


class Document(BaseModel):
    id: Id
    filename: str
    file_type: str
    file_size: int
    status: str
    chunk_count: int
    error_message: str | None
    created_at: int
    updated_at: int


class Source(BaseModel):
    document_id: Id
    chunk_id: str
    filename: str
    page_number: int | None
    section_heading: str | None
    relevance_score: float | None
    source_excerpt: str
    position: int


class Message(BaseModel):
    id: Id
    role: Literal["user", "assistant"]
    content: str
    status: str
    created_at: int
    rating: int | None
    scope: list[str]
    mode: str
    sources: list[Source]

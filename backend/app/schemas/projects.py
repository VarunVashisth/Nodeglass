from pydantic import BaseModel, Field


class OpenProject(BaseModel):
    path: str = Field(min_length=1, max_length=4096)


class Project(BaseModel):
    id: str
    name: str
    path: str


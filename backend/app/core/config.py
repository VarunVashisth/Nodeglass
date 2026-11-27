from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Settings:
    database_path: Path
    launch_token: str
    allowed_origin: str = "http://127.0.0.1:5173"

    def validate(self) -> None:
        if len(self.launch_token) < 24:
            raise ValueError("A launch token of at least 24 characters is required")


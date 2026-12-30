"""Daily mind exercise API shapes (M13, ADR-039).

The patient's shapes carry no score: only which games are done today."""

from datetime import date

from pydantic import Field

from app.modules.auth.schemas import StrictModel
from app.modules.mind.models import Game


class ResultSave(StrictModel):
    game: Game
    # How many were right. Required for the counted games, absent for practice games.
    correct: int | None = Field(default=None, ge=0, le=10)


class TodayOut(StrictModel):
    date: date
    done_games: list[Game]  # games already finished today, in no particular order

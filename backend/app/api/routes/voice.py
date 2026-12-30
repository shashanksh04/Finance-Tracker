import logging
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.routes.auth import limiter
from app.core.database import get_db
from app.models.user import User
from app.schemas.transaction import TransactionCreate
from app.services.voice_service import VoiceService
from app.services.whisper_service import InvalidAudio, SpeechUnavailable, WhisperService

router = APIRouter(prefix="/api/voice", tags=["Voice"])

MAX_AUDIO_BYTES = 10 * 1024 * 1024

logger = logging.getLogger(__name__)


class TranscribeResponse(BaseModel):
    text: str


class ParseRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    today: date  # the user's day, which can differ from the server's


class ParseResponse(BaseModel):
    transaction: TransactionCreate
    source: Literal["llm", "local"]


@router.post("/transcribe", response_model=TranscribeResponse)
@limiter.limit("20/minute")
async def transcribe(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Speech to text. The one place audio enters the app; it is never stored."""
    data = await file.read(MAX_AUDIO_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="Empty audio file")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio file too large")
    await db.commit()  # do not hold a database connection while transcribing
    try:
        text = await WhisperService.transcribe(data)
    except InvalidAudio as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except SpeechUnavailable:
        logger.exception("Transcription failed")
        raise HTTPException(status_code=503, detail="Speech recognition is unavailable right now")
    if not text:
        raise HTTPException(status_code=422, detail="No speech detected")
    return TranscribeResponse(text=text)


@router.post("/parse", response_model=ParseResponse)
@limiter.limit("20/minute")
async def parse(
    request: Request,
    body: ParseRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Text to a suggested transaction. Nothing is saved: the user confirms it first."""
    text = body.text.strip()
    transaction, source = await VoiceService(db).parse(user.id, text, body.today) if text else (None, "local")
    if not transaction:
        raise HTTPException(status_code=422, detail="No amount found. Try something like 'Spent 10 on coffee'.")
    return ParseResponse(transaction=transaction, source=source)

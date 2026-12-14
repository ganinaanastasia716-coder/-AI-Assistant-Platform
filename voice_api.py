"""Озвучка ответов агентов: отдаёт аудио (mp3) для кнопки «Озвучить» на главной."""
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from auth import current_user_id


class SpeakIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


def create_voice_router():
    router = APIRouter(prefix="/api/voice", tags=["voice"])

    @router.post("/speak")
    async def speak(body: SpeakIn, user_id: str = Depends(current_user_id)):
        from services.voice import VoiceService

        result = await run_in_threadpool(VoiceService().text_to_speech, body.text)
        if result.get("status") != "success":
            raise HTTPException(status_code=503, detail=result.get("message", "Озвучка недоступна."))
        return Response(content=result["audio"], media_type="audio/mpeg")

    return router

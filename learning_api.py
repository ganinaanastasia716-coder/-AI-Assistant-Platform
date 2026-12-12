"""Обучение агентов: оценки ответов, исправления, правила, примеры и перенос отзывов в обучение."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from auth import current_user_id

RATINGS = {"good": 5, "bad": 1}


class FeedbackIn(BaseModel):
    agent: str = Field(..., min_length=1, max_length=64)
    request: str = Field(..., min_length=1, max_length=4000)
    response: str = Field(..., min_length=1, max_length=8000)
    verdict: str = Field(..., pattern="^(good|bad)$")
    correction: Optional[str] = Field(default=None, max_length=8000)


class RuleIn(BaseModel):
    rule: str = Field(..., min_length=3, max_length=1000)


class ExampleIn(BaseModel):
    agent: str = Field(..., min_length=1, max_length=64)
    request: str = Field(..., min_length=1, max_length=4000)
    ideal_response: str = Field(..., min_length=1, max_length=8000)
    category: str = Field(default="general", max_length=64)


def _safe(fn, default):
    try:
        return fn()
    except Exception:
        return default


def create_learning_router(coordinator):
    router = APIRouter(prefix="/api", tags=["learning"])

    def _check_agent(agent: str) -> None:
        if agent not in coordinator.list_agents():
            raise HTTPException(status_code=404, detail="Агент не найден.")

    @router.post("/feedback", status_code=201)
    async def send_feedback(body: FeedbackIn, user_id: str = Depends(current_user_id)):
        _check_agent(body.agent)
        correction = (body.correction or "").strip()
        try:
            record_id = await run_in_threadpool(
                coordinator.submit_feedback,
                body.agent, body.request, body.response, RATINGS[body.verdict],
                "", correction,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "id": record_id}

    @router.get("/training/{agent}")
    async def get_training(agent: str, user_id: str = Depends(current_user_id)):
        _check_agent(agent)
        training = coordinator.training
        feedback = coordinator.feedback
        records = _safe(lambda: feedback.get_feedback(agent), [])
        analysis = _safe(lambda: feedback.analyze_feedback(agent), {})
        return {
            "agent": agent,
            "instructions": _safe(lambda: training.get_instructions(agent), []),
            "rules": _safe(lambda: training.get_rules(agent), []),
            "examples": _safe(lambda: coordinator.examples.get_examples(agent), [])[:20],
            "feedback_count": len(records),
            "low_ratings": len([f for f in records if f.get("rating", 5) <= 2]),
            "repeated_errors": _safe(lambda: feedback.find_repeated_errors(agent), [])[:10],
            "analysis_summary": str(analysis)[:1500] if analysis else "",
        }

    @router.post("/training/{agent}/rules", status_code=201)
    async def add_rule(agent: str, body: RuleIn, user_id: str = Depends(current_user_id)):
        _check_agent(agent)
        coordinator.training.add_rule(agent, body.rule.strip())
        return {"ok": True}

    @router.post("/training/{agent}/improve")
    async def improve_agent(agent: str, user_id: str = Depends(current_user_id)):
        _check_agent(agent)
        try:
            result = await run_in_threadpool(coordinator.improve_agent_from_feedback, agent, True)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Обучение не выполнено: {exc}") from exc
        return {"ok": True, "result": str(result)[:2000]}

    @router.post("/examples", status_code=201)
    async def add_example(body: ExampleIn, user_id: str = Depends(current_user_id)):
        _check_agent(body.agent)
        try:
            coordinator.examples.add_example(body.agent, body.request, body.ideal_response, body.category)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True}

    @router.get("/examples/{agent}")
    async def list_examples(agent: str, user_id: str = Depends(current_user_id)):
        _check_agent(agent)
        return {"examples": coordinator.examples.get_examples(agent)[:50]}

    return router

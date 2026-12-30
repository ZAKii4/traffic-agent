"""Route POST /api/v1/agent/ask : assistant IA (statistiques SQL lecture seule + RAG pgvector)."""

from fastapi import APIRouter, HTTPException, status
from fastapi.concurrency import run_in_threadpool

from traffic_agent.agent import ask_agent, build_embedder, build_llm
from traffic_agent.api.deps import SessionFactoryDep, SettingsDep, UserDep
from traffic_agent.api.errors import problem_responses
from traffic_agent.api.schemas import AgentAskIn, AgentAskOut, LawSourceOut

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])


@router.post(
    "/ask",
    response_model=AgentAskOut,
    summary="Interroger l'Agent IA (statistiques trafic, incidents et Code de la Route marocain)",
    responses=problem_responses(401, 422),
)
async def ask_agent_route(
    user: UserDep,
    payload: AgentAskIn,
    settings: SettingsDep,
    sessions: SessionFactoryDep,
) -> AgentAskOut:
    question = payload.question.strip()
    if len(question) < 2:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "La question ne peut pas être vide"
        )
    for name, value in (("start", payload.start), ("end", payload.end)):
        if value is not None and value.tzinfo is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{name} doit préciser le fuseau (ex. +01:00 ou Z)",
            )
    if payload.start is not None and payload.end is not None and payload.start >= payload.end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "start doit précéder end")

    embedder = build_embedder(settings)
    llm = build_llm(settings)

    def _run() -> AgentAskOut:
        with sessions() as session:
            result = ask_agent(
                session,
                question,
                embedder=embedder,
                llm=llm,
                camera_id=payload.camera_id,
                start=payload.start,
                end=payload.end,
                law_corpus_path=settings.agent_law_corpus,
                top_k_law=payload.top_k_law,
                sql_timeout_ms=settings.agent_sql_timeout_ms,
            )
        return AgentAskOut(
            answer=result.answer,
            intent=result.intent,
            provider=result.provider,
            sql_used=result.sql_used,
            data=result.data,
            law_sources=[
                LawSourceOut(
                    code_ref=src.code_ref,
                    article=src.article,
                    title=src.title,
                    category=src.category,
                    content=src.content,
                    similarity=src.similarity,
                )
                for src in result.law_sources
            ],
        )

    return await run_in_threadpool(_run)

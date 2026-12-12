"""Authenticated agent API. Stdio MCP servers remain private to the trusted host."""
import asyncio
import hmac
import os
import uuid
from functools import lru_cache
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from .agents import AssessmentAgent, HintAgent
from .catalog import configured_catalog
from .domain import BoundTools, create_session, save_result, complete_session
from .execution import dispatch_submission
from .model import BedrockModel
from .store import configured_store, Conflict

app = FastAPI(title="Code Sensei Agent API")
app.add_middleware(CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if origin.strip()],
    allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])


@lru_cache
def jwt_keys():
    import jwt
    issuer = os.environ["COGNITO_ISSUER"].rstrip("/")
    if not issuer.startswith("https://cognito-idp.") or ".amazonaws.com/" not in issuer:
        raise RuntimeError("Invalid Cognito issuer")
    return jwt.PyJWKClient(issuer + "/.well-known/jwks.json")


def candidate(request: Request, authorization: str = Header(default="")):
    if os.getenv("CODESENSEI_AUTH") == "local":
        if request.client.host not in {"127.0.0.1", "::1", "testclient"}:
            raise HTTPException(403, "Local authentication requires a loopback client")
        return "local-candidate"
    import jwt
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Cognito ID token required")
    token = authorization[7:]
    try:
        key = jwt_keys().get_signing_key_from_jwt(token)
        claims = jwt.decode(token, key.key, algorithms=["RS256"],
            audience=os.environ["COGNITO_CLIENT_ID"], issuer=os.environ["COGNITO_ISSUER"].rstrip("/"),
            options={"require": ["exp", "iat", "sub", "aud", "iss", "token_use"]})
        if claims["token_use"] != "id":
            raise ValueError("Wrong token type")
        return claims["sub"]
    except KeyError:
        raise HTTPException(503, "Authentication is not configured")
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(401, "Invalid identity token")


@lru_cache
def dependencies():
    return configured_store(), configured_catalog(), BedrockModel()


@app.exception_handler(Conflict)
async def conflict_handler(request, exc):
    return JSONResponse(status_code=409, content={"detail": "State changed; retry the request"})


@app.exception_handler(ValueError)
async def validation_handler(request, exc):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(PermissionError)
async def permission_handler(request, exc):
    return JSONResponse(status_code=404, content={"detail": "Assessment or active question not found"})


class AssessmentInput(BaseModel):
    topics: list[str] = Field(min_length=1, max_length=10)
    difficulties: list[str] = Field(min_length=1, max_length=3)
    goals: str = Field(default="", max_length=2000)
    numberOfQuestions: int = Field(default=10, ge=1, le=30)


class HintInput(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    requestId: uuid.UUID


class SubmissionInput(BaseModel):
    code: str = Field(max_length=12000)
    language: str = Field(default="python", pattern="^(python|javascript)$")
    requestId: uuid.UUID


class ResultInput(BaseModel):
    userId: str = Field(min_length=1, max_length=200)
    assessmentId: str = Field(min_length=1, max_length=200)
    questionId: str = Field(min_length=1, max_length=200)
    submissionId: str = Field(min_length=1, max_length=100)
    passed: int = Field(ge=0)
    total: int = Field(gt=0)
    executionTime: float = Field(ge=0, allow_inf_nan=False)
    memoryKb: float = Field(ge=0, allow_inf_nan=False)
    status: str = Field(pattern="^(success|fail|timeout|error)$")
    output: str = Field(default="", max_length=12000)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/assessments", status_code=201)
def begin(body: AssessmentInput, user_id=Depends(candidate)):
    store, _, _ = dependencies()
    assessment_id = str(uuid.uuid4())
    create_session(store, user_id, assessment_id, body.topics, body.difficulties, body.goals, question_limit=body.numberOfQuestions)
    return {"assessmentId": assessment_id}


@app.post("/assessments/{assessment_id}/next")
async def next_question(assessment_id: str, user_id=Depends(candidate)):
    store, catalog, model = dependencies()
    return await AssessmentAgent(store, catalog, model).run(user_id, assessment_id)


@app.post("/assessments/{assessment_id}/questions/{question_id}/hints")
async def hint(assessment_id: str, question_id: str, body: HintInput, user_id=Depends(candidate)):
    store, catalog, model = dependencies()
    return await HintAgent(store, catalog, model).run(user_id, assessment_id, question_id, body.prompt, str(body.requestId))


@app.post("/assessments/{assessment_id}/questions/{question_id}/submissions")
def submission(assessment_id: str, question_id: str, body: SubmissionInput, user_id=Depends(candidate)):
    store, catalog, _ = dependencies()
    try:
        return dispatch_submission(BoundTools(store, catalog, user_id, assessment_id, question_id),
                                   body.code, body.language, str(body.requestId))
    except RuntimeError as exc:
        raise HTTPException(503, "Execution service is not configured") from exc


@app.post("/internal/execution-results")
def execution_result(body: ResultInput, x_execution_key: str = Header(default="")):
    secret = os.getenv("EXECUTION_INGEST_KEY", "")
    if not secret or not hmac.compare_digest(secret, x_execution_key):
        raise HTTPException(403, "Execution service credentials required")
    if body.passed > body.total:
        raise ValueError("Passed count exceeds total")
    store, catalog, _ = dependencies()
    save_result(BoundTools(store, catalog, body.userId, body.assessmentId, body.questionId),
                body.submissionId, body.model_dump())
    return {"status": "recorded"}


@app.get("/assessments/{assessment_id}/questions/{question_id}")
def question_state(assessment_id: str, question_id: str, user_id=Depends(candidate)):
    store, catalog, _ = dependencies()
    session = BoundTools(store, catalog, user_id, assessment_id).session()
    state = session["questionState"].get(question_id)
    if state is None:
        raise PermissionError("Question not found")
    return {"hintLevel": state["level"], "hints": [{"text": h["text"], "level": h["level"]} for h in state["hints"]],
            "code": state.get("code"), "language": state.get("language"), "result": state.get("result"),
            "submissionId": state.get("submissionId"), "submissionRequestId": state.get("submissionRequestId"),
            "queued": state.get("queued", False), "codeOutput": state.get("executionOutput", "")}


@app.get("/assessments/{assessment_id}/questions/{question_id}/submissions/{submission_id}")
def execution_state(assessment_id: str, question_id: str, submission_id: str, user_id=Depends(candidate)):
    state = question_state(assessment_id, question_id, user_id)
    if state["submissionId"] != submission_id:
        raise HTTPException(409, "A newer submission replaced this request")
    return {"submissionId": submission_id, "status": "complete" if state["result"] else "pending",
            "result": state["result"], "codeOutput": state["codeOutput"]}


@app.post("/assessments/{assessment_id}/complete")
def complete(assessment_id: str, user_id=Depends(candidate)):
    store, catalog, _ = dependencies()
    return complete_session(BoundTools(store, catalog, user_id, assessment_id))


@app.get("/assessments/{assessment_id}")
def assessment_snapshot(assessment_id: str, user_id=Depends(candidate)):
    store, catalog, _ = dependencies()
    session = BoundTools(store, catalog, user_id, assessment_id).session()
    current = session.get("currentQuestionId")
    return {"assessmentId": assessment_id, "status": session.get("status", "ongoing"),
            "numberOfQuestions": session.get("questionLimit", 30), "served": session["served"],
            "question": catalog.get(current) if current else None,
            "results": [{"questionId": qid, "title": catalog.get(qid)["title"], "result": state.get("result")}
                        for qid, state in session["questionState"].items()]}

import httpx
import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from privacy import PrivacyError
from rag import answer_question
from validation import ResponseValidationError

app = FastAPI(title='JARVIS AI PoC')


class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question: str = Field(strict=True, min_length=1, max_length=2000)

    @field_validator('question')
    @classmethod
    def reject_blank_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('Question must not be blank')
        return value.strip()


class AnswerResponse(BaseModel):
    answer: str
    sources: list[str]
    metrics: dict


@app.get('/health')
def health() -> dict[str, str]:
    return {'status': 'ok'}


@app.post('/answer', response_model=AnswerResponse)
def answer(request: QuestionRequest) -> AnswerResponse:
    try:
        return AnswerResponse(**answer_question(request.question))
    except PrivacyError:
        raise HTTPException(400, 'Request blocked by the privacy policy.') from None
    except ResponseValidationError:
        raise HTTPException(502, 'The AI response failed validation.') from None
    except (httpx.TimeoutException, psycopg.OperationalError):
        raise HTTPException(503, 'A required service is unavailable.') from None
    except (
        httpx.HTTPError, psycopg.Error,
        ValueError, KeyError, IndexError, TypeError,
    ):
        # Never include upstream exception text, URLs, credentials or prompts.
        raise HTTPException(
            502, 'The AI request failed. Check service configuration.',
        ) from None

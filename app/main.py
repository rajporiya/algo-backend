from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.endpoints import router as api_router
from app.core.config import get_settings
from app.core.database import engine
from app.schemas.common import ErrorResponse

settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url="/docs",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    codes = {
        400: "BAD_REQUEST",
        401: "AUTHENTICATION_REQUIRED",
        403: "PERMISSION_DENIED",
        404: "RESOURCE_NOT_FOUND",
        409: "RESOURCE_CONFLICT",
        422: "VALIDATION_ERROR",
        503: "SERVICE_UNAVAILABLE",
    }
    if isinstance(exc.detail, str):
        message = exc.detail
        details: dict | list = {}
    else:
        message = "Request failed"
        details = exc.detail if isinstance(exc.detail, (dict, list)) else {}
    body = ErrorResponse(
        message=message,
        error={"code": codes.get(exc.status_code, "REQUEST_FAILED"), "details": details},
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=body.model_dump(mode="json"),
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    details = [
        {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]
    body = ErrorResponse(
        message="Request validation failed",
        error={"code": "VALIDATION_ERROR", "details": details},
    )
    return JSONResponse(status_code=422, content=body.model_dump(mode="json"))


@app.middleware("http")
async def correlation_id_middleware(request: Request, call_next):
    import uuid

    correlation_id = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = correlation_id
    return response


@app.get("/health")
def health() -> dict:
    return {"success": True, "message": "API is healthy", "data": {"status": "ok"}, "meta": None}


@app.get("/ready")
def ready() -> dict:
    from sqlalchemy import text

    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {
        "success": True,
        "message": "API is ready",
        "data": {"database": "connected"},
        "meta": None,
    }


app.include_router(api_router)

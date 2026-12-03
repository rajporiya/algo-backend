from fastapi import APIRouter

from app.api.auth import router as auth_router
from app.api.brokers import router as brokers_router
from app.api.strategies import router as strategies_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(brokers_router)
router.include_router(strategies_router)

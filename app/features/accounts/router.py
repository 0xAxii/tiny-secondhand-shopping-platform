"""Account route inventory."""

from fastapi import APIRouter

from app.features.accounts.auth_routes import router as auth_router
from app.features.accounts.profile_routes import router as profile_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(profile_router)

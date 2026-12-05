"""Mount pen intake and workshop bench operations."""
from fastapi import APIRouter

from domain import intake_routes, rinse_routes, sampling_routes

router = APIRouter()
router.include_router(intake_routes.router)
router.include_router(sampling_routes.router)
router.include_router(rinse_routes.router)

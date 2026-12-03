from fastapi import APIRouter

from ecg_backend.api.v1 import analyses, modules, signals

router = APIRouter(prefix="/api/v1")
router.include_router(signals.router)
router.include_router(analyses.router)
router.include_router(modules.router)

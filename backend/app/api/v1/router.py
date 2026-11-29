from fastapi import APIRouter

from . import (
    admin,
    auth,
    companies,
    consent_document,
    consents,
    notifications,
    offers,
    registry,
    reviews,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(auth.me_router)
api_router.include_router(companies.router)
api_router.include_router(offers.router)
api_router.include_router(consents.router)
api_router.include_router(consent_document.router)
api_router.include_router(notifications.router)
api_router.include_router(reviews.router)
api_router.include_router(admin.router)
api_router.include_router(registry.router)

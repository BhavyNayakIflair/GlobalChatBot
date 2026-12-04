from fastapi import APIRouter

from app.api.routes import auth, chatbots, conversations, gdpr, integrations, jobs, knowledge, public, team

api_router = APIRouter(prefix="/api")
for module in (auth, chatbots, knowledge, conversations, integrations, jobs, team, gdpr, public):
    api_router.include_router(module.router)

from fastapi import APIRouter

from app.api.routes import auth, chatbots, conversations, integrations, jobs, knowledge, public, team

api_router = APIRouter(prefix="/api")
for module in (auth, chatbots, knowledge, conversations, integrations, jobs, team, public):
    api_router.include_router(module.router)

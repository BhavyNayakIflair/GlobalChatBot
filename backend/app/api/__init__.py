from fastapi import APIRouter

from app.api.routes import auth, chatbots, conversations, integrations, knowledge, public

api_router = APIRouter(prefix="/api")
for module in (auth, chatbots, knowledge, conversations, integrations, public):
    api_router.include_router(module.router)

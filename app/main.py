from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.api.routes import router as api_router
from app.core.config import settings
from app.core.database import Base, engine
from app.web.routes import router as web_router
from app import models  # noqa: F401


Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.app_name)
app.include_router(api_router)
app.include_router(web_router)


@app.get("/")
def index():
    return RedirectResponse(url="/admin")

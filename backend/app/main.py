from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import Base, SessionLocal, dev_auto_migrate, engine
from .permissions import backfill_permissions
from .routers import (
    auth, cases, me, notifications, patients, reports, staff, telecalling,
)
from .scheduler import scheduler_status, shutdown_scheduler, start_scheduler
from .seed import seed_diseases


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    dev_auto_migrate()
    db = SessionLocal()
    try:
        seed_diseases(db)
        # Clinics created before a permission key existed would deny it forever.
        backfill_permissions(db)
    finally:
        db.close()
    start_scheduler()
    try:
        yield
    finally:
        shutdown_scheduler()


app = FastAPI(title="HomeoClinic AI API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(staff.router)
app.include_router(patients.router)
app.include_router(cases.router)
app.include_router(me.router)
app.include_router(me.public_router)
app.include_router(notifications.router)
app.include_router(telecalling.router)
app.include_router(reports.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "homeoclinic-api",
            "scheduler": scheduler_status()}

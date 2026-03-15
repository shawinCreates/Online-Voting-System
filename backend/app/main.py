import asyncio
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

from .election_scheduler import update_election_statuses
from .database import engine, Base
from .routers import auth, admin, voting

Base.metadata.create_all(bind=engine)

app = FastAPI(title="iVote - Online Voting System", version="2.0.0")

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

BASE_DIR = Path(__file__).resolve().parent.parent.parent
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

uploads_dir = BASE_DIR / "uploads"
uploads_dir.mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_dir)), name="uploads")

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(voting.router)

@app.on_event("startup")
async def startup_event():
    update_election_statuses()
    asyncio.create_task(periodic_status_update())

async def periodic_status_update():
    while True:
        await asyncio.sleep(300)
        update_election_statuses()

# Public routes
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})

# Student routes
@app.get("/student/dashboard", response_class=HTMLResponse)
async def student_dashboard(request: Request):
    return templates.TemplateResponse("student/dashboard.html", {"request": request})

@app.get("/student/candidates", response_class=HTMLResponse)
async def student_candidates(request: Request):
    return templates.TemplateResponse("student/candidates.html", {"request": request})

@app.get("/student/vote", response_class=HTMLResponse)
async def student_vote(request: Request):
    return templates.TemplateResponse("student/vote.html", {"request": request})

@app.get("/student/results", response_class=HTMLResponse)
async def student_results(request: Request):
    return templates.TemplateResponse("student/results.html", {"request": request})

@app.get("/student/candidacy", response_class=HTMLResponse)
async def student_candidacy(request: Request):
    return templates.TemplateResponse("student/candidacy.html", {"request": request})

# Admin routes
@app.get("/admin/dashboard", response_class=HTMLResponse)
async def admin_dashboard(request: Request):
    return templates.TemplateResponse("admin/dashboard.html", {"request": request})

@app.get("/admin/students", response_class=HTMLResponse)
async def admin_students(request: Request):
    return templates.TemplateResponse("admin/students.html", {"request": request})

@app.get("/admin/elections", response_class=HTMLResponse)
async def admin_elections(request: Request):
    return templates.TemplateResponse("admin/elections.html", {"request": request})

@app.get("/admin/candidates", response_class=HTMLResponse)
async def admin_candidates(request: Request):
    return templates.TemplateResponse("admin/candidates.html", {"request": request})

@app.get("/admin/results", response_class=HTMLResponse)
async def admin_results(request: Request):
    return templates.TemplateResponse("admin/results.html", {"request": request})

@app.get("/admin/audit", response_class=HTMLResponse)
async def admin_audit(request: Request):
    return templates.TemplateResponse("admin/audit.html", {"request": request})

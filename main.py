
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="PEYTN PICKS API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "https://peytn-picks-web.onrender.com",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def home():
    return {"ok": True, "service": "PEYTN PICKS API"}

@app.get("/health")
def health():
    return {"ok": True, "service": "PEYTN PICKS API"}

@app.get("/market")
def market():
    return {"ok": True, "message": "Backend is running"}

@app.get("/history")
def history():
    return {"ok": True, "predictions": []}

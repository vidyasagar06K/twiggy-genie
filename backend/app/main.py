from fastapi import FastAPI

app = FastAPI(
    title="Twiggy Genie API",
    description="AI-powered food ordering platform",
    version="0.1.0"
)


@app.get("/healthz", tags=["Health"])
def health_check():
    return {
        "status": "healthy",
        "service": "twiggy-genie"
    }
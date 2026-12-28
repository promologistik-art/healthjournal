from fastapi import FastAPI

app = FastAPI(title="HealthJournal API", version="1.0.0")


@app.get("/v1/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}

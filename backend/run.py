"""One-command start:  python run.py   ->   http://localhost:8000"""
import os

import uvicorn

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    print(f"\n  Smart Traffic dashboard:  http://localhost:{port}\n  API documentation:        http://localhost:{port}/docs\n")
    uvicorn.run("app.main:app", host=os.environ.get("HOST", "0.0.0.0"), port=port, reload=False)

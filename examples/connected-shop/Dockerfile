FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir 'fastapi>=0.115,<1' 'uvicorn>=0.34,<1' 'httpx>=0.28,<1' 'asyncpg>=0.30,<1' 'redis>=5,<7'
COPY backend/chaos /app/chaos
COPY examples/connected-shop/app.py /app/app.py
USER 65534:65534
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8080"]

# Online demo: builds the React website, then runs the backend + website from ONE address.
# Used by Render (render.yaml). Local development does not need this file.

# 1) build the website (calls the API at /api on the same address)
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ENV VITE_API_URL=/api
RUN npm run build

# 2) the backend, serving the API at /api and the website at /
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    FAKE_LLM=1 APP_ENV=production
WORKDIR /app/clinical_trainer
COPY clinical_trainer/requirements.txt ./
RUN pip install -r requirements.txt
COPY clinical_trainer/ ./
COPY --from=web /web/dist /app/frontend/dist
# index the lectures at build time so the first visit is faster (fake mode: offline hash embedder)
RUN python -c "from app.rag import KnowledgeBase, make_embedder; KnowledgeBase(embedder=make_embedder('hash')).ensure_ready()"
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.backend.online:app --host 0.0.0.0 --port ${PORT:-8000}"]

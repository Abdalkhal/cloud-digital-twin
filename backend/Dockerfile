# Build from the repository root: docker build -f backend/Dockerfile .

# 1. Build the dashboard
FROM node:22-alpine AS dashboard
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2. API + digital twin engine, serving the dashboard
FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir --default-timeout=120 --retries 10 -r requirements.txt
COPY twin ./twin
COPY ml ./ml
COPY models ./models
COPY backend/app ./backend/app
COPY --from=dashboard /src/dist ./backend/static
# One thread per prediction: OpenMP start-up costs far more than it saves on single rows.
ENV PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1
EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]

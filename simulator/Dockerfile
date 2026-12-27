# Build from the repository root: docker build -f simulator/Dockerfile .
FROM python:3.12-slim
WORKDIR /app
COPY simulator/requirements.txt .
RUN pip install --no-cache-dir --default-timeout=120 --retries 10 -r requirements.txt
COPY twin ./twin
COPY simulator/simulator.py .
ENV PYTHONUNBUFFERED=1
CMD ["python", "simulator.py"]

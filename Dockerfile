FROM python:3.14.2-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src:/app

COPY requirements-prod.txt .

RUN python -m pip install --no-cache-dir -r requirements-prod.txt

COPY src/ src/
COPY app/ app/
COPY tests/ tests/
COPY .streamlit/ .streamlit/
COPY reports/ reports/
COPY predict.py .

RUN mkdir -p /app/data /app/models

EXPOSE 8501

CMD ["python", "-m", "streamlit", "run", "app/dashboard.py", "--server.address=0.0.0.0", "--server.headless=true"]
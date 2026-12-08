FROM python:3.14.2-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src:/app

COPY requirements-prod.txt .

# Optional build secret "local_ca": a full CA bundle (public CAs + a local
# HTTPS-inspection root) that pip trusts while installing. Not stored in the
# image; builds without it (CI, most machines) behave as before.
# See docs/local-tls-certificate.md.
RUN --mount=type=secret,id=local_ca,required=false \
    if [ -s /run/secrets/local_ca ]; then export PIP_CERT=/run/secrets/local_ca; fi; \
    python -m pip install --no-cache-dir -r requirements-prod.txt

COPY src/ src/
COPY app/ app/
COPY tests/ tests/
COPY .streamlit/ .streamlit/
COPY reports/ reports/
COPY predict.py .

RUN mkdir -p /app/data /app/models

EXPOSE 8501

CMD ["python", "-m", "streamlit", "run", "app/dashboard.py", "--server.address=0.0.0.0", "--server.headless=true"]
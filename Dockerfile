FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BASKET_HOST=0.0.0.0 \
    BASKET_DB=postgresql://basket:basket@postgres:5432/basket_lane

WORKDIR /app
COPY requirements.txt requirements-langgraph.txt requirements-postgres.txt ./
RUN pip install --no-cache-dir -r requirements-postgres.txt
COPY . .

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=3)"

CMD ["python", "-m", "backend.server", "--seed"]

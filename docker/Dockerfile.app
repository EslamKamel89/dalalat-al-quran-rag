FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt

# Cache the production tokenizer so previewing a chunk needs no vocabulary download.
RUN python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

COPY src/ ./src/
COPY alembic.ini .
COPY migrations/ ./migrations/

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
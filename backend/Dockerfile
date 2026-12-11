FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
# faster-whisper (ctranslate2) no tiene wheels fiables en ARM64: se omite en la
# imagen y /api/transcribe responde 501 si falta. En local se instala normal.
RUN grep -v '^faster-whisper' requirements.txt > /tmp/req.txt \
    && pip install --no-cache-dir -r /tmp/req.txt

COPY app ./app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

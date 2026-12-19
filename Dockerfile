FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY data ./data
COPY eval ./eval
COPY scripts/seed_db.py ./scripts/seed_db.py
RUN python scripts/seed_db.py
EXPOSE 8000
# Pass the key at run time: docker run -e GOOGLE_API_KEY=... -p 8000:8000 compliance-agent
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]

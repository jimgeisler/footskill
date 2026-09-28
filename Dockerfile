FROM python:3.13-slim

WORKDIR /app
COPY dashboard/requirements.txt dashboard/requirements.txt
RUN pip install --no-cache-dir -r dashboard/requirements.txt

COPY *.py ./
COPY dashboard ./dashboard

# Game data is mounted at /app/team-rankings-db (see docker-compose.yml).
EXPOSE 8000
CMD ["gunicorn", "--workers", "1", "--threads", "4", "--bind", "0.0.0.0:8000", "--chdir", "dashboard", "app:app"]

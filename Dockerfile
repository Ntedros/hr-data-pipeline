FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY hrpipeline ./hrpipeline
COPY sql ./sql
# Generates sample exports if none are mounted at /app/data/raw, then cleans, checks and loads them.
CMD ["sh", "-c", "[ -f data/raw/ats_applications.csv ] || python -m hrpipeline generate; python -m hrpipeline run"]

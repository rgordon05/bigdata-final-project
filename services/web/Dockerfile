FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY templates templates
USER 65534
CMD ["gunicorn","--workers","2","--timeout","90","--bind","0.0.0.0:5000","app:app"]

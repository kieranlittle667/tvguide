FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 GUIDE_DATABASE=/data/guide.sqlite GUIDE_FEEDS=/config/feeds.json
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && groupadd -g 10001 guide && useradd -u 10001 -g guide -M guide && mkdir /data /config && chown guide:guide /data /config
COPY tvguide ./tvguide
COPY config/feeds.json /config/feeds.json
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"
CMD ["gunicorn","--bind=0.0.0.0:8080","--workers=2","--threads=2","--worker-tmp-dir=/tmp","--access-logfile=-","--error-logfile=-","tvguide.web:create_app()"]

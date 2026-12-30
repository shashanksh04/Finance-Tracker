FROM node:20-alpine AS frontend-builder
WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y nginx supervisor ffmpeg libgomp1 curl && rm -rf /var/lib/apt/lists/* && \
    rm -rf /usr/share/doc/* /usr/share/man/* /var/cache/apt/archives/*

RUN addgroup --system app && adduser --system --ingroup app app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    rm -rf /root/.cache/pip

COPY backend/ /app/backend/
COPY --from=frontend-builder /app/dist/ /var/www/finance-tracker/
COPY nginx.conf /etc/nginx/sites-enabled/default
COPY supervisord.conf /etc/supervisor/conf.d/supervisord.conf
COPY entrypoint.sh /entrypoint.sh
RUN mkdir -p /var/lib/nginx/body /var/lib/nginx/proxy /var/lib/nginx/fastcgi /var/lib/nginx/uwsgi /var/lib/nginx/scgi && \
    chmod +x /entrypoint.sh && mkdir -p /var/www/finance-tracker/uploads /app/models && \
    chown -R app:app /app /var/www/finance-tracker /entrypoint.sh /var/lib/nginx /var/log/nginx && \
    sed -i 's|pid /run/nginx.pid|pid /var/www/finance-tracker/nginx.pid|' /etc/nginx/nginx.conf && \
    sed -i 's|error_log /var/log/nginx/error.log|error_log /var/www/finance-tracker/nginx-error.log|' /etc/nginx/nginx.conf && \
    sed -i 's|access_log /var/log/nginx/access.log|access_log /var/www/finance-tracker/nginx-access.log|' /etc/nginx/nginx.conf

WORKDIR /app/backend
# adduser --system leaves HOME=/nonexistent, which is not writable. PaddleOCR 3.x
# (paddlex) creates $HOME/.paddlex on first use and fails without a writable home.
# /app is already chowned to app above.
ENV HOME=/app
# Downloaded models live here; docker-compose.yml keeps the folder in a volume.
ENV HF_HOME=/app/models/huggingface EASYOCR_MODULE_PATH=/app/models/easyocr
USER app
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=60s CMD curl -fsS http://127.0.0.1:80/api/health >/dev/null || exit 1
ENTRYPOINT ["/entrypoint.sh"]

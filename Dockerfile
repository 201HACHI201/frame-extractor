FROM denoland/deno:bin AS deno
FROM python:3.12-slim
COPY --from=deno /deno /usr/local/bin/deno
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir 'yt-dlp[default]'
WORKDIR /app
COPY server.py frame-extractor.html ./
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser
ENV CLOUD_MODE=1 PORT=10000 PYTHONUNBUFFERED=1
EXPOSE 10000
CMD ["python","server.py"]

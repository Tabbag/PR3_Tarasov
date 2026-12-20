FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY variant.py stand/*.py /srv/
RUN mkdir -p /data && chown nobody /data
USER nobody

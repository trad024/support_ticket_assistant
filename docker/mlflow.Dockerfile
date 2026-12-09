# syntax=docker/dockerfile:1
# Own slim image instead of ghcr.io/mlflow/mlflow (~1.6 GB) + it adds the postgres driver the official one lacks.

FROM python:3.12-slim AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
RUN --mount=type=cache,target=/root/.cache/pip pip install mlflow==3.18.0 "psycopg[binary]==3.3.10"

FROM python:3.12-slim
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 1000 mlflow && mkdir /mlartifacts && chown mlflow /mlartifacts
COPY --from=builder /opt/venv /opt/venv
USER mlflow
EXPOSE 5000

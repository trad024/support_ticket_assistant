# syntax=docker/dockerfile:1
# Multi-stage: build deps into a venv, ship only the venv + our code on a clean slim base.

FROM python:3.12-slim AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt .
# cache mount: rebuilds reuse downloaded wheels, nothing ends up in the image layer
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt
# slim the venv before it is copied: test suites shipped inside packages, and pip itself (nothing installs at run time)
RUN find /opt/venv -type d -name tests -prune -exec rm -rf {} + \
 && python -m pip uninstall -y pip

FROM python:3.12-slim
ENV PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# no pip in the final image: the base image's copy is removed too (security: nothing can pip install at run time;
# it saves no space, since a later layer cannot shrink the base layer)
RUN rm -rf /usr/local/lib/python3.12/site-packages/pip* /usr/local/bin/pip* \
 && useradd --create-home --uid 1000 app
COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
# code last: editing code doesn't invalidate the dependency layers
COPY --chown=app:app . .
USER app
EXPOSE 8080
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8080"]

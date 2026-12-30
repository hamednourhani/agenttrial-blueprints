# Checks image for TypeScript (Node.js 24, types stripped, no build step) suites: the toolchain plus Python 3 to run the stage programs.
FROM node:24-slim
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*
# The TypeScript compiler and the Node types, pinned. The default build command does not use them
# (it only strips types); an arm can ask for a real type check, see treatment-templates/model-typed.
RUN npm install --global --no-fund --no-audit typescript@5.9.3 @types/node@24.19.5 && npm cache clean --force
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY programs/ /opt/stage/
LABEL org.opencontainers.image.title="agenttrial-stage-typescript-checks"
WORKDIR /workspace

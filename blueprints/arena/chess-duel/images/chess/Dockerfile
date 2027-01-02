# Stage image of the chess-duel blueprint: Python for the move and final stages, Node and
# chess.js (BSD-2-Clause, its license file stays in node_modules) for setup and referee.
FROM node:22-slim AS js
WORKDIR /opt/stage
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
COPY --from=js /usr/local/bin/node /usr/local/bin/node
COPY --from=js /opt/stage/node_modules /opt/stage/node_modules
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt
COPY programs/ /opt/stage/
LABEL org.opencontainers.image.title="agenttrial-stage-chess-duel"
WORKDIR /workspace

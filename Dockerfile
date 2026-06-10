# --- Stage 1: build the React frontend ---
FROM node:20-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- Stage 2: Python runtime that serves the API + built frontend ---
FROM python:3.12-slim
WORKDIR /app

# System deps kept minimal; wheels cover the rest.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# App source, then the built frontend from stage 1.
COPY . .
COPY --from=frontend /app/frontend/dist ./frontend/dist

# The platform provides $PORT; bind all interfaces.
ENV HOST=0.0.0.0 \
    PORT=8000
EXPOSE 8000

# web/__main__.py reads HOST/PORT from the environment.
CMD ["python", "-m", "web"]

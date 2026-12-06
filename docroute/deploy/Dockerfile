FROM python:3.13-slim
WORKDIR /app
RUN pip install --no-cache-dir starlette uvicorn pyyaml
COPY src ./src
COPY config ./config
COPY docs-site ./docs-site
ENV PYTHONPATH=/app/src DOCROUTE_CONFIG=/app/config/backends.yaml
EXPOSE 8080
CMD ["python", "-m", "docroute", "serve", "--host", "0.0.0.0", "--port", "8080"]

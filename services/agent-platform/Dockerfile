FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd --create-home agent
USER agent
EXPOSE 8080
CMD ["codesensei-agents", "serve", "--host", "0.0.0.0", "--port", "8080"]

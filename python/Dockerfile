FROM python:3.14-slim AS build
WORKDIR /app
COPY requirements.txt ./
RUN python -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.14-slim
# .pyc files are built here, so a cold start does not compile anything. The
# official image ships its standard library without them.
ENV PYTHONDONTWRITEBYTECODE=1
RUN useradd -u 10001 app
COPY --from=build /venv /venv
WORKDIR /app
COPY main.py ./
RUN python -m compileall -q /usr/local/lib/python3.14 /venv /app
USER app
EXPOSE 8080
CMD ["/venv/bin/python", "-m", "main"]

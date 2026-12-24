# lab-cold-start

How long does a small API take to start under Render Free limits (0.1 CPU, 512 MB)?
One app per stack, each connecting to the same Postgres before it opens its port.

| Folder | Stack |
|---|---|
| `nestjs/` | NestJS 11 + Express + Prisma 6 |
| `go/` | `net/http` + pgx |
| `rust/` | Axum + SQLx |
| `python/` | FastAPI + SQLAlchemy (async) + asyncpg |

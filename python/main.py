import asyncio
import os
import time
import uuid


def process_started_at() -> int:
    """Ask the kernel when this process started, so Python's own boot and the
    imports are counted too. /proc/uptime and starttime are both relative to the
    kernel boot; starttime is in ticks of 1/100 s."""
    with open("/proc/self/stat") as f:
        stat = f.read()
    with open("/proc/uptime") as f:
        uptime = f.read()
    now = time.time() * 1000
    # The process name may contain spaces, so count fields after the last ")".
    ticks = int(stat[stat.rindex(")") + 2 :].split()[19])
    return round(now - float(uptime.split()[0]) * 1000 + ticks * 10)


boot_info = {
    "app": "python",
    "bootId": uuid.uuid4().hex,
    "processStartedAt": process_started_at(),
    "dbStartAt": 0,
    "dbReadyAt": 0,
    "readyAt": 0,
}

from contextlib import asynccontextmanager  # noqa: E402

import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column  # noqa: E402


class Base(DeclarativeBase):
    pass


class Item(Base):
    __tablename__ = "item"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]


engine = create_async_engine(
    os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+asyncpg://", 1)
)
Session = async_sessionmaker(engine)


@asynccontextmanager
async def lifespan(_: FastAPI):
    boot_info["dbStartAt"] = round(time.time() * 1000)
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    boot_info["dbReadyAt"] = round(time.time() * 1000)
    yield
    await engine.dispose()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
async def health():
    async with Session() as session:
        item = await session.get_one(Item, 1)
        return {**boot_info, "item": {"id": item.id, "name": item.name}}


class Server(uvicorn.Server):
    # uvicorn runs the lifespan before it opens the port, so readyAt is set here.
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started:
            boot_info["readyAt"] = round(time.time() * 1000)


if __name__ == "__main__":
    server = Server(
        uvicorn.Config(
            app,
            host="0.0.0.0",
            port=int(os.environ.get("PORT", "8080")),
            log_level="error",
            access_log=False,
        )
    )
    asyncio.run(server.serve())
    if not server.started:
        raise SystemExit(1)

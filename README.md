# lab-cold-start

## Why I built this

My NestJS server runs on Render's free tier, and after it falls asleep it takes
about 30 seconds to wake up. That's a long time to stare at a loading screen.

I kept hearing that new apps built with Rust start much faster. So I did some
research with Claude first, and my takeaway was: under the same conditions,
switching might save only 2-3 seconds. Not very exciting.

But that was a guess, and I wanted numbers. So I built the same tiny API four
times, connected each one to a local database, and ran them in Docker with
**0.1 CPU and 512 MB**, the same size as Render's free tier.

## The contestants

| Folder | Stack |
|---|---|
| `nestjs/` | NestJS 11 + Express + Prisma 6 |
| `go/` | `net/http` + pgx |
| `rust/` | Axum + SQLx |
| `python/` | FastAPI + SQLAlchemy (async) + asyncpg |

Each one connects to Postgres, opens its port, and answers `/health` with one row
from the database.

## So, what happened?

I was wrong, in a good way. The gap is more than **10 seconds**, not 2-3.

| Stack | Median | p95 | CPU time | Image |
|---|---|---|---|---|
| Rust (Axum + SQLx) | 0.09 s | 0.12 s | 0.01 s | 100 MB |
| Go (`net/http` + pgx) | 0.09 s | 0.15 s | 0.02 s | 19 MB |
| Python (FastAPI + SQLAlchemy) | 12.2 s | 13.6 s | 1.2 s | 243 MB |
| NestJS (+ Prisma) | 14.0 s | 14.7 s | 1.4 s | 338 MB |

This is the main run: 30 rounds, one app at a time, measured from container start
to port open.

- **NestJS takes about 14 s. Go and Rust take under 0.1 s.**
- **Rust and Go are basically a tie.** I'm learning Go anyway, so that's good
  news for me.
- **Python is slow to start here too**, close to NestJS.

## The plot twist: it's mostly the tiny CPU

I also ran all four at once, and then again with a full CPU.

| Stack | 0.1 CPU, all four at once | 1 CPU, all four at once (5 rounds) |
|---|---|---|
| Rust | 0.17 s | 0.16 s |
| Go | 0.17 s | 0.18 s |
| Python | 9.6 s | 0.53 s |
| NestJS | 11.0 s | 0.57 s |

Give them 1 CPU and NestJS starts in about half a second. So NestJS isn't slow
everywhere. It's slow when it gets only a tenth of a CPU, like on a free tier.

Two other things I noticed:

- NestJS needs about 2.4 s to connect and run its first query, while Go and Rust
  need a few milliseconds. My guess is that most of it is Prisma loading.
- If you use Python, compile the `.pyc` files when you build the image. The
  official image doesn't include them for the standard library, and adding them
  took a trial run from about 20 s to about 8 s.

## Before you trust these numbers

- **This ran on my Mac, not on Render.** It's a fair comparison between the four,
  but not a prediction of real wake-up time.
- It compares normal stacks, not pure languages. Prisma and SQLAlchemy are ORMs,
  while pgx and SQLx are lighter.
- How I run it changes the numbers. NestJS and Python were about 27% slower one
  at a time than all at once, and Go and Rust about twice as fast. I think the
  Mac used different CPU cores, but I haven't confirmed it.
- The database was local and already awake. A hosted one adds more waiting.
- `boot_ms` in the CSV files includes the container's last setup step, and
  `memory_mb` reads lower than real use.

Next up: I'm learning Go, so I'll start moving my main server to it, one small
piece at a time. I still need to check on Render how much of the wait is my code
and how much is Render.

## Run it

Needs Docker with Compose (Docker Desktop or Colima) and Python 3.

```sh
for app in go rust nestjs python; do docker build -t coldstart/$app $app; done
python3 bench/local.py --solo          # 30 rounds, one app at a time
python3 bench/local.py                 # all four at once
python3 bench/local.py --cpus 1 --rounds 5
docker compose down                    # stop the local Postgres
```

Raw data is in [`results/local/`](results/local/).

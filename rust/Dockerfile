FROM rust:1.100-slim-bookworm AS build
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY src ./src
RUN cargo build --release --locked -j 2

FROM debian:bookworm-slim
RUN useradd -u 10001 app
COPY --from=build /src/target/release/app /app
USER app
EXPOSE 8080
CMD ["/app"]

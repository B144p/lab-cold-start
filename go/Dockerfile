FROM golang:1.27-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY main.go ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /bin/app .

FROM alpine:3.22
# ca-certificates: needed for TLS to a hosted database.
RUN apk add --no-cache ca-certificates && adduser -D -u 10001 app
COPY --from=build /bin/app /app
USER app
EXPOSE 8080
CMD ["/app"]

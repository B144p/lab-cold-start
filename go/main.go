package main

import (
	"context"
	"crypto/rand"
	"encoding/json"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
)

type item struct {
	ID   int    `json:"id"`
	Name string `json:"name"`
}

type health struct {
	App              string `json:"app"`
	BootID           string `json:"bootId"`
	ProcessStartedAt int64  `json:"processStartedAt"`
	DBStartAt        int64  `json:"dbStartAt"`
	DBReadyAt        int64  `json:"dbReadyAt"`
	ReadyAt          int64  `json:"readyAt"`
	Item             item   `json:"item"`
}

// processStartedAt asks the kernel when this process started, so runtime boot is
// counted too. /proc/uptime and starttime are both relative to the kernel boot;
// starttime is in ticks of 1/100 s.
func processStartedAt() (int64, error) {
	stat, err := os.ReadFile("/proc/self/stat")
	if err != nil {
		return 0, err
	}
	uptime, err := os.ReadFile("/proc/uptime")
	if err != nil {
		return 0, err
	}
	now := time.Now().UnixMilli()
	// The process name may contain spaces, so count fields after the last ")".
	fields := strings.Fields(string(stat[strings.LastIndexByte(string(stat), ')')+1:]))
	ticks, err := strconv.ParseInt(fields[19], 10, 64)
	if err != nil {
		return 0, err
	}
	up, err := strconv.ParseFloat(strings.Fields(string(uptime))[0], 64)
	if err != nil {
		return 0, err
	}
	return now - int64(up*1000) + ticks*10, nil
}

func main() {
	started, err := processStartedAt()
	if err != nil {
		log.Fatal(err)
	}
	id := make([]byte, 8)
	rand.Read(id)

	dbStartAt := time.Now().UnixMilli()
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	pool, err := pgxpool.New(ctx, os.Getenv("DATABASE_URL"))
	if err != nil {
		log.Fatalf("database config: %v", err)
	}
	if _, err := pool.Exec(ctx, "SELECT 1"); err != nil {
		log.Fatalf("database connect: %v", err)
	}
	info := health{
		App:              "go",
		BootID:           fmt.Sprintf("%x", id),
		ProcessStartedAt: started,
		DBStartAt:        dbStartAt,
		DBReadyAt:        time.Now().UnixMilli(),
	}

	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
		res := info
		err := pool.QueryRow(r.Context(), "SELECT id, name FROM item WHERE id = $1", 1).
			Scan(&res.Item.ID, &res.Item.Name)
		if err != nil {
			log.Printf("health: %v", err)
			http.Error(w, "database error", http.StatusInternalServerError)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(res)
	})

	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}
	listener, err := net.Listen("tcp", ":"+port)
	if err != nil {
		log.Fatal(err)
	}
	// Set before Serve, so no request can see a zero value.
	info.ReadyAt = time.Now().UnixMilli()
	log.Fatal(http.Serve(listener, mux))
}

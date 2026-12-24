use std::time::{Duration, SystemTime, UNIX_EPOCH};

use axum::{Json, Router, extract::State, http::StatusCode, routing::get};
use serde::Serialize;
use sqlx::{PgPool, postgres::PgPoolOptions};

#[derive(Clone, Serialize, sqlx::FromRow)]
struct Item {
    id: i32,
    name: String,
}

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
struct BootInfo {
    app: &'static str,
    boot_id: String,
    process_started_at: u64,
    db_start_at: u64,
    db_ready_at: u64,
    ready_at: u64,
}

#[derive(Serialize)]
struct Health {
    #[serde(flatten)]
    info: BootInfo,
    item: Item,
}

fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .expect("clock is before 1970")
        .as_millis() as u64
}

// Asks the kernel when this process started, so runtime boot is counted too.
// /proc/uptime and starttime are both relative to the kernel boot; starttime is
// in ticks of 1/100 s.
fn process_started_at() -> u64 {
    let stat = std::fs::read_to_string("/proc/self/stat").expect("read /proc/self/stat");
    let uptime = std::fs::read_to_string("/proc/uptime").expect("read /proc/uptime");
    let now = now_ms();
    // The process name may contain spaces, so count fields after the last ")".
    let ticks: u64 = stat[stat.rfind(')').expect("no )") + 2..]
        .split(' ')
        .nth(19)
        .and_then(|v| v.parse().ok())
        .expect("no starttime");
    let up: f64 = uptime
        .split(' ')
        .next()
        .and_then(|v| v.parse().ok())
        .expect("no uptime");
    now - (up * 1000.0) as u64 + ticks * 10
}

async fn health(
    State((pool, info)): State<(PgPool, BootInfo)>,
) -> Result<Json<Health>, StatusCode> {
    let item = sqlx::query_as::<_, Item>("SELECT id, name FROM item WHERE id = $1")
        .bind(1_i32)
        .fetch_one(&pool)
        .await
        .map_err(|e| {
            eprintln!("health: {e}");
            StatusCode::INTERNAL_SERVER_ERROR
        })?;
    Ok(Json(Health { info, item }))
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let process_started_at = process_started_at();
    let db_start_at = now_ms();
    let pool = PgPoolOptions::new()
        .acquire_timeout(Duration::from_secs(60))
        .connect(&std::env::var("DATABASE_URL")?)
        .await?;
    sqlx::query("SELECT 1").execute(&pool).await?;
    let db_ready_at = now_ms();

    let port = std::env::var("PORT").unwrap_or_else(|_| "8080".into());
    let listener = tokio::net::TcpListener::bind(format!("0.0.0.0:{port}")).await?;
    let info = BootInfo {
        app: "rust",
        boot_id: uuid::Uuid::new_v4().simple().to_string(),
        process_started_at,
        db_start_at,
        db_ready_at,
        ready_at: now_ms(),
    };
    let router = Router::new()
        .route("/health", get(health))
        .with_state((pool, info));
    axum::serve(listener, router).await?;
    Ok(())
}

mod fsm;
mod net_check;

use anyhow::{Context, Result};
use chrono::{DateTime, Utc};
use fsm::{LaneControllerFsm, LaneEvent};
use net_check::check_tcp_endpoint;
use serde::Serialize;
use std::fs::{create_dir_all, OpenOptions};
use std::io::Write;
use std::net::TcpListener;
use std::path::PathBuf;
use uuid::Uuid;

#[derive(Serialize)]
struct TelemetryRecord {
    event_id: String,
    timestamp: String,
    lane_id: String,
    device: String,
    status: String,
    state: String,
    latency_ms: Option<u64>,
    error_code: Option<String>,
}

fn enum_to_json_string<T: Serialize>(value: T) -> String {
    match serde_json::to_value(value) {
        Ok(serde_json::Value::String(s)) => s,
        Ok(other) => other.to_string().trim_matches('"').to_string(),
        Err(_) => "UNKNOWN".to_string(),
    }
}

fn record_from_fsm<D: Serialize, S: Serialize, St: Serialize>(
    timestamp: DateTime<Utc>,
    lane_id: String,
    device: D,
    status: S,
    state: St,
    latency_ms: u64,
    error_code: Option<String>,
) -> TelemetryRecord {
    TelemetryRecord {
        event_id: Uuid::new_v4().to_string(),
        timestamp: timestamp.to_rfc3339(),
        lane_id,
        device: enum_to_json_string(device),
        status: enum_to_json_string(status),
        state: enum_to_json_string(state),
        latency_ms: Some(latency_ms),
        error_code,
    }
}

fn write_record(file: &mut std::fs::File, record: &TelemetryRecord) -> Result<()> {
    let line = serde_json::to_string(record).context("Gagal serialisasi JSON telemetri")?;
    writeln!(file, "{}", line).context("Gagal menulis baris ke telemetry.jsonl")?;
    println!("Tersimpan: {}", line);
    Ok(())
}

/// Menyiapkan dummy listener lokal agar LANE-01 bisa terdeteksi UP saat demo offline.
fn start_dummy_gateway() -> Option<(String, TcpListener)> {
    let listener = TcpListener::bind("127.0.0.1:0").ok()?;
    let addr = listener.local_addr().ok()?.to_string();
    Some((addr, listener))
}

fn main() -> Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new("info")),
        )
        .init();

    // Path aman (tidak bergantung posisi direktori saat cargo run)
    let log_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .context("Folder root proyek tidak ditemukan")?
        .join("data")
        .join("telemetry.jsonl");

    // Kode latihan lama (dimatikan dengan // agar tetap tersimpan):
    // let log_path = PathBuf::from("../data/telemetry.jsonl");

    if let Some(parent) = log_path.parent() {
        create_dir_all(parent).context("Gagal membuat folder data")?;
    }

    let mut file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_path)
        .with_context(|| format!("Gagal membuka {}", log_path.display()))?;

    // Listener lokal disimpan di luar loop agar tetap aktif saat LANE-01 dicek
    let dummy_gateway = start_dummy_gateway();
    let lane1_target = dummy_gateway
        .as_ref()
        .map(|(addr, _)| addr.as_str())
        .unwrap_or("127.0.0.1:9");

    // --- Tahap 6 + Hybrid: Simulasi multi-lajur + cek jaringan ---
    let lanes = vec![
        ("LANE-01", lane1_target, false), // lajur sehat (gateway lokal aktif, tanpa fault_cycle)
        ("LANE-02", "127.0.0.1:9", true),  // lajur gangguan (timeout + fault_cycle)
    ];

    for (lane_id, target_addr, run_fault) in lanes {
        let net = check_tcp_endpoint(target_addr, 250);
        let net_status = if net.reachable {
            "UP"
        } else if net.latency_ms < 250 {
            "DEGRADED"
        } else {
            "DOWN"
        };

        write_record(
            &mut file,
            &TelemetryRecord {
                event_id: Uuid::new_v4().to_string(),
                timestamp: Utc::now().to_rfc3339(),
                lane_id: lane_id.to_string(),
                device: "NET_GATEWAY".to_string(),
                status: net_status.to_string(),
                state: if net.reachable {
                    "Online".to_string()
                } else {
                    "Unreachable".to_string()
                },
                latency_ms: Some(net.latency_ms),
                error_code: net.error_code.clone(),
            },
        )?;

        let mut fsm = LaneControllerFsm::new(lane_id, Utc::now());

        let normal_cycle = vec![
            LaneEvent::Loop1Triggered,
            LaneEvent::CardValid,
            LaneEvent::GateCmdOpen,
            LaneEvent::Loop2Cleared,
            LaneEvent::GateClosed,
        ];

        for event in normal_cycle {
            if let Some(telemetry) = fsm.transition(event, Utc::now()) {
                let record = record_from_fsm(
                    telemetry.timestamp,
                    telemetry.lane_id,
                    telemetry.device,
                    telemetry.status,
                    telemetry.state,
                    if lane_id == "LANE-01" { 38 } else { 72 },
                    telemetry.error_code,
                );
                write_record(&mut file, &record)?;
            }
        }

        if let Some(telemetry) = fsm.settle_to_idle(Utc::now()) {
            let record = record_from_fsm(
                telemetry.timestamp,
                telemetry.lane_id,
                telemetry.device,
                telemetry.status,
                telemetry.state,
                28,
                telemetry.error_code,
            );
            write_record(&mut file, &record)?;
        }

        if run_fault {
            let fault_cycle = vec![
                LaneEvent::Loop1Triggered,
                LaneEvent::CardValid,
                LaneEvent::GateCmdOpen,
                LaneEvent::Loop2Stuck {
                    stuck_seconds: 45,
                    threshold_seconds: 30,
                },
                LaneEvent::OperatorReset,
            ];

            for event in fault_cycle {
                if let Some(telemetry) = fsm.transition(event, Utc::now()) {
                    let record = record_from_fsm(
                        telemetry.timestamp,
                        telemetry.lane_id,
                        telemetry.device,
                        telemetry.status,
                        telemetry.state,
                        260,
                        telemetry.error_code,
                    );
                    write_record(&mut file, &record)?;
                }
            }
        }
    }

    drop(dummy_gateway);
    Ok(())

    // --- Kode latihan Tahap 5 (dimatikan dengan //) ---
    // let mut fsm = LaneControllerFsm::new("LANE-01", Utc::now());
    //
    // // Simulasi 1: kendaraan lewat normal sampai palang tertutup
    // let normal_cycle = vec![
    //     LaneEvent::Loop1Triggered,
    //     LaneEvent::CardValid,
    //     LaneEvent::GateCmdOpen,
    //     LaneEvent::Loop2Cleared,
    //     LaneEvent::GateClosed,
    // ];
    //
    // for event in normal_cycle {
    //     if let Some(telemetry) = fsm.transition(event, Utc::now()) {
    //         let line = serde_json::to_string(&telemetry).expect("Gagal serialisasi JSON");
    //         writeln!(file, "{}", line).expect("Gagal menulis ke file log");
    //         println!("Tersimpan: {}", line);
    //     }
    // }
    //
    // if let Some(telemetry) = fsm.settle_to_idle(Utc::now()) {
    //     let line = serde_json::to_string(&telemetry).expect("Gagal serialisasi JSON");
    //     writeln!(file, "{}", line).expect("Gagal menulis ke file log");
    //     println!("Tersimpan: {}", line);
    // }
    //
    // // Simulasi 2: kendaraan masuk, lalu Loop 2 macet, lalu di-reset teknisi
    // let fault_cycle = vec![
    //     LaneEvent::Loop1Triggered,
    //     LaneEvent::CardValid,
    //     LaneEvent::GateCmdOpen,
    //     LaneEvent::Loop2Stuck {
    //         stuck_seconds: 45,
    //         threshold_seconds: 30,
    //     },
    //     LaneEvent::OperatorReset,
    // ];
    //
    // for event in fault_cycle {
    //     if let Some(telemetry) = fsm.transition(event, Utc::now()) {
    //         let line = serde_json::to_string(&telemetry).expect("Gagal serialisasi JSON");
    //         writeln!(file, "{}", line).expect("Gagal menulis ke file log");
    //         println!("Tersimpan: {}", line);
    //     }
    // }
}
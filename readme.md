
## 🚦 Toll Lane Telemetry & Diagnostics — Developer Guide

Dokumentasi teknis untuk `toll-lane-telemetry-rs-py` (fase **Hybrid**: `anyhow`, `tracing-subscriber`, `uuid` aktif; `tokio` & `rusqlite` ditahan pada manifest untuk branch *Full Edge Daemon*).

<img width="1909" height="921" alt="Cuplikan layar 2026-05-11 010401" src="Screenshot 2026-12-24 135907.png" />

## 🧱 Peran Sistem & Status Arsitektur

  * **Core Engine & Simulator Perangkat Keras (`rust-engine/`)**
  🛠️ **Target rencana:** Daemon latar belakang di *Lane Controller* dengan `tokio` (probe TCP/ping paralel), `enum` state machine transaksi gardu, dan penyimpanan SQLite (WAL) / JSONL atau REST API lokal.
  ✅ **Status saat ini (Hybrid):** Sinkron/multi-lajur (`main.rs`, `fsm.rs`, `net_check.rs`) dengan `anyhow`, `tracing-subscriber`, dan `uuid` aktif; append-only log ke `data/telemetry.jsonl`. `tokio` dan `rusqlite` masih ditahan/dikomentari di `Cargo.toml` agar kompilasi bebas *warning* `unused dependency`.
  * **Dashboard Diagnostik & Analisis Gangguan (`py-dashboard/`)**
   🔮 **Target rencana:** Alat bantu teknisi (*preventive maintenance* & *troubleshooting*) berbasis Streamlit (atau FastAPI + Jinja2) untuk membaca log/SQLite, menghitung uptime per jendela waktu, dan memetakan `error_code` ke `diagnostics/playbook.json`.
  * **Status saat ini:** Streamlit (`app.py`) dengan filter sidebar, kontrol unduh/backup ke `data/backups/`/reset log, *cache* berbasis `mtime_ns`, `@st.fragment(run_every=3)` untuk meredam *glitch live poll*, dan grafik latensi Altair (garis tren + ambang `250 ms` + titik anomali).


## 🛣️ Struktur Repositori (Rencana vs Aktual)

### Struktur Target Rencana

```text
toll-lane-telemetry-rs-py/
├── shared/
│   └── telemetry_schema.json      # Referensi skema event, status, dan kode error
├── rust-engine/
│   ├── Cargo.toml
│   └── src/
│       ├── main.rs                # Entry point daemon + simulator
│       ├── config.rs              # Konfigurasi lajur, IP, interval, mode
│       ├── probe.rs               # TCP/ping health check paralel (tokio)
│       ├── fsm.rs                 # State machine transaksi gardu
│       ├── storage.rs             # Writer SQLite / JSONL + ring buffer
│       └── api.rs                 # Endpoint REST/socket lokal (opsional)
├── py-dashboard/
│   ├── requirements.txt
│   └── app.py                     # Streamlit (atau FastAPI + Jinja2)
└── diagnostics/
    └── playbook.json              # Pemetaan kode error -> langkah perbaikan fisik
---

---

## 🗂️ Struktur Aktual Repositori

toll-lane-telemetry-rs-py/
├── data/
│   ├── backups/                   # Arsip backup lokal (di-ignore di Git)
│   ├── sample_telemetry.jsonl     # Contoh data awal
│   └── telemetry.jsonl            # Log aktif output Rust
├── diagnostics/
│   └── playbook.json
├── py-dashboard/
│   ├── .venv/                     # Virtual env lokal (di-ignore di Git)
│   ├── app.py
│   └── requirements.txt
├── rust-engine/
│   ├── Cargo.toml
│   ├── Cargo.lock
│   └── src/
│       ├── fsm.rs
│       ├── main.rs
│       └── net_check.rs           # Pengganti awal probe.rs pada fase Hybrid
├── shared/
│   └── telemetry_schema.json
├── .gitignore
└── README.md

---

## ⚙️ Setup & Eksekusi

🚀 Rust Engine

Bash
cd rust-engine
cargo run

> Target: bebas warning unused dependency pada profil Hybrid (pastikan rusqlite & tokio dikomentari di Cargo.toml hingga masuk branch Full Edge).


🖥️ Python Dashboard

Bash

cd py-dashboard
python -m venv .venv
# Aktifkan .venv sesuai OS
pip install -r requirements.txt
cd ..
streamlit run py-dashboard/app.py

---

## 📄 Prasyarat & Dependensi

* **Sistem:** Rust toolchain (`rustc`, `cargo` via `rustup`), Python `3.10+` (`pip` / `venv`), dan SQLite3 CLI (opsional untuk inspeksi).
* **Rust (`rust-engine/Cargo.toml`):**
  * **Aktif (Hybrid):** `anyhow`, `chrono`, `serde`, `serde_json`, `tracing-subscriber`, `uuid`.
  * **Target Full Edge (ditahan sementara):** `tokio` (`rt-multi-thread`, `macros`, `net`, `time`, `sync`), `rusqlite` (`bundled` / `sqlx`), `axum` (opsional), `thiserror`.
* **Python (`py-dashboard/requirements.txt`):** `streamlit`, `pandas`, `altair` (opsional lanjutan: `fastapi`, `uvicorn`, `jinja2`, `httpx` / `requests`, `pydantic`).

---

## 📌 Logika Inti Core Engine

### Konkurensi & Isolasi per Lajur

* Pisahkan jalur telemetri periodik (tiap $N$ detik) dari jalur transaksi/simulator, lalu kirim lewat `mpsc` channel ke satu *writer task* untuk mencegah *lock contention* pada SQLite.
* Gunakan *timeout* ketat per perangkat/lajur agar *hang* pada IP Camera LPR tidak memblokir *heartbeat* Barrier Gate.

### State Machine Transaksi Gardu (`enum LaneState`)

```text
Idle
  └─[Loop1Triggered]──────► Loop1Active
                                └─[CardValid]─────────► CardValidated
                                                          └─[GateCmdOpen]────► GateOpen
                                                                                ├─[Loop2Cleared]──► Loop2Cleared
                                                                                │                     └─[GateClosed]─► Idle
                                                                                └─[Timeout]─────► Fault(ERR_GATE_TIMEOUT)

AnyActiveState
  └─[Loop2Stuck > T_max]──► Fault(ERR_LOOP2_STUCK)

---

## 🧭 Roadmap Lanjutan (Full Edge Branch)

1. Migrasi net_check & orkestrasi multi-lajur ke tokio (async polling + graceful shutdown).

2. Integrasi rusqlite sebagai indeks riwayat/uptime lokal paralel dengan arsip JSONL.

3. Penambahan test unit untuk transisi FSM & validasi schema JSONL di CI.

---

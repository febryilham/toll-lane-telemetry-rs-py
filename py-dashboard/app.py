import json
from datetime import datetime
from pathlib import Path
import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Toll Lane Telemetry — Prototipe Diagnostik",
    page_icon="🚦",
    layout="wide",
)

st.markdown(
    """
    <style>
        [data-testid="stAppViewContainer"] {
            background: radial-gradient(circle at 12% 18%, rgba(14, 165, 233, 0.14), transparent 36%),
                        radial-gradient(circle at 88% 12%, rgba(16, 185, 129, 0.11), transparent 38%),
                        linear-gradient(135deg, #070b14 0%, #0b1220 55%, #09131d 100%);
            background-size: 140% 140%;
            background-position: 20% 20%;
        }

        .icon-float {
            display: inline-block;
            animation: iconFloat 3.6s ease-in-out infinite;
            will-change: transform;
        }
        @keyframes iconFloat {
            0%, 100% { transform: translateY(0px); }
            50%      { transform: translateY(-3px); }
        }

        .kpi-card, .lane-card {
            background: rgba(15, 23, 42, 0.72);
            border: 1px solid rgba(148, 163, 184, 0.22);
            border-radius: 14px;
            padding: 14px 16px;
            transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;
        }
        .kpi-card:hover, .lane-card:hover {
            transform: translateY(-2px);
            border-color: rgba(56, 189, 248, 0.55);
            box-shadow: 0 10px 24px rgba(2, 6, 23, 0.45);
        }
        .kpi-label { font-size: 0.82rem; color: #94a3b8; }
        .kpi-value { font-size: 1.45rem; font-weight: 700; color: #f8fafc; margin-top: 4px; }

        .badge-ok, .badge-err {
            display: inline-block;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 700;
            transition: transform 0.2s ease, filter 0.2s ease;
        }
        .badge-ok {
            background: rgba(16, 185, 129, 0.16);
            color: #34d399;
            border: 1px solid rgba(52, 211, 153, 0.45);
        }
        .badge-err {
            background: rgba(248, 113, 113, 0.16);
            color: #f87171;
            border: 1px solid rgba(248, 113, 113, 0.5);
            animation: errPulse 2s ease-in-out infinite;
        }
        @keyframes errPulse {
            0%, 100% { box-shadow: 0 0 0 0 rgba(248, 113, 113, 0.32); }
            50%      { box-shadow: 0 0 0 7px rgba(248, 113, 113, 0); }
        }

        div.stButton > button {
            border-radius: 10px;
            border: 1px solid rgba(148, 163, 184, 0.28);
            transition: transform 0.14s ease, border-color 0.2s ease, box-shadow 0.2s ease;
        }
        div.stButton > button:hover {
            transform: translateY(-1px);
            border-color: rgba(56, 189, 248, 0.7);
            box-shadow: 0 6px 18px rgba(14, 165, 233, 0.2);
        }
        div.stButton > button:active { transform: scale(0.97); }

        [data-testid="stExpander"] {
            border-radius: 12px;
            border: 1px solid rgba(148, 163, 184, 0.22);
            background: rgba(15, 23, 42, 0.68);
            overflow: hidden;
        }
        [data-testid="stExpanderDetails"] {
            animation: expanderReveal 0.24s ease-out;
        }
        @keyframes expanderReveal {
            from { opacity: 0; transform: translateY(-4px); }
            to   { opacity: 1; transform: translateY(0); }
        }
    </style>
    """,
    unsafe_allow_html=True,
)

FOLDER_UTAMA = Path(__file__).resolve().parent.parent
LOKASI_PANDUAN = FOLDER_UTAMA / "diagnostics" / "playbook.json"
LOKASI_LOG = FOLDER_UTAMA / "data" / "telemetry.jsonl"


@st.cache_data(show_spinner=False)
def muat_panduan_perbaikan(lokasi_str: str, mtime_ns: int) -> dict:
    lokasi = Path(lokasi_str)
    if not lokasi.exists():
        return {}
    return json.loads(lokasi.read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def muat_catatan_telemetri(lokasi_str: str, mtime_ns: int) -> tuple[list[dict], list[str]]:
    lokasi = Path(lokasi_str)
    if not lokasi.exists():
        return [], []
    daftar, peringatan = [], []
    for nomor_baris, baris in enumerate(lokasi.read_text(encoding="utf-8").splitlines(), start=1):
        teks = baris.strip()
        if not teks:
            continue
        try:
            daftar.append(json.loads(teks))
        except json.JSONDecodeError as err:
            peringatan.append(f"Baris {nomor_baris} dilewati (JSON tidak valid): {err}")
    return daftar, peringatan


def render_sidebar_filter(catatan: list[dict]) -> tuple[str, str]:
    st.sidebar.header("Filter Telemetri")
    if not catatan:
        st.sidebar.caption("Belum ada data log.")
        return "Semua Lajur", "Semua Kode"

    df_awal = pd.DataFrame(catatan)
    opsi_lane = ["Semua Lajur"]
    if "lane_id" in df_awal.columns:
        opsi_lane.extend(sorted(df_awal["lane_id"].dropna().astype(str).unique().tolist()))

    opsi_error = ["Semua Kode", "Tanpa Error (Normal)"]
    if "error_code" in df_awal.columns:
        opsi_error.extend(sorted(df_awal["error_code"].dropna().astype(str).unique().tolist()))

    pilih_lane = st.sidebar.selectbox("Lajur (`lane_id`)", options=opsi_lane, index=0, key="filter_lane")
    pilih_error = st.sidebar.selectbox("Kode Error (`error_code`)", options=opsi_error, index=0, key="filter_error")
    return pilih_lane, pilih_error


def terapkan_filter(catatan: list[dict], pilih_lane: str, pilih_error: str) -> pd.DataFrame:
    df_hasil = pd.DataFrame(catatan)
    if df_hasil.empty:
        return df_hasil
    total_awal = len(df_hasil)
    if pilih_lane != "Semua Lajur" and "lane_id" in df_hasil.columns:
        df_hasil = df_hasil[df_hasil["lane_id"].astype(str) == pilih_lane]
    if "error_code" in df_hasil.columns:
        if pilih_error == "Tanpa Error (Normal)":
            df_hasil = df_hasil[df_hasil["error_code"].isna()]
        elif pilih_error != "Semua Kode":
            df_hasil = df_hasil[df_hasil["error_code"].astype(str) == pilih_error]
    st.sidebar.caption(f"Menampilkan {len(df_hasil)} dari {total_awal} baris log")
    return df_hasil.reset_index(drop=True)


def render_sidebar_kontrol(lokasi_log: Path) -> None:
    st.sidebar.divider()
    st.sidebar.subheader("Kontrol Uji Ulang")

    ada_file = lokasi_log.exists()
    isi_log = lokasi_log.read_text(encoding="utf-8") if ada_file else ""
    punya_isi = bool(isi_log.strip())
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    st.sidebar.download_button(
        label="Unduh telemetry.jsonl",
        data=isi_log.encode("utf-8"),
        file_name=f"telemetry_backup_{stamp}.jsonl",
        mime="application/jsonl",
        disabled=not punya_isi,
        use_container_width=True,
    )

    if st.sidebar.button("Simpan backup ke folder data", disabled=not punya_isi, use_container_width=True):
        folder_backup = lokasi_log.parent / "backups"
        folder_backup.mkdir(parents=True, exist_ok=True)
        target_backup = folder_backup / f"telemetry_{stamp}.jsonl"
        target_backup.write_text(isi_log, encoding="utf-8")
        st.sidebar.success(f"Tersimpan: `data/backups/{target_backup.name}`")

    konfirmasi_hapus = st.sidebar.checkbox("Saya yakin ingin mengosongkan log", value=False, key="konfirmasi_hapus_log")
    if st.sidebar.button("Hapus isi telemetry.jsonl", disabled=not (konfirmasi_hapus and punya_isi), use_container_width=True):
        lokasi_log.parent.mkdir(parents=True, exist_ok=True)
        lokasi_log.write_text("", encoding="utf-8")
        st.session_state["konfirmasi_hapus_log"] = False
        st.sidebar.success("Isi `data/telemetry.jsonl` sudah dikosongkan.")
        st.rerun()


def render_grafik_latensi(df: pd.DataFrame) -> None:
    st.markdown("### Riwayat Latensi (`latency_ms`)")
    if "latency_ms" not in df.columns:
        st.info("Kolom `latency_ms` belum tersedia pada log saat ini.")
        return

    df_lat = df.copy()
    df_lat["latency_ms"] = pd.to_numeric(df_lat["latency_ms"], errors="coerce")
    df_lat["seq"] = range(1, len(df_lat) + 1)
    df_lat_valid = df_lat.dropna(subset=["latency_ms"])

    if df_lat_valid.empty:
        st.info("Belum ada nilai `latency_ms` numerik di `data/telemetry.jsonl`.")
        return

    m1, m2, m3 = st.columns(3)
    m1.metric("Rata-rata Latensi", f"{df_lat_valid['latency_ms'].mean():.1f} ms")
    m2.metric("Latensi Maksimum", f"{df_lat_valid['latency_ms'].max():.0f} ms")
    m3.metric("Sampel Tercatat", str(len(df_lat_valid)))

    color_enc = alt.Color("lane_id:N", title="Lajur") if "lane_id" in df_lat_valid.columns else alt.value("#38bdf8")
    lines = (
        alt.Chart(df_lat_valid)
        .mark_line(interpolate="linear", strokeWidth=2.5)
        .encode(
            x=alt.X("seq:Q", title="Urutan Event"),
            y=alt.Y("latency_ms:Q", title="Latency (ms)"),
            color=color_enc,
            tooltip=[c for c in ["timestamp", "lane_id", "device", "status", "latency_ms", "error_code"] if c in df_lat_valid.columns],
        )
    )
    threshold = alt.Chart(pd.DataFrame({"y": [250]})).mark_rule(strokeDash=[5, 5], color="#ef4444").encode(y="y:Q")
    layers = [lines, threshold]

    if "error_code" in df_lat_valid.columns:
        anomali = df_lat_valid[df_lat_valid["error_code"].notna() | (df_lat_valid["latency_ms"] >= 250)]
        if not anomali.empty:
            points = (
                alt.Chart(anomali)
                .mark_circle(size=75, color="#ef4444")
                .encode(x="seq:Q", y="latency_ms:Q", tooltip=[c for c in ["lane_id", "device", "error_code", "latency_ms"] if c in anomali.columns])
            )
            layers.append(points)

    st.altair_chart(alt.layer(*layers).properties(height=270), use_container_width=True)


def render_panel_utama(catatan: list[dict], peringatan: list[str], playbook: dict, pilih_lane: str, pilih_error: str) -> None:
    for msg in peringatan:
        st.warning(msg)

    if not catatan:
        st.info("Belum ada data di `data/telemetry.jsonl`. Jalankan `cargo run` di folder `rust-engine` untuk menghasilkan log.")
        return

    df = terapkan_filter(catatan, pilih_lane, pilih_error)
    if df.empty:
        st.warning("Tidak ada baris log yang cocok dengan kombinasi filter di sidebar.")
        return

    total_event = len(df)
    total_anomali = int(df["error_code"].notna().sum()) if "error_code" in df.columns else 0
    jumlah_lajur = int(df["lane_id"].nunique()) if "lane_id" in df.columns else 0
    waktu_terakhir = str(df["timestamp"].iloc[-1]) if "timestamp" in df.columns else "-"

    k1, k2, k3, k4 = st.columns(4)
    for box, label, val in [
        (k1, "Total Event", str(total_event)),
        (k2, "Anomali Tercatat", str(total_anomali)),
        (k3, "Lajur Terpantau", str(jumlah_lajur)),
        (k4, "Update Terakhir", waktu_terakhir[:19].replace("T", " ")),
    ]:
        box.markdown(f'<div class="kpi-card"><div class="kpi-label">{label}</div><div class="kpi-value">{val}</div></div>', unsafe_allow_html=True)

    st.markdown("### Status Lajur")
    lanes = sorted(df["lane_id"].dropna().unique()) if "lane_id" in df.columns else []
    cols = st.columns(len(lanes) if lanes else 1)

    for col, lane_id in zip(cols, lanes):
        sub = df[df["lane_id"] == lane_id]
        last = sub.iloc[-1]
        status = str(last.get("status", "UNKNOWN")).upper()
        uptime = (sub["status"].astype(str).str.upper() == "UP").mean() * 100
        badge = '<span class="badge-ok">SEHAT · UP</span>' if status == "UP" else f'<span class="badge-err">GANGGUAN · {status}</span>'
        col.markdown(
            f"""
            <div class="lane-card">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                    <strong style="font-size:1.15rem;">{lane_id}</strong>{badge}
                </div>
                <div style="margin-top:10px;font-size:1.4rem;font-weight:700;">{uptime:.1f}% <span style="font-size:0.85rem;color:#9ca3af;font-weight:400;">uptime log</span></div>
                <div style="margin-top:6px;font-size:0.85rem;color:#cbd5e1;">
                    Device: <code>{last.get("device", "-")}</code> · State: <code>{last.get("state", "-")}</code>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    render_grafik_latensi(df)

    st.markdown("### Playbook Diagnostik & Perbaikan Fisik")
    gangguan = df[df["error_code"].notna()].copy() if "error_code" in df.columns else pd.DataFrame()
    if gangguan.empty:
        st.success("Tidak ada kode error aktif pada log saat ini.")
    else:
        for _, baris in gangguan.iterrows():
            kode = str(baris["error_code"])
            lane = baris.get("lane_id", "-")
            ts = str(baris.get("timestamp", "-"))[:19].replace("T", " ")
            panduan = playbook.get(kode)
            with st.expander(f"[{lane}] {kode} — {ts}", expanded=True):
                if panduan:
                    st.markdown(f"**{panduan.get('title', kode)}** · Severity: `{panduan.get('severity', '-')}`")
                    for langkah in panduan.get("checks", []):
                        st.markdown(f"- {langkah}")
                else:
                    st.warning(f"Kode `{kode}` belum terdaftar di `diagnostics/playbook.json`.")

    with st.expander("Log Mentah (JSONL → Tabel)"):
        st.dataframe(df, use_container_width=True, hide_index=True)


# Header + kontrol presentasi
col_judul, col_aksi = st.columns([4, 1.4])
with col_judul:
    st.markdown('<h1><span class="icon-float">🚦</span> Toll Lane Telemetry & Diagnostics</h1>', unsafe_allow_html=True)
    st.caption("Sumber aktif: `data/telemetry.jsonl` (output mesin Rust)")
with col_aksi:
    st.write("")
    live_mode = st.toggle("Live poll (3s)", value=False)
    if st.button("Refresh sekarang", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

log_mtime = LOKASI_LOG.stat().st_mtime_ns if LOKASI_LOG.exists() else 0
pb_mtime = LOKASI_PANDUAN.stat().st_mtime_ns if LOKASI_PANDUAN.exists() else 0
catatan_awal, peringatan_awal = muat_catatan_telemetri(str(LOKASI_LOG), log_mtime)
playbook_awal = muat_panduan_perbaikan(str(LOKASI_PANDUAN), pb_mtime)

pilih_lane, pilih_error = render_sidebar_filter(catatan_awal)
render_sidebar_kontrol(LOKASI_LOG)


def _render_konten_terkini() -> None:
    cur_log_mtime = LOKASI_LOG.stat().st_mtime_ns if LOKASI_LOG.exists() else 0
    cur_pb_mtime = LOKASI_PANDUAN.stat().st_mtime_ns if LOKASI_PANDUAN.exists() else 0
    catatan, peringatan = muat_catatan_telemetri(str(LOKASI_LOG), cur_log_mtime)
    playbook = muat_panduan_perbaikan(str(LOKASI_PANDUAN), cur_pb_mtime)
    render_panel_utama(catatan, peringatan, playbook, pilih_lane, pilih_error)


if live_mode and hasattr(st, "fragment"):
    @st.fragment(run_every=3)
    def _live_panel() -> None:
        _render_konten_terkini()

    _live_panel()
else:
    _render_konten_terkini()
    if live_mode:
        import time

        time.sleep(3)
        st.rerun()
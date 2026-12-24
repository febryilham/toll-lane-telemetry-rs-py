use std::net::{SocketAddr, TcpStream};
use std::time::{Duration, Instant};

#[derive(Debug, Clone)]
pub struct NetCheckResult {
    pub reachable: bool,
    pub latency_ms: u64,
    pub error_code: Option<String>,
}

/// Cek koneksi TCP singkat ke target (mis. gateway/server tol).
/// Jika gagal/timeout, mengembalikan error_code yang konsisten untuk playbook.
pub fn check_tcp_endpoint(addr_str: &str, timeout_ms: u64) -> NetCheckResult {
    let start = Instant::now();
    let addr: Result<SocketAddr, _> = addr_str.parse();

    let Ok(addr) = addr else {
        return NetCheckResult {
            reachable: false,
            latency_ms: start.elapsed().as_millis() as u64,
            error_code: Some("ERR_NET_CONFIG".to_string()),
        };
    };

    match TcpStream::connect_timeout(&addr, Duration::from_millis(timeout_ms)) {
        Ok(_) => NetCheckResult {
            reachable: true,
            latency_ms: start.elapsed().as_millis() as u64,
            error_code: None,
        },
        Err(_) => NetCheckResult {
            reachable: false,
            latency_ms: start.elapsed().as_millis() as u64,
            error_code: Some("ERR_NET_TIMEOUT".to_string()),
        },
    }
}
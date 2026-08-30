// Free-port discovery for the FastAPI sidecar.
// Starts at a base port and increments until a bind succeeds, or returns
// the first port that responds to /healthz on localhost.
use std::net::TcpListener;
use std::time::Duration;

pub fn find_free_port(base: u16, max_tries: u16) -> Option<u16> {
    for offset in 0..max_tries {
        let port = base + offset;
        if TcpListener::bind(("127.0.0.1", port)).is_ok() {
            return Some(port);
        }
    }
    None
}

pub fn wait_health(url: &str, timeout_secs: u64) -> bool {
    let deadline = std::time::Instant::now() + Duration::from_secs(timeout_secs);
    while std::time::Instant::now() < deadline {
        if let Ok(resp) = ureq_get(url) {
            if resp {
                return true;
            }
        }
        std::thread::sleep(Duration::from_millis(200));
    }
    false
}

fn ureq_get(url: &str) -> Result<bool, ()> {
    let agent = ureq_minimal();
    match agent.get(url).timeout(Duration::from_millis(800)).call() {
        Ok(r) => Ok((200..300).contains(&r.status())),
        Err(_) => Ok(false),
    }
}

fn ureq_minimal() -> ureq::Agent {
    ureq::AgentBuilder::new()
        .timeout(Duration::from_secs(1))
        .build()
}

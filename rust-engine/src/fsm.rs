use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

pub const SCHEMA_VERSION: &str = "1.0.0";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum LaneState {
    Idle,
    Loop1Active,
    CardValidated,
    GateOpen,
    Loop2Cleared,
    GateClosed,
    Fault,
}

impl LaneState {
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Idle => "Idle",
            Self::Loop1Active => "Loop1Active",
            Self::CardValidated => "CardValidated",
            Self::GateOpen => "GateOpen",
            Self::Loop2Cleared => "Loop2Cleared",
            Self::GateClosed => "GateClosed",
            Self::Fault => "Fault",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Device {
    EtollReader,
    LprCamera,
    BarrierGate,
    Loop1,
    Loop2,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum DeviceStatus {
    UP,
    DOWN,
    DEGRADED,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum EventType {
    DeviceCheck,
    StateTransition,
    Anomaly,
}

#[derive(Debug, Clone)]
pub enum LaneEvent {
    Loop1Triggered,
    CardValid,
    GateCmdOpen,
    Loop2Cleared,
    GateClosed,
    Loop2Stuck {
        stuck_seconds: u64,
        threshold_seconds: u64,
    },
    OperatorReset,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TelemetryEvent {
    pub schema_version: String,
    pub event_type: EventType,
    pub timestamp: DateTime<Utc>,
    pub lane_id: String,
    pub device: Device,
    pub state: LaneState,
    pub status: DeviceStatus,
    pub latency_ms: Option<u64>,
    pub error_code: Option<String>,
    pub details: Value,
}

pub struct LaneControllerFsm {
    pub lane_id: String,
    pub state: LaneState,
    pub state_entered_at: DateTime<Utc>,
    pub active_error: Option<String>,
}

impl LaneControllerFsm {
    pub fn new(lane_id: impl Into<String>, now: DateTime<Utc>) -> Self {
        Self {
            lane_id: lane_id.into(),
            state: LaneState::Idle,
            state_entered_at: now,
            active_error: None,
        }
    }

    pub fn settle_to_idle(&mut self, now: DateTime<Utc>) -> Option<TelemetryEvent> {
        if self.state != LaneState::GateClosed {
            return None;
        }
        let prev_state = self.state;
        self.state = LaneState::Idle;
        self.state_entered_at = now;

        Some(TelemetryEvent {
            schema_version: SCHEMA_VERSION.to_string(),
            event_type: EventType::StateTransition,
            timestamp: now,
            lane_id: self.lane_id.clone(),
            device: Device::BarrierGate,
            state: self.state,
            status: DeviceStatus::UP,
            latency_ms: None,
            error_code: None,
            details: json!({
                "from_state": prev_state.as_str(),
                "to_state": self.state.as_str(),
                "reason": "cycle_completed",
            }),
        })
    }

    pub fn transition(
        &mut self,
        event: LaneEvent,
        now: DateTime<Utc>,
    ) -> Option<TelemetryEvent> {
        let prev_state = self.state;

        match event {
            LaneEvent::Loop2Stuck {
                stuck_seconds,
                threshold_seconds,
            } => {
                self.state = LaneState::Fault;
                self.state_entered_at = now;
                self.active_error = Some("ERR_LOOP2_STUCK".to_string());

                return Some(TelemetryEvent {
                    schema_version: SCHEMA_VERSION.to_string(),
                    event_type: EventType::Anomaly,
                    timestamp: now,
                    lane_id: self.lane_id.clone(),
                    device: Device::Loop2,
                    state: self.state,
                    status: DeviceStatus::DOWN,
                    latency_ms: None,
                    error_code: Some("ERR_LOOP2_STUCK".to_string()),
                    details: json!({
                        "from_state": prev_state.as_str(),
                        "stuck_seconds": stuck_seconds,
                        "threshold_seconds": threshold_seconds,
                    }),
                });
            }
            LaneEvent::OperatorReset => {
                let prev_error = self.active_error.take();
                self.state = LaneState::Idle;
                self.state_entered_at = now;

                return Some(TelemetryEvent {
                    schema_version: SCHEMA_VERSION.to_string(),
                    event_type: EventType::StateTransition,
                    timestamp: now,
                    lane_id: self.lane_id.clone(),
                    device: Device::BarrierGate,
                    state: self.state,
                    status: DeviceStatus::UP,
                    latency_ms: None,
                    error_code: None,
                    details: json!({
                        "from_state": prev_state.as_str(),
                        "to_state": self.state.as_str(),
                        "reason": "operator_reset",
                        "cleared_error": prev_error,
                    }),
                });
            }
            _ => {}
        }

        let next = match (self.state, event) {
            (LaneState::Idle, LaneEvent::Loop1Triggered) => {
                Some((LaneState::Loop1Active, Device::Loop1))
            }
            (LaneState::Loop1Active, LaneEvent::CardValid) => {
                Some((LaneState::CardValidated, Device::EtollReader))
            }
            (LaneState::CardValidated, LaneEvent::GateCmdOpen) => {
                Some((LaneState::GateOpen, Device::BarrierGate))
            }
            (LaneState::GateOpen, LaneEvent::Loop2Cleared) => {
                Some((LaneState::Loop2Cleared, Device::Loop2))
            }
            (LaneState::Loop2Cleared, LaneEvent::GateClosed) => {
                Some((LaneState::GateClosed, Device::BarrierGate))
            }
            _ => None,
        };

        if let Some((next_state, device)) = next {
            self.state = next_state;
            self.state_entered_at = now;
            self.active_error = None;

            return Some(TelemetryEvent {
                schema_version: SCHEMA_VERSION.to_string(),
                event_type: EventType::StateTransition,
                timestamp: now,
                lane_id: self.lane_id.clone(),
                device,
                state: self.state,
                status: DeviceStatus::UP,
                latency_ms: None,
                error_code: None,
                details: json!({
                    "from_state": prev_state.as_str(),
                    "to_state": self.state.as_str(),
                }),
            });
        }

        None
    }
}
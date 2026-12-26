pub use crate::packets::{
    EVENT_BAT_HEATER_OFF, EVENT_BAT_HEATER_ON, EVENT_ECLIPSE_ENTER, EVENT_ECLIPSE_EXIT,
    EVENT_LIMIT_CLEARED, EVENT_LIMIT_RED, EVENT_LIMIT_YELLOW, EVENT_TANK_HEATER_OFF,
    EVENT_TANK_HEATER_ON, Event, SEV_INFO, SEV_RED, SEV_YELLOW,
};

pub const MAX_EVENTS_PER_TICK: usize = 8;
pub const EVENT_LOG_CAP: usize = 64;

pub const EMPTY_EVENT: Event = Event {
    tick: 0,
    utc_s: 0.0,
    event_id: 0,
    severity: 0,
    value: 0.0,
};

/// Fixed-size ring buffer storing the most recent onboard events (no heap).
pub struct EventLog {
    entries: [Event; EVENT_LOG_CAP],
    len: usize,
    head: usize,
}

impl Default for EventLog {
    fn default() -> Self {
        Self::new()
    }
}

impl EventLog {
    #[must_use]
    pub const fn new() -> Self {
        Self {
            entries: [EMPTY_EVENT; EVENT_LOG_CAP],
            len: 0,
            head: 0,
        }
    }

    pub fn push(&mut self, ev: Event) {
        self.entries[self.head] = ev;
        self.head = (self.head + 1) % EVENT_LOG_CAP;
        if self.len < EVENT_LOG_CAP {
            self.len += 1;
        }
    }

    pub fn extend(&mut self, events: &[Event]) {
        for &ev in events {
            self.push(ev);
        }
    }

    /// Copy stored events with 'utc_s >= since_utc_s' in chronological order into 'out'.
    /// Returns the number of events written.
    pub fn copy_since(&self, since_utc_s: f64, out: &mut [Event]) -> usize {
        let start = if self.len == EVENT_LOG_CAP {
            self.head
        } else {
            0
        };
        let mut written = 0;
        for i in 0..self.len {
            if written >= out.len() {
                break;
            }
            let ev = self.entries[(start + i) % EVENT_LOG_CAP];
            if ev.utc_s >= since_utc_s {
                out[written] = ev;
                written += 1;
            }
        }
        written
    }

    #[must_use]
    pub const fn len(&self) -> usize {
        self.len
    }

    #[must_use]
    pub const fn is_empty(&self) -> bool {
        self.len == 0
    }
}

/// Fixed-size batch of events emitted during a single tick (Copy, zero heap).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct TickEvents {
    tick: u64,
    utc_s: f64,
    items: [Event; MAX_EVENTS_PER_TICK],
    len: usize,
}

impl TickEvents {
    #[must_use]
    pub const fn new(tick: u64, utc_s: f64) -> Self {
        Self {
            tick,
            utc_s,
            items: [EMPTY_EVENT; MAX_EVENTS_PER_TICK],
            len: 0,
        }
    }

    pub fn push(&mut self, event_id: u16, severity: u8, value: f64) {
        if self.len < MAX_EVENTS_PER_TICK {
            self.items[self.len] = Event {
                tick: self.tick,
                utc_s: self.utc_s,
                event_id,
                severity,
                value,
            };
            self.len += 1;
        }
    }

    #[must_use]
    pub fn as_slice(&self) -> &[Event] {
        &self.items[..self.len]
    }

    #[must_use]
    pub const fn len(&self) -> usize {
        self.len
    }

    #[must_use]
    pub const fn is_empty(&self) -> bool {
        self.len == 0
    }
}

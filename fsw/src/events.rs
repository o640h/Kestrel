use crate::packets::Event;

pub const SEV_INFO: u8 = 0;
pub const SEV_YELLOW: u8 = 1;
pub const SEV_RED: u8 = 2;

pub const EVENT_ECLIPSE_ENTER: u16 = 1;
pub const EVENT_ECLIPSE_EXIT: u16 = 2;
pub const EVENT_BAT_HEATER_ON: u16 = 3;
pub const EVENT_BAT_HEATER_OFF: u16 = 4;
pub const EVENT_TANK_HEATER_ON: u16 = 5;
pub const EVENT_TANK_HEATER_OFF: u16 = 6;
pub const EVENT_LIMIT_YELLOW: u16 = 10;
pub const EVENT_LIMIT_RED: u16 = 11;
pub const EVENT_LIMIT_CLEARED: u16 = 12;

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

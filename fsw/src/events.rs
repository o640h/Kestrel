pub use crate::packets::{
    EVENT_BAT_HEATER_OFF, EVENT_BAT_HEATER_ON, EVENT_CMD_RECEIVED, EVENT_CMD_REJECTED,
    EVENT_ECLIPSE_ENTER, EVENT_ECLIPSE_EXIT, EVENT_FSW_RESTORED, EVENT_FSW_STARTED,
    EVENT_LIMIT_CLEARED, EVENT_LIMIT_RED, EVENT_LIMIT_YELLOW, EVENT_TANK_HEATER_OFF,
    EVENT_TANK_HEATER_ON, Event, SEV_INFO, SEV_RED, SEV_YELLOW,
};

/// Worst case: startup, every limit bit (8), both heaters and an eclipse edge in one second.
pub const MAX_EVENTS_PER_TICK: usize = 12;
pub const EVENT_LOG_CAP: usize = 64;
/// Alarms may hold on to this much of a full log; the rest always goes to the newest events.
pub const ALARM_RESERVE: usize = EVENT_LOG_CAP / 2;

pub const EMPTY_EVENT: Event = Event {
    tick: 0,
    utc_s: 0.0,
    event_id: 0,
    severity: 0,
    limit: 0,
    value: 0.0,
};

/// Fixed-size onboard event log, oldest first (no heap).
///
/// Once full, routine events make way first, so an eclipse entry cannot push out an alarm. Alarms
/// beyond `ALARM_RESERVE` give up their oldest instead, so old alarms cannot crowd out recent news.
pub struct EventLog {
    entries: [Event; EVENT_LOG_CAP],
    len: usize,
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
        }
    }

    pub fn push(&mut self, ev: Event) {
        if self.len == EVENT_LOG_CAP {
            let is_alarm = |e: &Event| e.severity > SEV_INFO;
            let alarms = self.entries.iter().filter(|e| is_alarm(e)).count();
            let evict_alarm = alarms > ALARM_RESERVE;
            let oldest = self
                .entries
                .iter()
                .position(|e| is_alarm(e) == evict_alarm)
                .unwrap_or(0);
            self.entries.copy_within(oldest + 1.., oldest);
            self.len -= 1;
        }
        self.entries[self.len] = ev;
        self.len += 1;
    }

    pub fn extend(&mut self, events: &[Event]) {
        for &ev in events {
            self.push(ev);
        }
    }

    /// Copy stored events with 'utc_s >= since_utc_s' in chronological order into 'out'.
    /// Returns the number of events written.
    pub fn copy_since(&self, since_utc_s: f64, out: &mut [Event]) -> usize {
        let recent = self.entries[..self.len]
            .iter()
            .filter(|ev| ev.utc_s >= since_utc_s);
        let mut written = 0;
        for (slot, ev) in out.iter_mut().zip(recent) {
            *slot = *ev;
            written += 1;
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

    pub(crate) fn as_slice(&self) -> &[Event] {
        &self.entries[..self.len]
    }

    pub(crate) const fn from_parts(entries: [Event; EVENT_LOG_CAP], len: usize) -> Self {
        Self { entries, len }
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
        self.push_limit(event_id, severity, 0, value);
    }

    /// An event about one limit: its `LIMIT_*` bit and the reading that crossed it.
    pub fn push_limit(&mut self, event_id: u16, severity: u8, limit: u32, value: f64) {
        if self.len < MAX_EVENTS_PER_TICK {
            self.items[self.len] = Event {
                tick: self.tick,
                utc_s: self.utc_s,
                event_id,
                severity,
                limit,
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

    pub(crate) const fn tick(&self) -> u64 {
        self.tick
    }

    pub(crate) const fn utc_s(&self) -> f64 {
        self.utc_s
    }

    pub(crate) const fn from_parts(
        tick: u64,
        utc_s: f64,
        items: [Event; MAX_EVENTS_PER_TICK],
        len: usize,
    ) -> Self {
        Self {
            tick,
            utc_s,
            items,
            len,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn event(tick: u64, severity: u8) -> Event {
        Event {
            tick,
            utc_s: tick as f64,
            severity,
            ..EMPTY_EVENT
        }
    }

    fn stored(log: &EventLog) -> [Event; EVENT_LOG_CAP] {
        let mut out = [EMPTY_EVENT; EVENT_LOG_CAP];
        assert_eq!(log.copy_since(0.0, &mut out), log.len());
        out
    }

    #[test]
    fn routine_events_never_push_out_an_alarm() {
        let mut log = EventLog::new();
        log.push(event(1, SEV_RED));
        for tick in 2..=1_000 {
            log.push(event(tick, SEV_INFO));
        }
        let out = stored(&log);
        assert_eq!(log.len(), EVENT_LOG_CAP);
        assert_eq!(out[0], event(1, SEV_RED));
        assert_eq!(out[1].tick, 938); // then the 63 newest
        assert!(out.windows(2).all(|w| w[0].tick < w[1].tick));
    }

    #[test]
    fn old_alarms_leave_room_for_recent_events() {
        let mut log = EventLog::new();
        for tick in 1..=200 {
            log.push(event(tick, SEV_YELLOW));
        }
        for tick in 201..=300 {
            log.push(event(tick, SEV_INFO));
        }
        let out = stored(&log);
        let alarms = out.iter().filter(|e| e.severity > SEV_INFO).count();
        assert_eq!(alarms, ALARM_RESERVE);
        assert_eq!(out[0].tick, 169); // the newest alarms are the ones kept
        assert_eq!(out[EVENT_LOG_CAP - 1].tick, 300);
    }
}

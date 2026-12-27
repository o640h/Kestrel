import {
  Fragment,
  type KeyboardEvent,
  type SyntheticEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import { clock } from "../format";
import type { ConsoleRow, ConsoleState, Snapshot } from "../types";
import type { Send } from "../useGround";
import { ScrollArea } from "./ScrollArea";

const HELP = [
  "PING",
  "TIME_SYNC",
  "DUMP_STORED [since]",
  "SET_HEATER <battery|tank> <auto|on|off> [s]",
  "CLEAR_RECORDER",
  "HELP, CLEAR",
];

const MAX_RECALL = 100;

/** Kept outside the component so the console survives a change of view. */
const memory = { typed: [] as string[], draft: "", clearedTo: 0, helpAfter: null as number | null };

interface Props {
  snapshot: Snapshot | null;
  send: Send;
}

export function Console({ snapshot, send }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const view = useRef<HTMLDivElement>(null);
  const [text, setText] = useState(memory.draft);
  const [caret, setCaret] = useState(text.length);
  const [focused, setFocused] = useState(false);
  const [recall, setRecall] = useState(0); // 0 is the line being typed, 1 the last command, ...
  const [clearedTo, setClearedTo] = useState(memory.clearedTo);
  const [helpAfter, setHelpAfter] = useState(memory.helpAfter); // the command it was shown after
  const [notice, setNotice] = useState<string | null>(null);
  const rows = snapshot?.console ?? [];
  const newest = rows.at(-1)?.id ?? 0;

  useEffect(() => {
    Object.assign(memory, { clearedTo, helpAfter });
  }, [clearedTo, helpAfter]);

  // A restarted server numbers its commands from 1 again, below the old marks
  useEffect(() => {
    if (!snapshot) return;
    setClearedTo((id) => (id > newest ? 0 : id));
    setHelpAfter((id) => (id != null && id > newest ? 0 : id));
  }, [snapshot, newest]);

  // Typing anywhere on the page goes to the console
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      const typing = e.target instanceof HTMLInputElement;
      if (!typing && e.key.length === 1 && e.key !== " " && !e.ctrlKey && !e.metaKey && !e.altKey)
        input.current?.focus({ preventScroll: true });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const put = (value: string) => {
    setText(value);
    setCaret(value.length);
  };
  const clear = () => {
    setClearedTo(newest);
    setHelpAfter(null);
    setNotice(null);
  };

  const reset = () => {
    memory.draft = "";
    setRecall(0);
    put("");
  };

  const submit = () => {
    const line = text.trim();
    if (!line) return;
    const [word = "", ...args] = line.split(/\s+/);
    const cmd = word.toUpperCase();
    memory.typed.push(line);
    if (memory.typed.length > MAX_RECALL) memory.typed.shift();
    reset();
    view.current?.scrollTo({ top: 0 }); // back to the newest line, to see the reply
    setNotice(null);
    if (cmd === "CLEAR") return clear();
    if (cmd === "HELP") return setHelpAfter(newest);
    if (!send({ type: "command", cmd, args })) setNotice("Offline");
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") submit();
    else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
      e.preventDefault();
      const next = recall + (e.key === "ArrowUp" ? 1 : -1);
      const index = Math.min(memory.typed.length, Math.max(0, next));
      setRecall(index);
      put(index ? memory.typed.at(-index)! : memory.draft);
    } else if (e.ctrlKey && e.key === "l") {
      e.preventDefault();
      clear();
    } else if (e.ctrlKey && e.key === "c" && !getSelection()?.toString()) reset();
  };
  const trackCaret = (e: SyntheticEvent<HTMLInputElement>) =>
    setCaret(e.currentTarget.selectionStart ?? 0);

  const entries = (from: number, to = Infinity) =>
    rows.filter((r) => r.id > from && r.id <= to).map((r) => <Entry key={r.id} row={r} />);
  return (
    // Clicking anywhere focuses the prompt, unless the click finished a text selection
    <section
      className="panel console"
      aria-label="Console"
      onClick={() => getSelection()?.toString() || input.current?.focus({ preventScroll: true })}
    >
      <header className="panel-head">
        <h2>Console</h2>
      </header>
      <ScrollArea className="console-scroll" view={view}>
        <div className="console-lines" role="log">
          {entries(clearedTo, helpAfter ?? Infinity)}
          {helpAfter != null && (
            <div className="entry">
              {HELP.map((line) => (
                <div className="line" key={line}>
                  <span />
                  <span />
                  <span>{line}</span>
                </div>
              ))}
            </div>
          )}
          {helpAfter != null && entries(Math.max(clearedTo, helpAfter))}
          {notice && (
            <div className="entry line" role="alert" key={notice}>
              <span />
              <span />
              <span>
                <span className="refused">REFUSED</span> {notice}
              </span>
            </div>
          )}
          <div className="line prompt">
            <span className="note">{clock(snapshot?.status.utc_s)}</span>
            <Chevron active />
            <Prompt text={text} caret={caret} focused={focused} />
            <input
              ref={input}
              name="command"
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                if (!recall) memory.draft = e.target.value;
                trackCaret(e);
              }}
              onKeyDown={onKeyDown}
              onKeyUp={trackCaret}
              onSelect={trackCaret}
              onFocus={() => setFocused(true)}
              onBlur={() => setFocused(false)}
              aria-label="Command"
              autoComplete="off"
              autoCapitalize="off"
              spellCheck={false}
            />
          </div>
        </div>
      </ScrollArea>
    </section>
  );
}

/** What became of a command, in the console and in History. */
export const STATES: Record<ConsoleState, [name: string, tone: string]> = {
  pending: ["Sent", "waiting"],
  ok: ["OK", "good"],
  rejected: ["Refused", "refused"],
  no_contact: ["Refused", "refused"],
  timeout: ["Lost", "refused"],
  error: ["Refused", "refused"],
};

function Entry({ row }: { row: ConsoleRow }) {
  const [name, tone] = STATES[row.state];
  const downloading = row.state === "pending" && row.text.startsWith("DUMP_STORED");
  return (
    <div className="entry">
      <div className="line">
        <span className="note">{clock(row.utc_s)}</span>
        <Chevron />
        <Command text={row.text} />
      </div>
      <div className="line">
        <span />
        <span />
        {downloading ? (
          <span className="download">
            {/* The recorder does not say how much is left, so the bar only shows that it is running */}
            <i className="download-bar" />
            {row.response}
          </span>
        ) : (
          <span className="arrive" key={row.state}>
            <span className={tone}>{name.toUpperCase()}</span> {row.response}
          </span>
        )}
      </div>
    </div>
  );
}

/** Splits a command into coloured runs: name, key=, numbers and words. */
function runs(text: string): [text: string, tone: string][] {
  return text
    .split(/(\s+)/)
    .flatMap((word, i): [string, string][] => {
      if (!word.trim()) return [[word, ""]];
      if (i === 0) return [[word, "cmd"]];
      const value = (v: string) => (/^[\d.:T+-]+$/.test(v) ? "number" : "word");
      const eq = word.indexOf("=");
      return eq < 0
        ? [[word, value(word)]]
        : [
            [word.slice(0, eq + 1), "key"],
            [word.slice(eq + 1), value(word.slice(eq + 1))],
          ];
    })
    .filter(([t]) => t);
}

export function Command({ text }: { text: string }) {
  return (
    <span>
      {runs(text).map(([t, tone], i) => (
        <span className={tone} key={i}>
          {t}
        </span>
      ))}
    </span>
  );
}

/** The line being typed, with a block cursor over the character at the caret. */
function Prompt({ text, caret, focused }: { text: string; caret: number; focused: boolean }) {
  let start = 0;
  const cursor = focused ? "cursor on" : "cursor";
  return (
    <span className="typed" aria-hidden="true">
      {runs(text).map(([t, tone], i) => {
        const at = caret - start;
        start += t.length;
        return at >= 0 && at < t.length ? (
          <Fragment key={i}>
            <span className={tone}>{t.slice(0, at)}</span>
            <span className={`${tone} ${cursor}`}>{t[at]}</span>
            <span className={tone}>{t.slice(at + 1)}</span>
          </Fragment>
        ) : (
          <span className={tone} key={i}>
            {t}
          </span>
        );
      })}
      {caret >= text.length && <span className={cursor}>{"\u00a0"}</span>}
    </span>
  );
}

const Chevron = ({ active = false }: { active?: boolean }) => (
  <svg width="6" height="20" viewBox="0 0 6 20" aria-hidden="true">
    <path
      d="M1 6.8L4.4 10L1 13.2"
      fill="none"
      stroke={active ? "#ededed" : "#858585"}
      strokeWidth="1.3"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

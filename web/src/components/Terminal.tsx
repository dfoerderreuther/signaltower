import { useEffect, useRef, useState } from "react";
import { Terminal as XTerm } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import { handleTerminalKey } from "../lib/terminalKeys";

interface Props {
  agentId: string;
  accent: string;
  /** Changes whenever a new process is started, forcing a reconnect. */
  sessionKey: number | null;
  multiline?: boolean;
  /** Alternate authenticated PTY endpoint, e.g. a project-root shell. */
  socketPath?: string;
}

type Conn = "connecting" | "open" | "closed";

export default function Terminal({ agentId, accent, sessionKey, multiline = false, socketPath }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const termRef = useRef<XTerm | null>(null);
  const [conn, setConn] = useState<Conn>("connecting");

  useEffect(() => {
    if (!host.current) return;
    setConn("connecting");
    const term = new XTerm({
      fontFamily: '"JetBrains Mono", ui-monospace, Menlo, monospace',
      fontSize: 13,
      lineHeight: 1.2,
      cursorBlink: true,
      scrollback: 10000,
      allowProposedApi: true,
      macOptionIsMeta: true,
      theme: {
        background: "#0b0d11",
        foreground: "#e7e9ee",
        cursor: accent,
        cursorAccent: "#0b0d11",
        selectionBackground: "#d4ff5c44",
        black: "#1c212b", brightBlack: "#6b7487",
        red: "#ff6b6b", brightRed: "#ff8f8f",
        green: "#5cf2a5", brightGreen: "#8af7c0",
        yellow: "#ffb84d", brightYellow: "#ffd28a",
        blue: "#7c9cff", brightBlue: "#a5bbff",
        magenta: "#b18cff", brightMagenta: "#cbb2ff",
        cyan: "#4dd8ff", brightCyan: "#8ae6ff",
        white: "#c3c8d3", brightWhite: "#ffffff",
      },
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.loadAddon(new WebLinksAddon());
    term.open(host.current);
    termRef.current = term;

    // Safari in particular drops WebSockets (background tabs, sleep, network changes): reconnect
    // until the component goes away. The backend replays the scrollback on every attach, so the
    // terminal is cleared first instead of showing the output twice.
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const url = `${proto}://${location.host}${socketPath ?? `/ws/agents/${agentId}/terminal`}`;
    let ws: WebSocket | null = null;
    let disposed = false;
    let everOpened = false;
    let retries = 0;
    let retryTimer = 0;

    const send = (msg: object) => ws?.readyState === WebSocket.OPEN && ws.send(JSON.stringify(msg));
    term.attachCustomKeyEventHandler((event) =>
      handleTerminalKey(event, (data) => send({ type: "input", data }), multiline));
    const sendSize = () => send({ type: "resize", cols: term.cols, rows: term.rows });

    const doFit = () => {
      try {
        fit.fit();
      } catch {
        /* host not laid out yet */
      }
    };

    const connect = () => {
      window.clearTimeout(retryTimer);
      if (disposed || (ws && ws.readyState !== WebSocket.CLOSED)) return;
      setConn("connecting");
      const sock = new WebSocket(url);
      ws = sock;
      sock.binaryType = "arraybuffer";
      sock.onopen = () => {
        if (everOpened) term.reset(); // the replay follows
        everOpened = true;
        retries = 0;
        setConn("open");
        doFit();
        sendSize();
        if (document.hasFocus()) term.focus();
      };
      sock.onmessage = (ev) => {
        if (typeof ev.data === "string") return; // control message (exit); text already in stream
        term.write(new Uint8Array(ev.data));
      };
      sock.onclose = (ev) => {
        if (ws !== sock || disposed) return;
        setConn("closed");
        // 1000: the server ended it (project shell exited); 4401: signed out; 4404: no session.
        // A new session changes sessionKey, which reconnects anyway.
        if (ev.code === 1000 || ev.code === 4401 || ev.code === 4404) return;
        const delay = Math.min(10_000, 500 * 2 ** retries++);
        retryTimer = window.setTimeout(connect, document.hidden ? Math.max(delay, 5_000) : delay);
      };
    };
    // Coming back to the tab or the network: retry right away instead of waiting for the backoff.
    const wake = () => {
      if (document.hidden || disposed || ws?.readyState !== WebSocket.CLOSED) return;
      retries = 0;
      connect();
    };
    document.addEventListener("visibilitychange", wake);
    window.addEventListener("online", wake);
    window.addEventListener("focus", wake);
    connect();

    const onData = term.onData((data) => send({ type: "input", data }));
    const onResize = term.onResize(sendSize);

    let raf = 0;
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(doFit);
    });
    ro.observe(host.current);
    doFit();

    return () => {
      ro.disconnect();
      cancelAnimationFrame(raf);
      onData.dispose();
      onResize.dispose();
      disposed = true;
      window.clearTimeout(retryTimer);
      document.removeEventListener("visibilitychange", wake);
      window.removeEventListener("online", wake);
      window.removeEventListener("focus", wake);
      ws?.close();
      term.dispose();
      termRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentId, sessionKey, multiline, socketPath]);

  useEffect(() => {
    const t = termRef.current;
    if (t) t.options.theme = { ...t.options.theme, cursor: accent };
  }, [accent]);

  return (
    <div style={{ position: "relative", width: "100%", height: "100%" }}>
      <div ref={host} style={{ width: "100%", height: "100%" }} />
      {conn !== "open" && (
        <div
          className="mono"
          style={{ position: "absolute", right: 12, top: 8, fontSize: 10, letterSpacing: "0.14em", textTransform: "uppercase", color: "#5d6576", pointerEvents: "none" }}
        >
          {conn === "connecting" ? "connecting…" : "disconnected"}
        </div>
      )}
    </div>
  );
}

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

    // Safari in particular drops WebSockets (background tabs, sleep, network changes), and can leave
    // a new one hanging in "connecting" or an open one silently dead. So: reconnect until the
    // component goes away, give up on a socket that doesn't open in time, and ping an
    // open one (the backend answers "pong"); one that stays quiet for STALE_AFTER is replaced.
    // The backend replays the scrollback on every attach, so the terminal is cleared first
    // instead of showing the output twice.
    // A hanging connect usually goes through on the next try: give the first one little time,
    // retries more (a slow network).
    const FIRST_OPEN_TIMEOUT = 2_500;
    const OPEN_TIMEOUT = 8_000;
    const PING_EVERY = 15_000;
    const STALE_AFTER = 45_000;
    const HIDDEN_RELEASE = 30_000;
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const url = `${proto}://${location.host}${socketPath ?? `/ws/agents/${agentId}/terminal`}`;
    let ws: WebSocket | null = null;
    let disposed = false;
    let everOpened = false;
    let retries = 0;
    let retryTimer = 0;
    let openTimer = 0;
    let connectStarted = 0;
    let lastSeen = 0; // last message (or open) of the current socket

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

    const scheduleRetry = () => {
      window.clearTimeout(retryTimer);
      if (document.hidden) return; // wake() connects when the tab is shown again
      const delay = Math.min(10_000, 500 * 2 ** retries++);
      retryTimer = window.setTimeout(connect, document.hidden ? Math.max(delay, 5_000) : delay);
    };
    /** Give up on a socket (hanging or silent) and connect a new one (now or once the tab is shown). */
    const drop = (sock: WebSocket) => {
      if (ws !== sock || disposed) return;
      sock.onopen = sock.onmessage = sock.onclose = null;
      try {
        sock.close();
      } catch {
        /* already gone */
      }
      ws = null;
      window.clearTimeout(openTimer);
      setConn("closed");
      scheduleRetry();
    };

    const connect = () => {
      window.clearTimeout(retryTimer);
      if (disposed || ws) return;
      setConn("connecting");
      const sock = new WebSocket(url);
      ws = sock;
      connectStarted = Date.now();
      sock.binaryType = "arraybuffer";
      window.clearTimeout(openTimer);
      openTimer = window.setTimeout(() => sock.readyState === WebSocket.CONNECTING && drop(sock),
        retries === 0 ? FIRST_OPEN_TIMEOUT : OPEN_TIMEOUT);
      sock.onopen = () => {
        window.clearTimeout(openTimer);
        if (everOpened) term.reset(); // the replay follows
        everOpened = true;
        retries = 0;
        lastSeen = Date.now();
        setConn("open");
        doFit();
        sendSize();
        if (document.hasFocus()) term.focus();
      };
      sock.onmessage = (ev) => {
        lastSeen = Date.now();
        if (typeof ev.data === "string") return; // control message (pong, exit); text already in stream
        term.write(new Uint8Array(ev.data));
      };
      sock.onclose = (ev) => {
        if (ws !== sock || disposed) return;
        ws = null;
        window.clearTimeout(openTimer);
        setConn("closed");
        // 1000: the server ended it (project shell exited); 4401: signed out; 4404: no session.
        // A new session changes sessionKey, which reconnects anyway.
        if (ev.code === 1000 || ev.code === 4401 || ev.code === 4404) return;
        scheduleRetry();
      };
    };

    // Keep-alive: ping the open socket; replace it when nothing came back for too long. Hidden tabs
    // have throttled timers, so staleness is only judged while the tab is visible.
    const heartbeat = window.setInterval(() => {
      const sock = ws;
      if (!sock || sock.readyState !== WebSocket.OPEN) return;
      if (!document.hidden && Date.now() - lastSeen > STALE_AFTER) drop(sock);
      else send({ type: "ping" });
    }, PING_EVERY);

    // A hidden tab lets go of its socket after a while: browsers cap connections per host (Safari
    // counts WebSockets too), so tabs left open in the background would keep new ones from opening.
    let parkTimer = 0;
    const park = () => {
      window.clearTimeout(parkTimer);
      if (!document.hidden) return;
      parkTimer = window.setTimeout(() => ws && document.hidden && drop(ws), HIDDEN_RELEASE);
    };

    // Coming back to the tab or the network: check the connection right away instead of waiting.
    const wake = () => {
      if (document.hidden) return park();
      window.clearTimeout(parkTimer);
      if (disposed) return;
      retries = 0;
      const sock = ws;
      if (!sock) {
        connect();
      } else if (sock.readyState === WebSocket.CONNECTING) {
        if (Date.now() - connectStarted > 3_000) drop(sock);
      } else if (sock.readyState === WebSocket.OPEN) {
        const pinged = Date.now();
        send({ type: "ping" });
        window.setTimeout(() => ws === sock && lastSeen < pinged && drop(sock), 5_000);
      }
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
      window.clearTimeout(openTimer);
      window.clearTimeout(parkTimer);
      window.clearInterval(heartbeat);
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

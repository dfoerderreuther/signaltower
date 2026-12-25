import { useEffect, useMemo, useRef, useState } from "react";
import { App, Button, Flex, Spin, Switch, Tooltip, Typography } from "antd";
import { CopyOutlined, DownloadOutlined, SaveOutlined, UndoOutlined } from "@ant-design/icons";
import { copyText } from "../lib/clipboard";
import CodeMirror from "@uiw/react-codemirror";
import { EditorView } from "@codemirror/view";
import { oneDark } from "@codemirror/theme-one-dark";
import { LanguageDescription, type LanguageSupport } from "@codemirror/language";
import { languages } from "@codemirror/language-data";
import { api, type FileContent } from "../lib/api";
import { markdownEditor } from "../lib/livePreview";
import { relTime } from "../lib/format";
import { useFilesChanged } from "../lib/filesChanged";

interface Props {
  project: string;
  path: string;
  ensureReadme?: boolean;
  /** Reports unsaved changes, so the browser can ask before switching files. With autosave
   * on, only changes that could not be saved count, unless `reportPending` is set. */
  onDirty: (dirty: boolean) => void;
  /** Also report changes autosave has not written yet (the inbox must not move such a file). */
  reportPending?: boolean;
}

const AUTOSAVE_KEY = "signaltower.autosave";
const AUTOSAVE_MS = 1000;

function readAutosave() {
  try {
    return localStorage.getItem(AUTOSAVE_KEY) !== "0";
  } catch {
    return true;
  }
}

/** One opened file. Kept outside React state, so a save can finish after the viewer moved on. */
interface Doc {
  project: string;
  path: string;
  text: string;
  saved: string;
  mtime: number;
  /** A conflict is waiting for an answer, or the last save failed. */
  blocked: boolean;
  queue: Promise<void>;
}

const MARKDOWN = /\.(md|markdown|mdx)$/i;

function formatSize(n: number) {
  return n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** Right side of the file browser: markdown editor, code editor with highlighting, image or download. */
export default function FileViewer({ project, path, ensureReadme = false, onDirty, reportPending = false }: Props) {
  const { message, modal } = App.useApp();
  const [file, setFile] = useState<FileContent | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [lang, setLang] = useState<LanguageSupport | null>(null);
  const dirty = file?.text != null && text !== file.text;
  const [autosave, setAutosave] = useState(readAutosave);
  const [failed, setFailed] = useState(false);
  const doc = useRef<Doc | null>(null);
  const auto = autosave && MARKDOWN.test(path);
  const autoRef = useRef(auto);
  autoRef.current = auto;

  async function load() {
    setError(null);
    try {
      const f = await (ensureReadme ? api.openReadme(project) : api.readFile(project, path));
      doc.current = f.text == null ? null : { project, path, text: f.text, saved: f.text, mtime: f.mtime, blocked: false, queue: Promise.resolve() };
      setFile(f);
      setText(f.text ?? "");
      setFailed(false);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  useEffect(() => {
    setFile(null);
    setLang(null);
    load();
    // Syntax highlighting by file name, loaded on demand (bundled, no CDN).
    const desc = LanguageDescription.matchFilename(languages, path.split("/").pop() ?? "");
    let alive = true;
    desc?.load().then((l) => alive && setLang(l)).catch(() => {});
    return () => {
      alive = false;
      // leaving the file: write what autosave has not written yet
      const d = doc.current;
      doc.current = null;
      if (d && autoRef.current && !d.blocked) persist(d);
    };
  }, [project, path, ensureReadme]);

  const unsaved = dirty && (reportPending || !auto || failed);
  useEffect(() => {
    onDirty(unsaved);
  }, [unsaved]);

  function change(value: string) {
    setText(value);
    if (doc.current) doc.current.text = value;
  }

  // follow edits the chat made, unless there is something unsaved here (saving then asks)
  useFilesChanged(async () => {
    const d = doc.current;
    if (!d || d.text !== d.saved || d.blocked) return;
    const f = await api.readFile(d.project, d.path).catch(() => null);
    if (!f || f.text == null || f.mtime === d.mtime || doc.current !== d || d.text !== d.saved) return;
    Object.assign(d, { text: f.text, saved: f.text, mtime: f.mtime });
    setFile(f);
    setText(f.text);
  });

  /** Writes a file's current text; saves of one file run one after the other. */
  function persist(d: Doc, force = false): Promise<void> {
    d.queue = d.queue.then(async () => {
      const content = d.text;
      if (!force && content === d.saved) return;
      try {
        const entry = await api.writeFile(d.project, d.path, content, force ? null : d.mtime);
        d.saved = content;
        d.mtime = entry.mtime ?? d.mtime;
        d.blocked = false;
        if (doc.current !== d) return;
        setFailed(false);
        setFile((f) => f && { ...f, text: content, mtime: d.mtime, size: entry.size ?? f.size });
      } catch (e) {
        d.blocked = true;
        if (doc.current === d) setFailed(true);
        const status = (e as { status?: number }).status;
        if (status === 409 || status === 410) askOverwrite(d, status === 410);
        else message.error({ key: `save:${d.path}`, content: `${d.path} not saved: ${(e as Error).message}` });
      }
    });
    return d.queue;
  }

  function askOverwrite(d: Doc, gone: boolean) {
    modal.confirm({
      title: gone ? `${d.path} was deleted or moved` : `${d.path} changed on disk`,
      content: gone
        ? "Write your version to this path again?"
        : "Someone (maybe an agent) changed it since you opened it. Overwrite it with your version, or keep theirs?",
      okText: gone ? "Write again" : "Overwrite",
      okButtonProps: { danger: true },
      cancelText: gone ? "Don't write" : "Keep theirs",
      // it can pop up while typing: no key press may answer it
      keyboard: false,
      autoFocusButton: null,
      onOk: () => persist(d, true),
      onCancel: () => {
        if (!gone && doc.current === d) load();
      },
    });
  }

  async function save() {
    const d = doc.current;
    if (!d) return;
    d.blocked = false;
    setSaving(true);
    await persist(d);
    setSaving(false);
    if (!d.blocked && !autoRef.current) message.success("Saved");
  }

  /** Autosave: not while a conflict is open; a failed save is tried again after the next edit. */
  function flush() {
    const d = doc.current;
    if (d && autoRef.current && !d.blocked) persist(d);
  }

  useEffect(() => {
    if (!auto || !dirty) return;
    const t = setTimeout(flush, AUTOSAVE_MS);
    return () => clearTimeout(t);
  }, [text, auto, dirty]);

  // closing or hiding the page does not wait for the timer
  useEffect(() => {
    const onHide = () => { if (document.hidden) flush(); };
    const onUnload = (e: BeforeUnloadEvent) => {
      const d = doc.current;
      if (d && d.text !== d.saved) {
        flush();
        e.preventDefault();
      }
    };
    document.addEventListener("visibilitychange", onHide);
    window.addEventListener("beforeunload", onUnload);
    return () => {
      document.removeEventListener("visibilitychange", onHide);
      window.removeEventListener("beforeunload", onUnload);
    };
  }, []);

  function toggleAutosave(on: boolean) {
    setAutosave(on);
    try {
      localStorage.setItem(AUTOSAVE_KEY, on ? "1" : "0");
    } catch {
      /* private mode */
    }
  }

  // Cmd/Ctrl+S saves.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "s") {
        e.preventDefault();
        if (dirty) save();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const extensions = useMemo(() => [EditorView.lineWrapping, ...(lang ? [lang] : [])], [lang]);
  // links and images relative to the file's folder load through the file API
  const mdExtensions = useMemo(() => {
    const dir = path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "";
    const resolve = (target: string) => {
      if (/^https?:\/\//i.test(target)) return target;
      if (/^[a-z]+:/i.test(target) || target.startsWith("#")) return null;
      const parts = (target.startsWith("/") ? target.slice(1) : dir ? `${dir}/${target}` : target).split("/");
      const out: string[] = [];
      for (const part of parts) {
        if (part === "..") out.pop();
        else if (part && part !== ".") out.push(decodeURIComponent(part));
      }
      return api.rawUrl(project, out.join("/"));
    };
    return markdownEditor({ live: true, resolve });
  }, [project, path]);

  if (error) return <div className="fb-empty"><Typography.Text type="danger">{error}</Typography.Text></div>;
  if (!file) return <div className="fb-empty"><Spin /></div>;

  const isMd = MARKDOWN.test(file.name);
  const isImage = file.mime.startsWith("image/") && file.mime !== "image/svg+xml";

  const header = (
    <Flex align="center" gap={10} className="fb-viewer-head">
      <span className="mono" style={{ fontSize: 12.5, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={file.path}>{file.path}</span>
      {dirty && <span className="fb-dirty">{auto && !failed ? "saving…" : "● unsaved"}</span>}
      <Typography.Text type="secondary" style={{ fontSize: 11.5, whiteSpace: "nowrap" }}>
        {formatSize(file.size)} · {relTime(file.mtime)}
      </Typography.Text>
      <div style={{ flex: 1 }} />
      {file.text != null && isMd && (
        <Tooltip title="Save changes automatically">
          <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, whiteSpace: "nowrap", cursor: "pointer" }}>
            <Switch size="small" checked={autosave} onChange={toggleAutosave} aria-label="Autosave" />
            Autosave
          </label>
        </Tooltip>
      )}
      {file.text != null && (!auto || failed) && (
        <>
          <Tooltip title="Discard changes">
            <Button size="small" type="text" icon={<UndoOutlined />} disabled={!dirty} onClick={() => change(file.text ?? "")} />
          </Tooltip>
          <Tooltip title="Save (⌘S)">
            <Button size="small" type={dirty ? "primary" : "default"} icon={<SaveOutlined />} loading={saving} disabled={!dirty} onClick={() => save()}>Save</Button>
          </Tooltip>
        </>
      )}
      {file.text != null && (
        <Tooltip title="Copy content">
          <Button size="small" type="text" icon={<CopyOutlined />} aria-label="Copy content"
            onClick={() => copyText(text).then(() => message.success("Copied the content"), (e) => message.error((e as Error).message))} />
        </Tooltip>
      )}
      <Tooltip title="Download">
        <Button size="small" type="text" icon={<DownloadOutlined />} href={api.rawUrl(project, path, true)} />
      </Tooltip>
    </Flex>
  );

  let body: React.ReactNode;
  if (isImage) {
    body = <div className="fb-image"><img src={api.rawUrl(project, path)} alt={file.name} /></div>;
  } else if (file.text == null) {
    body = (
      <div className="fb-empty">
        <div style={{ textAlign: "center" }}>
          <div>{file.too_large ? "This file is too large to show (over 2 MB)." : "Binary file, no preview."}</div>
          <Button style={{ marginTop: 12 }} icon={<DownloadOutlined />} href={api.rawUrl(project, path, true)}>Download</Button>
        </div>
      </div>
    );
  } else if (isMd) {
    body = (
        <CodeMirror
          className="fb-md-live"
          value={text}
          onChange={change}
          onBlur={flush}
          theme="none"
          extensions={mdExtensions}
          height="100%"
          basicSetup={{ lineNumbers: false, foldGutter: false, highlightActiveLine: false, highlightActiveLineGutter: false, highlightSelectionMatches: false }}
        />
    );
  } else {
    body = (
      <CodeMirror
        className="fb-code"
        value={text}
        onChange={change}
        theme={oneDark}
        extensions={extensions}
        height="100%"
        basicSetup={{ foldGutter: true, highlightActiveLine: true }}
      />
    );
  }

  return (
    <div className="fb-viewer">
      {header}
      <div className="fb-viewer-body">{body}</div>
    </div>
  );
}

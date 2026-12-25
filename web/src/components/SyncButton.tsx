import { useCallback, useEffect, useRef, useState } from "react";
import { App, Button, Tooltip } from "antd";
import { CheckCircleOutlined, SyncOutlined } from "@ant-design/icons";
import type { MessageInstance } from "antd/es/message/interface";
import type { HookAPI as ModalApi } from "antd/es/modal/useModal";
import { api, type GitStatus } from "../lib/api";
import { C } from "../theme";

/** A passing message on success; conflicts need action, so they stay in a dialog. */
export function showSyncResult(modal: ModalApi, message: MessageInstance, res: { conflicts: string[] }) {
  if (res.conflicts.length) {
    modal.warning({
      title: "Merge conflicts",
      width: 560,
      content: (
        <>
          <p>Resolve these in the files, then press Sync again.</p>
          <pre className="git-output">{res.conflicts.join("\n")}</pre>
        </>
      ),
    });
  } else {
    message.success("Synced");
  }
}

const POLL_MS = 10_000;
const FETCH_MS = 5 * 60_000;

/** What keeps the repository from being in sync; empty when nothing does. */
function pending(st: Extract<GitStatus, { repo: true }>): string[] {
  const changed = st.changes.filter((c) => !c.blocked).length;
  return [
    changed ? `${changed} changed` : "",
    st.ahead ? `${st.ahead} to push` : "",
    st.behind ? `${st.behind} to pull` : "",
    st.remote && !st.upstream ? "no upstream" : "",
  ].filter(Boolean);
}

/** Project header: shows whether the project folder's repository is in sync; a click commits
 * everything changed, pulls and pushes. Hidden when the folder is in no git repository. */
export default function SyncButton({ projectId, tab, compact }: { projectId: string; tab: string; compact: boolean }) {
  const { message, modal } = App.useApp();
  const [st, setSt] = useState<GitStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const fetched = useRef(0);

  const check = useCallback(async () => {
    const fetch = Date.now() - fetched.current > FETCH_MS;
    if (fetch) fetched.current = Date.now();
    try {
      setSt(await api.gitStatus(projectId, "", fetch));
    } catch {
      /* keep the last known state; the next poll tries again */
    }
  }, [projectId]);

  // also on tab changes, so it follows commits and "Initialize repository" in the Git tab
  useEffect(() => {
    check();
    const t = setInterval(() => { if (!document.hidden) check(); }, POLL_MS);
    return () => clearInterval(t);
  }, [check, tab]);

  async function sync() {
    setBusy(true);
    try {
      const now = await api.gitStatus(projectId, "");
      if (!now.repo) return setSt(now);
      const paths = now.changes.filter((c) => !c.blocked).map((c) => c.path);
      const res = await api.gitSync(projectId, "", "", paths);
      setSt(res.status);
      showSyncResult(modal, message, res);
    } catch (e) {
      message.error((e as Error).message);
      check();
    } finally {
      setBusy(false);
    }
  }

  if (!st?.repo) return null;
  const open = pending(st);
  const synced = !open.length;
  const label = synced ? "Synced" : "Sync";
  return (
    <Tooltip title={synced ? (st.remote ? "In sync with the remote" : "Everything is committed (no remote)")
      : `Not in sync: ${open.join(", ")}. Click to commit all${st.remote ? ", pull and push" : " (no remote)"}.`}>
      <Button
        icon={synced ? <CheckCircleOutlined style={{ color: C.idle }} /> : <SyncOutlined style={{ color: C.busy }} />}
        aria-label={synced ? "In sync" : "Not in sync, sync now"}
        loading={busy}
        onClick={sync}
      >
        {compact ? null : label}
      </Button>
    </Tooltip>
  );
}

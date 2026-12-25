import { useCallback, useEffect, useRef, useState } from "react";
import { App, Button, Flex, Input, Modal, Popconfirm, Switch, Tabs, Tag, Tooltip, Typography } from "antd";
import {
  CaretDownFilled,
  CaretRightFilled,
  DeleteOutlined,
  EditOutlined,
  FileAddOutlined,
  FileOutlined,
  FolderAddOutlined,
  FolderFilled,
  FolderOpenFilled,
  BranchesOutlined,
  SafetyOutlined,
  ReloadOutlined,
  CodeOutlined,
  FolderOpenOutlined,
  CloudUploadOutlined,
} from "@ant-design/icons";
import { Tree, type NodeApi, type NodeRendererProps, type TreeApi } from "react-arborist";
import { api, type FileEntry, type Project, type RepositoryInfo } from "../lib/api";
import { needsRepositoryExclusion, repositoryBadge, shouldSuggestExclusion } from "../lib/repositories";
import FileViewer from "./FileViewer";
import ErrorBoundary from "./ErrorBoundary";
import { useFilesChanged } from "../lib/filesChanged";
import { SideHideButton, SideRail, useSideCollapsed } from "./SideHandle";
import { GitDiff, GitPanel } from "./GitPanel";
import Terminal from "./Terminal";

interface Props {
  project: Project;
  /** Dialog mode; without it the browser renders inline (project Files tab). */
  onClose?: () => void;
  /** Open this file first (relative to the project folder). */
  initialPath?: string | null;
  /** Chat panel on the right, told which file is shown. */
  chat?: (document: string | null) => React.ReactNode;
}

/** Tree node. Folders load their children when first opened. */
interface FNode {
  id: string; // path relative to the project folder
  name: string;
  dir: boolean;
  loaded?: boolean;
  children?: FNode[];
  repository?: RepositoryInfo | null;
}

const toNode = (e: FileEntry): FNode => ({ id: e.path, name: e.name, dir: e.dir, repository: e.repository, ...(e.dir ? { children: [], loaded: false } : {}) });
const parentOf = (p: string) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "");
const join = (dir: string, name: string) => (dir ? `${dir}/${name}` : name);

/** Replace the children of `dir` ("" = root), keeping already loaded sub-folders. */
function withChildren(nodes: FNode[], dir: string, fresh: FNode[]): FNode[] {
  const merge = (old: FNode[] | undefined) =>
    fresh.map((n) => {
      const prev = old?.find((o) => o.id === n.id);
      return prev && prev.dir && n.dir ? { ...n, loaded: prev.loaded, children: prev.children } : n;
    });
  if (dir === "") return merge(nodes);
  return nodes.map((n) =>
    n.id === dir ? { ...n, loaded: true, children: merge(n.children) } : n.dir && n.children && dir.startsWith(n.id + "/") ? { ...n, children: withChildren(n.children, dir, fresh) } : n,
  );
}

function find(nodes: FNode[], id: string): FNode | undefined {
  for (const n of nodes) {
    if (n.id === id) return n;
    if (n.children && id.startsWith(n.id + "/")) {
      const hit = find(n.children, id);
      if (hit) return hit;
    }
  }
}

function nextRepository(nodes: FNode[], prompted: Set<string>): FNode | undefined {
  for (const n of nodes) {
    if (n.repository && shouldSuggestExclusion(n.repository) && !prompted.has(n.id)) return n;
    const child = nextRepository(n.children ?? [], prompted);
    if (child) return child;
  }
}

/** Project file browser: tree on the left, viewer/editor on the right. */
export default function FileBrowser({ project, onClose, initialPath, chat }: Props) {
  const { message, modal } = App.useApp();
  const [sideCollapsed, toggleSide] = useSideCollapsed("files");
  const [data, setData] = useState<FNode[]>([]);
  const [selected, setSelected] = useState<FNode | null>(null);
  const [open, setOpen] = useState<string | null>(initialPath ?? null); // file shown in the viewer
  const [showHidden, setShowHidden] = useState(false);
  const [tab, setTab] = useState<"files" | "git" | "shell">("files");
  const [shellOpened, setShellOpened] = useState(false);
  const [shellKey, setShellKey] = useState(0);
  const [diffOf, setDiffOf] = useState<string | null>(null); // file whose diff the git tab shows
  const [repo, setRepo] = useState(""); // git repository folder inside the project
  const [creating, setCreating] = useState<{ dir: boolean; parent: string } | null>(null);
  const [newName, setNewName] = useState("");
  const [suggestion, setSuggestion] = useState<FNode | null>(null);
  const [repositoryBusy, setRepositoryBusy] = useState(false);
  const [dropOver, setDropOver] = useState<string | null>(null); // folder a drag hovers ("" = project folder)
  const [uploading, setUploading] = useState<{ done: number; total: number } | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const prompted = useRef(new Set<string>());
  const dirty = useRef(false);
  const tree = useRef<TreeApi<FNode>>(null);
  const [size, setSize] = useState({ w: 300, h: 400 });
  // Callback ref: the modal mounts its body after the first effect pass, so a
  // plain ref + useEffect never sees the element and the tree keeps its default size.
  const observer = useRef<ResizeObserver | null>(null);
  const box = useCallback((el: HTMLDivElement | null) => {
    observer.current?.disconnect();
    observer.current = null;
    if (!el) return;
    const measure = () => setSize({ w: el.clientWidth, h: el.clientHeight });
    observer.current = new ResizeObserver(measure);
    observer.current.observe(el);
    measure();
  }, []);

  const load = useCallback(
    async (dir: string) => {
      try {
        const res = await api.listFiles(project.id, dir);
        setData((d) => withChildren(d, dir, res.entries.map(toNode)));
      } catch (e) {
        message.error((e as Error).message);
      }
    },
    [project.id],
  );

  // the chat may have added or removed files: reload the folders already listed, parents first
  useFilesChanged(async () => {
    const loaded = (nodes: FNode[]): string[] => nodes.flatMap((n) => (n.dir && n.loaded ? [n.id, ...loaded(n.children ?? [])] : []));
    for (const dir of ["", ...loaded(data)]) await load(dir);
  });

  useEffect(() => {
    prompted.current = new Set();
    setSuggestion(null);
    setSelected(null);
    setData([]);
    setTab("files");
    setShellOpened(false);
    load("");
  }, [load]);

  useEffect(() => {
    if (tab !== "files" || suggestion || repositoryBusy) return;
    const n = nextRepository(data, prompted.current);
    if (n) {
      prompted.current.add(n.id);
      setSuggestion(n);
    }
  }, [data, tab, suggestion, repositoryBusy]);

  const visible = (nodes: FNode[]): FNode[] =>
    showHidden ? nodes : nodes.filter((n) => !n.name.startsWith(".")).map((n) => (n.children ? { ...n, children: visible(n.children) } : n));

  function guard(next: () => void) {
    if (!dirty.current) return next();
    modal.confirm({ title: "Discard unsaved changes?", okText: "Discard", okButtonProps: { danger: true }, onOk: () => { dirty.current = false; next(); } });
  }

  // Where new files go: the selected folder, or the folder of the selected file.
  const targetDir = selected ? (selected.dir ? selected.id : parentOf(selected.id)) : "";
  const selectedNode = selected ? find(data, selected.id) : undefined;

  async function applyExclusion(node: FNode, untrack = false) {
    setRepositoryBusy(true);
    try {
      await api.gitExclude(project.id, node.id, untrack);
      await load(parentOf(node.id));
      setSuggestion(null);
      message.success("Repository excluded from parent Git");
    } catch (e) {
      message.error((e as Error).message);
    } finally {
      setRepositoryBusy(false);
    }
  }

  function confirmExclusion(node: FNode) {
    if (!node.repository?.tracked) return void applyExclusion(node);
    modal.confirm({
      title: "Stop tracking this repository in its parent?",
      content: `Files in ${node.id} are already tracked or staged in the parent. This removes them from the parent's index and stages their removal. Files remain on disk and the software repository is unchanged.`,
      okText: "Stop tracking and exclude",
      onOk: () => applyExclusion(node, true),
    });
  }

  async function dismissSuggestion() {
    if (!suggestion) return;
    setRepositoryBusy(true);
    try {
      await api.gitDismiss(project.id, suggestion.id);
      await load(parentOf(suggestion.id));
      setSuggestion(null);
    } catch (e) {
      message.error((e as Error).message);
    } finally {
      setRepositoryBusy(false);
    }
  }

  async function create() {
    if (!creating) return;
    const name = newName.trim();
    if (!name || name.includes("/") || name === "." || name === "..") return message.error("Enter a plain name");
    const path = join(creating.parent, name);
    try {
      await api.createFile(project.id, path, creating.dir);
      await load(creating.parent);
      if (creating.parent) tree.current?.open(creating.parent);
      if (!creating.dir) guard(() => setOpen(path));
      setCreating(null);
      setNewName("");
    } catch (e) {
      message.error((e as Error).message);
    }
  }

  /** Folder a drop lands in: the folder row under the pointer, the folder of a file row,
   * or else the selected folder (project folder when nothing is selected). */
  function dropDir(e: React.DragEvent): string {
    const row = (e.target as HTMLElement).closest<HTMLElement>("[data-path]");
    if (row) return row.dataset.dir === "1" ? row.dataset.path! : parentOf(row.dataset.path!);
    return targetDir;
  }

  const hasFiles = (e: React.DragEvent) => Array.from(e.dataTransfer.types).includes("Files");

  function onDragOver(e: React.DragEvent) {
    if (!hasFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    const dir = dropDir(e);
    if (dir !== dropOver) setDropOver(dir);
  }

  function onDrop(e: React.DragEvent) {
    if (!hasFiles(e)) return;
    e.preventDefault();
    const dir = dropDir(e);
    setDropOver(null);
    // Folders dropped from the OS show up as entries that aren't files; skip them.
    const items = Array.from(e.dataTransfer.items ?? []);
    const files = items.length
      ? items.filter((i) => i.kind === "file" && i.webkitGetAsEntry?.()?.isFile !== false).map((i) => i.getAsFile()).filter((f): f is File => !!f)
      : Array.from(e.dataTransfer.files);
    if (!files.length) return void message.warning("Drop files, not folders");
    if (files.length < (items.length || files.length)) message.info("Folders are skipped; only files are uploaded");
    upload(dir, files);
  }

  async function upload(dir: string, files: File[]) {
    const list = files;
    setUploading({ done: 0, total: list.length });
    let ok = 0;
    const exists: File[] = [];
    for (const f of list) {
      try {
        await api.uploadFile(project.id, join(dir, f.name), f);
        ok++;
      } catch (e) {
        if ((e as { status?: number }).status === 409) exists.push(f);
        else message.error(`${f.name}: ${(e as Error).message}`);
      }
      setUploading((u) => u && { ...u, done: u.done + 1 });
    }
    setUploading(null);
    await load(dir);
    if (dir) tree.current?.open(dir);
    if (ok) message.success(`Uploaded ${ok} file${ok === 1 ? "" : "s"} to ${dir || "the project folder"}`);
    if (exists.length) {
      modal.confirm({
        title: exists.length === 1 ? `${exists[0].name} already exists` : `${exists.length} files already exist`,
        content: <>Replace {exists.length === 1 ? "it" : <>{exists.map((f) => f.name).join(", ")}</>} in {dir || "the project folder"}?</>,
        okText: "Replace",
        okButtonProps: { danger: true },
        onOk: async () => {
          for (const f of exists) {
            try {
              await api.uploadFile(project.id, join(dir, f.name), f, true);
            } catch (e) {
              message.error(`${f.name}: ${(e as Error).message}`);
            }
          }
          await load(dir);
          message.success(`Replaced ${exists.length} file${exists.length === 1 ? "" : "s"}`);
        },
      });
    }
  }

  async function remove(node: FNode) {
    try {
      await api.deleteFile(project.id, node.id);
      if (open && (open === node.id || open.startsWith(node.id + "/"))) {
        dirty.current = false;
        setOpen(null);
      }
      setSelected(null);
      await load(parentOf(node.id));
    } catch (e) {
      message.error((e as Error).message);
    }
  }

  async function rename({ id, name }: { id: string; name: string }) {
    const clean = name.trim();
    if (!clean || clean.includes("/") || clean === id.split("/").pop()) return;
    const dst = join(parentOf(id), clean);
    try {
      await api.moveFile(project.id, id, dst);
      if (open === id) setOpen(dst);
      await load(parentOf(id));
    } catch (e) {
      message.error((e as Error).message);
    }
  }

  async function move({ dragIds, parentId }: { dragIds: string[]; parentId: string | null }) {
    const dest = parentId ?? "";
    const touched = new Set<string>([dest]);
    for (const id of dragIds) {
      if (parentOf(id) === dest) continue;
      const dst = join(dest, id.split("/").pop()!);
      try {
        await api.moveFile(project.id, id, dst);
        if (open === id) setOpen(dst);
        touched.add(parentOf(id));
      } catch (e) {
        message.error((e as Error).message);
      }
    }
    for (const d of touched) await load(d);
  }

  function Node({ node, style, dragHandle }: NodeRendererProps<FNode>) {
    const d = node.data;
    return (
      <div
        ref={dragHandle}
        style={style}
        data-path={d.id}
        data-dir={d.dir ? "1" : "0"}
        className={`fb-node ${node.isSelected ? "selected" : ""} ${open === d.id ? "open" : ""} ${d.repository ? "fb-repository" : ""} ${d.dir && dropOver === d.id ? "drop-target" : ""}`}
        onClick={() => d.dir && node.toggle()}
        onDoubleClick={(e) => {
          e.stopPropagation();
          node.edit();
        }}
      >
        <span className="fb-caret">{d.dir ? (node.isOpen ? <CaretDownFilled /> : <CaretRightFilled />) : null}</span>
        <span className="fb-icon">{d.dir ? (node.isOpen ? <FolderOpenFilled /> : <FolderFilled />) : <FileOutlined />}</span>
        {node.isEditing ? (
          <input
            autoFocus
            className="fb-rename"
            defaultValue={d.name}
            onFocus={(e) => e.currentTarget.select()}
            onBlur={() => node.reset()}
            onKeyDown={(e) => {
              if (e.key === "Escape") node.reset();
              if (e.key === "Enter") node.submit(e.currentTarget.value);
            }}
          />
        ) : (
          <span className="fb-name">{d.name}</span>
        )}
        {d.repository && (
          <Tooltip title={d.repository.kind === "submodule" ? "Parent Git tracks this repository's commit reference" : d.repository.tracked ? "Already tracked or staged in parent Git" : d.repository.ignored ? "Excluded from parent Git" : "Independent repository; exclusion from parent Git is needed"}>
            <Tag className="fb-repo-badge" color={needsRepositoryExclusion(d.repository) ? "orange" : "blue"}>{repositoryBadge(d.repository)}</Tag>
          </Tooltip>
        )}
      </div>
    );
  }

  const shown = visible(data);

  const content = (
    <>
      <div className={onClose ? "fb" : "fb fb-inline"}>
        <Tabs
          className="fb-tabs"
          size="small"
          activeKey={tab}
          onChange={(v) => guard(() => {
            setTab(v as "files" | "git" | "shell");
            if (v === "shell") setShellOpened(true);
          })}
          items={[
            { key: "files", label: <span><FolderOpenOutlined /> Files</span> },
            { key: "git", label: <span><BranchesOutlined /> GIT</span> },
            { key: "shell", label: <span><CodeOutlined /> Shell</span> },
          ]}
        />
        <div className="fb-columns" style={{ display: tab === "shell" ? "none" : "flex" }}>
        <div className="fb-side" style={sideCollapsed ? { display: "none" } : undefined}>
          {tab === "git" ? (
            <GitPanel project={project.id} repo={repo} onRepo={setRepo} active={diffOf} onShow={setDiffOf} headExtra={<SideHideButton onHide={toggleSide} />} />
          ) : (
          <>
          <Flex align="center" gap={2} className="fb-toolbar">
            <Tooltip title={`New file in ${targetDir || "project folder"}`}>
              <Button size="small" type="text" icon={<FileAddOutlined />} onClick={() => { setNewName(""); setCreating({ dir: false, parent: targetDir }); }} />
            </Tooltip>
            <Tooltip title={`New folder in ${targetDir || "project folder"}`}>
              <Button size="small" type="text" icon={<FolderAddOutlined />} onClick={() => { setNewName(""); setCreating({ dir: true, parent: targetDir }); }} />
            </Tooltip>
            <Tooltip title="Rename">
              <Button size="small" type="text" icon={<EditOutlined />} disabled={!selected} onClick={() => selected && tree.current?.edit(selected.id)} />
            </Tooltip>
            {selected ? (
              <Popconfirm
                title={`Delete ${selected.name}?`}
                description={selected.dir ? "The folder and everything in it is deleted. This can't be undone." : "This can't be undone."}
                okText="Delete"
                okButtonProps={{ danger: true }}
                onConfirm={() => remove(selected)}
              >
                <Tooltip title="Delete"><Button size="small" type="text" danger icon={<DeleteOutlined />} /></Tooltip>
              </Popconfirm>
            ) : (
              <Button size="small" type="text" danger icon={<DeleteOutlined />} disabled />
            )}
            <div style={{ flex: 1 }} />
            <Tooltip title="Show hidden files">
              <Switch size="small" checked={showHidden} onChange={setShowHidden} />
            </Tooltip>
            <Tooltip title="Refresh">
              <Button size="small" type="text" icon={<ReloadOutlined />} onClick={() => { setData([]); load(""); }} />
            </Tooltip>
            <SideHideButton onHide={toggleSide} />
          </Flex>
          {selectedNode?.repository && (
            <Flex gap={4} className="fb-repo-actions">
              <Button size="small" icon={<BranchesOutlined />} onClick={() => guard(() => { setRepo(selectedNode.id); setDiffOf(null); setTab("git"); })}>Open Git</Button>
              {needsRepositoryExclusion(selectedNode.repository) && (
                <Button size="small" icon={<SafetyOutlined />} onClick={() => setSuggestion(selectedNode)}>Exclude from parent Git</Button>
              )}
            </Flex>
          )}
          <div
            className={`fb-drop-area ${dropOver !== null ? "dragging" : ""}`}
            onDragOver={onDragOver}
            onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDropOver(null); }}
            onDrop={onDrop}
          >
          <div ref={box} className="fb-tree">
            <Tree<FNode>
              ref={tree}
              data={shown}
              width={size.w}
              height={size.h}
              rowHeight={26}
              indent={14}
              openByDefault={false}
              disableMultiSelection
              childrenAccessor={(d) => (d.dir ? d.children ?? [] : null)}
              disableDrop={({ parentNode }) => !!parentNode && !parentNode.isRoot && !parentNode.data.dir}
              onToggle={(id) => {
                const n = find(data, id);
                if (n?.dir && !n.loaded) load(id);
              }}
              onSelect={(nodes: NodeApi<FNode>[]) => setSelected(nodes[0]?.data ?? null)}
              onActivate={(node) => !node.data.dir && guard(() => setOpen(node.data.id))}
              onRename={rename}
              onMove={move}
            >
              {Node}
            </Tree>
          </div>
          <div className="fb-drop" role="button" tabIndex={0} onClick={() => picker.current?.click()}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && picker.current?.click()}>
            <CloudUploadOutlined />
            <span>
              {uploading ? `Uploading ${uploading.done}/${uploading.total}…`
                : <>Drop files or click to upload to <b className="mono">{(dropOver ?? targetDir) || "project folder"}</b></>}
            </span>
          </div>
          <input ref={picker} type="file" multiple hidden onChange={(e) => {
            const files = Array.from(e.target.files ?? []);
            e.target.value = "";
            if (files.length) upload(targetDir, files);
          }} />
          </div>
          </>
          )}
        </div>
        {sideCollapsed && <SideRail label={tab === "git" ? "Git" : "Files"} icon={tab === "git" ? <BranchesOutlined /> : <FolderOpenOutlined />} onShow={toggleSide} />}
        <div className="fb-main">
          {tab === "git" ? (
            diffOf ? (
              <GitDiff
                key={`${repo}:${diffOf}`}
                project={project.id}
                repo={repo}
                path={diffOf}
                onOpen={(p) => guard(() => { setOpen(repo ? `${repo}/${p}` : p); setTab("files"); })}
              />
            ) : (
              <div className="fb-empty">
                <Typography.Text type="secondary">Select a changed file to see its diff.</Typography.Text>
              </div>
            )
          ) : open ? (
            <ErrorBoundary key={open}>
              <FileViewer project={project.id} path={open} onDirty={(v) => { dirty.current = v; }} />
            </ErrorBoundary>
          ) : (
            <div className="fb-empty">
              <Typography.Text type="secondary">Select a file. Double-click a name to rename it; drag to move.</Typography.Text>
            </div>
          )}
        </div>
        </div>
        {shellOpened && (
          <div className="fb-shell" style={{ display: tab === "shell" ? "flex" : "none" }}>
            <Flex align="center" gap={8} className="fb-shell-head">
              <Typography.Text className="mono" type="secondary" ellipsis title={project.folder} style={{ flex: 1 }}>{project.folder}</Typography.Text>
              <Button size="small" icon={<ReloadOutlined />} onClick={() => setShellKey((key) => key + 1)}>Reconnect</Button>
            </Flex>
            <div className="fb-shell-body">
              <Terminal agentId={project.id} accent={project.color} sessionKey={shellKey} socketPath={`/ws/projects/${encodeURIComponent(project.id)}/shell`} />
            </div>
          </div>
        )}
      </div>

      <Modal
        open={!!suggestion}
        title="Exclude this repository from parent Git?"
        okText="Yes"
        cancelText="No"
        confirmLoading={repositoryBusy}
        cancelButtonProps={{ disabled: repositoryBusy }}
        closable={!repositoryBusy}
        maskClosable={false}
        onOk={() => suggestion && confirmExclusion(suggestion)}
        onCancel={dismissSuggestion}
      >
        <p><strong>{suggestion?.id}</strong> has its own Git repository. Add its folder to {(suggestion?.repository?.parent || "the project folder") + "/.gitignore"}?</p>
        <p>Its files stay browsable and its Git controls remain separate. Choosing No keeps a warning badge; you can exclude it later from Files.</p>
      </Modal>

      <Modal
        open={!!creating}
        title={creating?.dir ? "New folder" : "New file"}
        okText="Create"
        onOk={create}
        onCancel={() => setCreating(null)}
        destroyOnHidden
      >
        <Typography.Text type="secondary" className="mono" style={{ fontSize: 12 }}>{creating?.parent || "."}/</Typography.Text>
        <Input autoFocus value={newName} onChange={(e) => setNewName(e.target.value)} onPressEnter={create}
          placeholder={creating?.dir ? "folder-name" : "notes.md"} style={{ fontFamily: "var(--mono, monospace)", marginTop: 6 }} />
      </Modal>
    </>
  );

  if (!onClose) {
    if (!chat) return content;
    const shown = tab === "files" ? open : tab === "git" && diffOf ? (repo ? `${repo}/${diffOf}` : diffOf) : null;
    return <div className="docs-split">{content}{chat(shown)}</div>;
  }
  return (
    <Modal
      open
      onCancel={() => guard(onClose)}
      footer={null}
      width="96vw"
      centered
      destroyOnHidden
      title={
        <Flex align="center" gap={10}>
          <span className="swatch" style={{ background: project.color }} />
          Files · {project.name}
        </Flex>
      }
      styles={{ body: { padding: 0 } }}
    >
      {content}
    </Modal>
  );
}

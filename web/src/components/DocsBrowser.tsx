import { useCallback, useEffect, useRef, useState } from "react";
import { App, Button, Flex, Input, Modal, Popconfirm, Tooltip, Typography } from "antd";
import {
  CaretDownFilled,
  CaretRightFilled,
  DeleteOutlined,
  FileAddOutlined,
  FileMarkdownOutlined,
  FolderAddOutlined,
  FolderFilled,
  FolderOpenFilled,
  ReloadOutlined,
  StarFilled,
  StarOutlined,
} from "@ant-design/icons";
import { Tree, type NodeApi, type NodeRendererProps, type TreeApi } from "react-arborist";
import { api, type FileEntry } from "../lib/api";
import { isDocEntry, mdName } from "../lib/docs";
import { useFilesChanged } from "../lib/filesChanged";
import FileViewer from "./FileViewer";
import ErrorBoundary from "./ErrorBoundary";
import { SideHideButton, SideRail, useSideCollapsed } from "./SideHandle";
import { useMobile } from "../lib/useMobile";

interface DNode {
  id: string; // path relative to the project folder
  name: string;
  dir: boolean;
  loaded?: boolean;
  children?: DNode[];
}

const README = "README.md";
const toNode = (e: FileEntry): DNode => ({ id: e.path, name: e.name, dir: e.dir, ...(e.dir ? { children: [], loaded: false } : {}) });
const parentOf = (p: string) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "");
const join = (dir: string, name: string) => (dir ? `${dir}/${name}` : name);

function withChildren(nodes: DNode[], dir: string, fresh: DNode[]): DNode[] {
  const merge = (old: DNode[] | undefined) =>
    fresh.map((n) => {
      const prev = old?.find((o) => o.id === n.id);
      return prev && prev.dir && n.dir ? { ...n, loaded: prev.loaded, children: prev.children } : n;
    });
  if (dir === "") return merge(nodes);
  return nodes.map((n) =>
    n.id === dir ? { ...n, loaded: true, children: merge(n.children) } : n.dir && n.children && dir.startsWith(n.id + "/") ? { ...n, children: withChildren(n.children, dir, fresh) } : n,
  );
}

function find(nodes: DNode[], id: string): DNode | undefined {
  for (const n of nodes) {
    if (n.id === id) return n;
    if (n.children && id.startsWith(n.id + "/")) {
      const hit = find(n.children, id);
      if (hit) return hit;
    }
  }
}

/** Project Docs tab: folders and markdown files on the left, the open document on the right. */
export default function DocsBrowser({ projectId, chat }: { projectId: string; chat?: (document: string | null) => React.ReactNode }) {
  const { message, modal } = App.useApp();
  const mobile = useMobile();
  // phones: the list starts hidden (own setting, apart from the desktop one) and hides again when a document opens
  const [sideCollapsed, toggleSide, setSideCollapsed] = useSideCollapsed(mobile ? "docs-mobile" : "docs", mobile);
  const openDoc = (path: string) => guard(() => { setOpen(path); if (mobile) setSideCollapsed(true); });
  const [data, setData] = useState<DNode[]>([]);
  const [selected, setSelected] = useState<DNode | null>(null);
  const [open, setOpen] = useState<string | null>(README);
  const [creating, setCreating] = useState<{ dir: boolean; parent: string } | null>(null);
  const [newName, setNewName] = useState("");
  const [favorites, setFavorites] = useState<string[]>([]);
  const dirty = useRef(false);
  const tree = useRef<TreeApi<DNode>>(null);
  const [size, setSize] = useState({ w: 280, h: 400 });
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
        const res = await api.listFiles(projectId, dir);
        setData((d) => withChildren(d, dir, res.entries.filter(isDocEntry).map(toNode)));
      } catch (e) {
        message.error((e as Error).message);
      }
    },
    [projectId],
  );

  const loadFavorites = useCallback(() => {
    api.docFavorites(projectId).then((r) => setFavorites(r.favorites), () => {});
  }, [projectId]);

  async function toggleFavorite(path: string) {
    try {
      const r = await api.setDocFavorite(projectId, path, !favorites.includes(path));
      setFavorites(r.favorites);
    } catch (e) {
      message.error((e as Error).message);
    }
  }

  // the chat may have added or removed files: reload the folders already listed, parents first
  useFilesChanged(async () => {
    const loaded = (nodes: DNode[]): string[] => nodes.flatMap((n) => (n.dir && n.loaded ? [n.id, ...loaded(n.children ?? [])] : []));
    for (const dir of ["", ...loaded(data)]) await load(dir);
  });

  // README.md is created on first open, so make sure it exists before listing the root.
  useEffect(() => {
    setData([]);
    loadFavorites();
    api.openReadme(projectId).catch(() => {}).finally(() => load(""));
  }, [load]);

  function guard(next: () => void) {
    if (!dirty.current) return next();
    modal.confirm({ title: "Discard unsaved changes?", okText: "Discard", okButtonProps: { danger: true }, onOk: () => { dirty.current = false; next(); } });
  }

  const targetDir = selected ? (selected.dir ? selected.id : parentOf(selected.id)) : "";

  async function create() {
    if (!creating) return;
    const raw = newName.trim();
    if (!raw || raw.includes("/") || raw === "." || raw === "..") return message.error("Enter a plain name");
    const name = creating.dir ? raw : mdName(raw);
    const path = join(creating.parent, name);
    try {
      await api.createFile(projectId, path, creating.dir);
      await load(creating.parent);
      if (creating.parent) tree.current?.open(creating.parent);
      if (!creating.dir) guard(() => setOpen(path));
      setCreating(null);
      setNewName("");
    } catch (e) {
      message.error((e as Error).message);
    }
  }

  async function remove(node: DNode) {
    try {
      await api.deleteFile(projectId, node.id);
      if (open === node.id) {
        dirty.current = false;
        setOpen(null);
      }
      setSelected(null);
      await load(parentOf(node.id));
      loadFavorites();
    } catch (e) {
      message.error((e as Error).message);
    }
  }

  function Node({ node, style }: NodeRendererProps<DNode>) {
    const d = node.data;
    return (
      <div
        style={style}
        className={`fb-node ${node.isSelected ? "selected" : ""} ${open === d.id ? "open" : ""}`}
        onClick={() => (d.dir ? node.toggle() : openDoc(d.id))}
      >
        <span className="fb-caret">{d.dir ? (node.isOpen ? <CaretDownFilled /> : <CaretRightFilled />) : null}</span>
        <span className="fb-icon">{d.dir ? (node.isOpen ? <FolderOpenFilled /> : <FolderFilled />) : <FileMarkdownOutlined />}</span>
        <span className="fb-name">{d.name}</span>
        {!d.dir && <FavoriteStar on={favorites.includes(d.id)} onToggle={() => toggleFavorite(d.id)} />}
      </div>
    );
  }

  return (
    <div className="docs-split">
      <div className="fb fb-inline">
        <div className="fb-columns" style={{ display: "flex" }}>
          <div className="fb-side" style={sideCollapsed ? { display: "none" } : undefined}>
            <Flex align="center" gap={2} className="fb-toolbar">
              <Tooltip title={`New markdown file in ${targetDir || "project folder"}`}>
                <Button size="small" type="text" icon={<FileAddOutlined />} onClick={() => { setNewName(""); setCreating({ dir: false, parent: targetDir }); }} />
              </Tooltip>
              <Tooltip title={`New folder in ${targetDir || "project folder"}`}>
                <Button size="small" type="text" icon={<FolderAddOutlined />} onClick={() => { setNewName(""); setCreating({ dir: true, parent: targetDir }); }} />
              </Tooltip>
              {selected && !selected.dir ? (
                <Popconfirm
                  title={`Delete ${selected.name}?`}
                  description="This can't be undone."
                  okText="Delete"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => remove(selected)}
                >
                  <Tooltip title="Delete file"><Button size="small" type="text" danger icon={<DeleteOutlined />} /></Tooltip>
                </Popconfirm>
              ) : (
                <Tooltip title="Select a markdown file to delete it"><Button size="small" type="text" danger icon={<DeleteOutlined />} disabled /></Tooltip>
              )}
              <div style={{ flex: 1 }} />
              <Tooltip title="Refresh">
                <Button size="small" type="text" icon={<ReloadOutlined />} onClick={() => { setData([]); load(""); loadFavorites(); }} />
              </Tooltip>
              <SideHideButton onHide={toggleSide} />
            </Flex>
            {favorites.length > 0 && (
              <div className="docs-favorites">
                <div className="docs-section">Favorites</div>
                {favorites.map((f) => (
                  <div key={f} className={`fb-node docs-fav ${open === f ? "open" : ""}`} title={f} onClick={() => openDoc(f)}>
                    <span className="fb-icon"><FileMarkdownOutlined /></span>
                    <span className="fb-name">{f.split("/").pop()}</span>
                    {f.includes("/") && <span className="docs-fav-dir">{parentOf(f)}</span>}
                    <FavoriteStar on onToggle={() => toggleFavorite(f)} />
                  </div>
                ))}
                <div className="docs-section">Files</div>
              </div>
            )}
            <div ref={box} className="fb-tree">
              <Tree<DNode>
                ref={tree}
                data={data}
                width={size.w}
                height={size.h}
                rowHeight={26}
                indent={14}
                openByDefault={false}
                disableMultiSelection
                disableDrag
                disableDrop
                disableEdit
                childrenAccessor={(d) => (d.dir ? d.children ?? [] : null)}
                onToggle={(id) => {
                  const n = find(data, id);
                  if (n?.dir && !n.loaded) load(id);
                }}
                onSelect={(nodes: NodeApi<DNode>[]) => setSelected(nodes[0]?.data ?? null)}
              >
                {Node}
              </Tree>
            </div>
          </div>
          {sideCollapsed && <SideRail label="Docs" icon={<FileMarkdownOutlined />} onShow={toggleSide} />}
          <div className="fb-main">
            {open ? (
              <ErrorBoundary key={open}>
                <FileViewer project={projectId} path={open} ensureReadme={open === README} onDirty={(v) => { dirty.current = v; }} />
              </ErrorBoundary>
            ) : (
              <div className="fb-empty">
                <Typography.Text type="secondary">Select a document on the left.</Typography.Text>
              </div>
            )}
          </div>
        </div>
      </div>
      {chat?.(open)}

      <Modal
        open={!!creating}
        title={creating?.dir ? "New folder" : "New markdown file"}
        okText="Create"
        onOk={create}
        onCancel={() => setCreating(null)}
        destroyOnHidden
      >
        <Typography.Text type="secondary" className="mono" style={{ fontSize: 12 }}>{creating?.parent || "."}/</Typography.Text>
        <Input autoFocus value={newName} onChange={(e) => setNewName(e.target.value)} onPressEnter={create}
          placeholder={creating?.dir ? "folder-name" : "notes.md"} style={{ fontFamily: "var(--mono, monospace)", marginTop: 6 }} />
      </Modal>
    </div>
  );
}

function FavoriteStar({ on, onToggle }: { on: boolean; onToggle: () => void }) {
  return (
    <Tooltip title={on ? "Remove from favorites" : "Add to favorites"}>
      <span
        role="button"
        aria-label={on ? "Remove from favorites" : "Add to favorites"}
        className={`docs-star ${on ? "on" : ""}`}
        onClick={(e) => { e.stopPropagation(); onToggle(); }}
      >
        {on ? <StarFilled /> : <StarOutlined />}
      </span>
    </Tooltip>
  );
}

import { Button, Table, Tag, Tooltip, Typography } from "antd";
import { LinkOutlined, WarningFilled } from "@ant-design/icons";
import type { Agent, Project, Trigger } from "../lib/api";
import { shellUrl } from "../lib/shellUrl";
import { clockTime, relTime } from "../lib/format";

interface Props {
  project: Project;
  nodes: Agent[];
  triggers: Trigger[];
  groups: number;
  onOpenNode: (id: string) => void;
  onOpenTrigger: (t: Trigger) => void;
}

const WHEN_LABEL = { after: "after", schedule: "schedule", watch: "watch", inbox: "inbox" } as const;

/** One project at a glance: its folder, what it is made of, its links and its schedules. */
export default function ProjectStatus({ project, nodes, triggers, groups, onOpenNode, onOpenTrigger }: Props) {
  const nodeById = new Map(nodes.map((n) => [n.id, n]));
  const links = nodes.filter((n) => n.open_url);
  // the next one to run first; those that won't run at the end
  const nextRun = (t: Trigger) => (t.enabled && !project.paused && t.next_run ? t.next_run : Infinity);
  const schedules = triggers
    .filter((t) => t.when === "schedule")
    .sort((a, b) => nextRun(a) - nextRun(b) || a.name.localeCompare(b.name));
  const warnings = [...nodes, ...triggers].filter((x) => x.health);
  const count = (test: (n: Agent) => boolean) => nodes.filter(test).length;
  const when = Object.entries(WHEN_LABEL)
    .map(([key, label]) => [label, triggers.filter((t) => t.when === key).length] as const)
    .filter(([, n]) => n);

  const names = (test: (n: Agent) => boolean) => nodes.filter(test).map((n) => n.name).join("\n");
  const isRunning = (n: Agent) => n.runtime.status === "idle" || n.runtime.status === "busy";
  const isWorking = (n: Agent) => n.runtime.status === "busy";
  const stats: { label: string; value: number; detail?: string; hover?: string }[] = [
    { label: "nodes", value: nodes.length },
    { label: "agents", value: count((n) => n.kind === "agent") },
    { label: "services", value: count((n) => n.kind === "shell" && n.run !== "job") },
    { label: "jobs", value: count((n) => n.run === "job") },
    { label: "triggers", value: triggers.length, detail: when.map(([l, n]) => `${n} ${l}`).join(" · ") },
    { label: "groups", value: groups },
    { label: "running", value: count(isRunning), hover: names(isRunning) },
    { label: "working", value: count(isWorking), hover: names(isWorking) },
    { label: "in inbox", value: project.inbox_count },
  ];

  return (
    <div className="project-status">
      <section>
        <h3>Folder</h3>
        <Typography.Text className="mono" copyable>{project.folder}</Typography.Text>
        {project.description && <div className="status-note">{project.description}</div>}
      </section>

      <section>
        <h3>Overview</h3>
        <div className="status-stats">
          {stats.map((s) => (
            <div key={s.label} className="status-stat" title={s.hover}>
              <b className="mono">{s.value}</b>
              <span>{s.label}</span>
              {s.detail && <small>{s.detail}</small>}
            </div>
          ))}
        </div>
        {project.paused && <div className="status-note">The project is paused: nothing runs on its own.</div>}
        {warnings.map((w) => (
          <div key={w.id} className="status-warning"><WarningFilled /> {w.name}: {w.health!.message}</div>
        ))}
      </section>

      <section>
        <h3>Links</h3>
        {links.length === 0 && <div className="status-note">No links yet. A shell node's "Open URL after start" shows up here.</div>}
        {links.map((n) => (
          <div key={n.id} className="status-link">
            <LinkOutlined style={{ color: n.color }} />
            <Button type="link" size="small" onClick={() => onOpenNode(n.id)}>{n.name}</Button>
            <a className="mono" href={shellUrl(n)} target="_blank" rel="noopener noreferrer">{shellUrl(n)}</a>
          </div>
        ))}
      </section>

      <section>
        <h3>Schedules</h3>
        <Table<Trigger>
          size="small"
          rowKey="id"
          dataSource={schedules}
          pagination={false}
          scroll={{ x: "max-content" }}
          locale={{ emptyText: "No schedules" }}
          columns={[
            {
              title: "Schedule",
              render: (_, t) => <Button type="link" size="small" style={{ paddingInline: 0 }} onClick={() => onOpenTrigger(t)}>{t.name}</Button>,
            },
            { title: "Cron", render: (_, t) => <span className="mono">{t.cron || "—"}</span> },
            {
              title: "Next run",
              render: (_, t) =>
                !t.enabled ? <Tag>off</Tag>
                  : project.paused ? <Tag>paused</Tag>
                    : t.next_run ? <span>{clockTime(t.next_run)} <span className="status-note">{relTime(t.next_run)}</span></span>
                      : "—",
            },
            {
              title: "Runs",
              render: (_, t) => t.target_ids.map((id) => nodeById.get(id)).filter((n) => !!n).map((n) => (
                <Button key={n.id} type="link" size="small" onClick={() => onOpenNode(n.id)}>{n.name}</Button>
              )),
            },
            {
              title: "Last fired",
              render: (_, t) => (t.last_fired ? <Tooltip title={t.last_fired.result}>{relTime(t.last_fired.at)}</Tooltip> : "—"),
            },
          ]}
        />
      </section>
    </div>
  );
}

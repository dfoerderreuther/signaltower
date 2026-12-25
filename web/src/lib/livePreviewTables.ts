/**
 * Tables for the markdown live preview: a table is drawn as a table until the cursor enters it,
 * then it shows its source. Block decorations have to come from a state field, not a view plugin.
 */
import { syntaxTree } from "@codemirror/language";
import { type EditorState, type Extension, type Range, StateEffect, StateField } from "@codemirror/state";
import { Decoration, type DecorationSet, EditorView, WidgetType } from "@codemirror/view";
import type { UrlResolver } from "./livePreview";

/** Cells of one table line; `\|` is a literal pipe. */
function cells(line: string): string[] {
  const text = line.trim().replace(/^\|/, "").replace(/(?<!\\)\|$/, "");
  return text.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

// code | link | bold | strikethrough | italic | <br>
const INLINE = /`([^`]+)`|\[([^\]]*)\]\(([^)\s]+)\)|(\*\*|__)(.+?)\4|~~(.+?)~~|(?<![\w*])\*([^*]+)\*(?![\w*])|(?<!\w)_([^_]+)_(?!\w)|<br\s*\/?>/gi;

/** Inline markdown of a cell as DOM nodes (never as HTML: documents come from agents). */
function inline(parent: HTMLElement, text: string, resolve: UrlResolver | undefined) {
  let last = 0;
  const add = (tag: string, content?: string) => {
    const el = parent.appendChild(document.createElement(tag));
    if (content !== undefined) inline(el, content, resolve);
    return el;
  };
  for (const m of text.matchAll(INLINE)) {
    parent.append(text.slice(last, m.index));
    last = m.index + m[0].length;
    if (m[1] !== undefined) {
      const code = add("code");
      code.className = "cm-lp-inline-code";
      code.textContent = m[1];
    } else if (m[3] !== undefined) {
      const target = m[3];
      const href = /^https?:\/\//i.test(target) ? target : resolve?.(target);
      if (!href) {
        parent.append(m[2]);
        continue;
      }
      const a = add("a", m[2]) as HTMLAnchorElement;
      a.className = "cm-lp-link";
      a.href = href;
      a.target = "_blank";
      a.rel = "noopener";
    } else if (m[5] !== undefined) add("strong", m[5]);
    else if (m[6] !== undefined) add("s", m[6]);
    else if (m[7] !== undefined || m[8] !== undefined) add("em", m[7] ?? m[8]);
    else add("br");
  }
  parent.append(text.slice(last));
}

class TableWidget extends WidgetType {
  constructor(readonly source: string, readonly resolve: UrlResolver | undefined) {
    super();
  }
  eq(o: TableWidget) {
    return o.source === this.source;
  }
  toDOM(view: EditorView) {
    const [head, delimiter, ...rows] = this.source.split("\n");
    const align = cells(delimiter).map((c) => (c.endsWith(":") ? (c.startsWith(":") ? "center" : "right") : ""));
    const columns = cells(head).length;
    const wrap = document.createElement("div");
    wrap.className = "cm-lp-table";
    const table = wrap.appendChild(document.createElement("table"));
    const row = (into: HTMLElement, tag: "th" | "td", text: string, line: number) => {
      const tr = into.appendChild(document.createElement("tr"));
      const values = cells(text);
      for (let i = 0; i < columns; i++) {
        const cell = tr.appendChild(document.createElement(tag));
        if (align[i]) cell.style.textAlign = align[i];
        inline(cell, values[i] ?? "", this.resolve);
      }
      // a click edits that row's source; links just open
      tr.addEventListener("mousedown", (e) => {
        if ((e.target as HTMLElement).closest("a")) return;
        e.preventDefault();
        const start = view.state.doc.lineAt(view.posAtDOM(wrap)).number;
        view.dispatch({ selection: { anchor: view.state.doc.line(start + line).to } });
        view.focus();
      });
    };
    row(table.createTHead(), "th", head, 0);
    const body = table.createTBody();
    rows.forEach((text, i) => row(body, "td", text, i + 2));
    return wrap;
  }
  ignoreEvent() {
    return true;
  }
}

const focusChanged = StateEffect.define<boolean>();

interface Tables {
  focused: boolean;
  decorations: DecorationSet;
}

function build(state: EditorState, focused: boolean, resolve: UrlResolver | undefined): Tables {
  const { doc } = state;
  const decos: Range<Decoration>[] = [];
  syntaxTree(state).iterate({
    enter: (node) => {
      if (node.name !== "Table") return;
      const first = doc.lineAt(node.from);
      const last = doc.lineAt(node.to);
      // tables inside quotes or lists stay as source
      if (node.node.parent?.name !== "Document" || last.number === first.number) return false;
      const editing = focused && state.selection.ranges.some((r) => r.from <= last.to && r.to >= first.from);
      if (editing) {
        for (let n = first.number; n <= last.number; n++) decos.push(Decoration.line({ class: "cm-lp-table-src" }).range(doc.line(n).from));
      } else {
        const widget = new TableWidget(doc.sliceString(first.from, last.to), resolve);
        decos.push(Decoration.replace({ widget, block: true }).range(first.from, last.to));
      }
      return false;
    },
  });
  return { focused, decorations: Decoration.set(decos, true) };
}

export function liveTables(resolve: UrlResolver | undefined): Extension {
  const field = StateField.define<Tables>({
    create: (state) => build(state, false, resolve),
    update(value, tr) {
      let { focused } = value;
      for (const e of tr.effects) if (e.is(focusChanged)) focused = e.value;
      const changed = tr.docChanged || tr.selection || focused !== value.focused || syntaxTree(tr.startState) !== syntaxTree(tr.state);
      return changed ? build(tr.state, focused, resolve) : value;
    },
    provide: (f) => EditorView.decorations.from(f, (v) => v.decorations),
  });
  return [field, EditorView.focusChangeEffect.of((_, focusing) => focusChanged.of(focusing))];
}

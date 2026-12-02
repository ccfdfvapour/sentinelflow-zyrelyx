import { diffLines, diffWordsWithSpace } from "diff";
import { useEffect, useMemo, useRef } from "react";

interface Row {
  left: string | null;
  right: string | null;
  leftNumber?: number;
  rightNumber?: number;
  changed: boolean;
  collapsed?: number;
}

function InlineCode({
  text,
  other,
  side,
}: {
  text: string;
  other: string | null;
  side: "left" | "right";
}) {
  if (other === null) return <code>{text}</code>;
  const tokens = diffWordsWithSpace(
    side === "left" ? text : other,
    side === "left" ? other : text,
  );
  return (
    <code>
      {tokens.map((part, idx) => {
        if (side === "left" && part.added) return null;
        if (side === "right" && part.removed) return null;
        if (side === "left" && part.removed)
          return (
            <mark className="tok-del" key={idx}>
              {part.value}
            </mark>
          );
        if (side === "right" && part.added)
          return (
            <mark className="tok-add" key={idx}>
              {part.value}
            </mark>
          );
        return <span key={idx}>{part.value}</span>;
      })}
    </code>
  );
}

export default function DiffViewer({
  before,
  after,
  changesOnly = false,
}: {
  before: string;
  after: string;
  changesOnly?: boolean;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const rows = useMemo(() => {
    const parts = diffLines(before, after || before);
    const output: Row[] = [];
    let leftNumber = 1,
      rightNumber = 1;
    const lines = (value: string) => value.replace(/\n$/, "").split("\n");
    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      if (!part.added && !part.removed) {
        for (const line of lines(part.value))
          output.push({
            left: line,
            right: line,
            leftNumber: leftNumber++,
            rightNumber: rightNumber++,
            changed: false,
          });
      } else {
        const removed = part.removed ? lines(part.value) : [];
        let added = part.added ? lines(part.value) : [];
        if (part.removed && parts[i + 1]?.added)
          added = lines(parts[++i].value);
        for (let j = 0; j < Math.max(removed.length, added.length); j++) {
          const left = removed[j] ?? null,
            right = added[j] ?? null;
          output.push({
            left,
            right,
            leftNumber: left === null ? undefined : leftNumber++,
            rightNumber: right === null ? undefined : rightNumber++,
            changed: true,
          });
        }
      }
    }
    return output;
  }, [before, after]);

  const visibleRows = useMemo(() => {
    if (!changesOnly || !rows.some((r) => r.changed)) return rows;
    const keep = new Set<number>();
    rows.forEach((row, index) => {
      if (row.changed) {
        for (
          let k = Math.max(0, index - 2);
          k <= Math.min(rows.length - 1, index + 2);
          k++
        ) {
          keep.add(k);
        }
      }
    });
    const compacted: Row[] = [];
    let hidden = 0;
    rows.forEach((row, index) => {
      if (keep.has(index)) {
        if (hidden > 0) {
          compacted.push({
            left: null,
            right: null,
            changed: false,
            collapsed: hidden,
          });
          hidden = 0;
        }
        compacted.push(row);
      } else {
        hidden += 1;
      }
    });
    if (hidden > 0) {
      compacted.push({
        left: null,
        right: null,
        changed: false,
        collapsed: hidden,
      });
    }
    return compacted;
  }, [rows, changesOnly]);

  useEffect(() => {
    if (!after || !scrollRef.current) return;
    const firstChanged =
      scrollRef.current.querySelector<HTMLElement>(".diff-row.hunk");
    if (!firstChanged) return;
    const target = Math.max(0, firstChanged.offsetTop - 52);
    scrollRef.current.scrollTo({ top: target, behavior: "smooth" });
  }, [after, changesOnly]);

  if (!before)
    return (
      <div className="empty-state diff-empty">
        Launch an incident to inspect the proposed changes.
      </div>
    );
  const cellClass = (value: string | null, changed: boolean, kind: string) =>
    `code-cell ${changed ? (value !== null ? kind : "filler") : ""}`;
  return (
    <div
      className="diff-scroll"
      ref={scrollRef}
      tabIndex={0}
      aria-label="Side-by-side code comparison"
    >
      <div className="diff-table">
        {visibleRows.map((row, index) =>
          row.collapsed ? (
            <div className="diff-collapsed" key={`c-${index}`}>
              <span>
                ··· {row.collapsed} unchanged line
                {row.collapsed === 1 ? "" : "s"} ···
              </span>
            </div>
          ) : (
            <div className={`diff-row ${row.changed ? "hunk" : ""}`} key={index}>
              <div className={cellClass(row.left, row.changed, "removed")}>
                <span className="line-number">{row.leftNumber}</span>
                <span className="line-sign">
                  {row.changed && row.left !== null ? "−" : ""}
                </span>
                {row.changed && row.left !== null ? (
                  <InlineCode text={row.left} other={row.right} side="left" />
                ) : (
                  <code>{row.left ?? " "}</code>
                )}
              </div>
              <div className={cellClass(row.right, row.changed, "added")}>
                <span className="line-number">{row.rightNumber}</span>
                <span className="line-sign">
                  {row.changed && row.right !== null ? "+" : ""}
                </span>
                {row.changed && row.right !== null ? (
                  <InlineCode text={row.right} other={row.left} side="right" />
                ) : (
                  <code>{row.right ?? " "}</code>
                )}
              </div>
            </div>
          ),
        )}
      </div>
    </div>
  );
}

import { Fragment } from "react";
import {
  Braces,
  Check,
  ChevronRight,
  Fingerprint,
  LoaderCircle,
  RotateCcw,
  ScanLine,
  ShieldCheck,
  X,
} from "lucide-react";
import type { NodeState } from "./types";

const agents = [
  {
    id: "triage",
    label: "Triage",
    job: "Understand the incident",
    icon: ScanLine,
    color: "blue",
  },
  {
    id: "auditor",
    label: "Auditor",
    job: "Find the root cause",
    icon: Fingerprint,
    color: "violet",
  },
  {
    id: "patch",
    label: "Patch",
    job: "Propose a minimal fix",
    icon: Braces,
    color: "amber",
  },
  {
    id: "verifier",
    label: "Verifier",
    job: "Prove it in a sandbox",
    icon: ShieldCheck,
    color: "mint",
  },
];

function agentSignal(id: string, node?: NodeState): string | null {
  if (!node || !node.output || typeof node.output !== "object") return null;
  const out = node.output as Record<string, unknown>;
  if (id === "triage") {
    const category = typeof out.category === "string" ? out.category : "";
    const failing = Array.isArray(out.failing_tests)
      ? out.failing_tests.length
      : 0;
    const exc = typeof out.exception === "string" ? out.exception : "";
    if (failing > 0)
      return `${category || "incident"} · ${failing} failing test${failing === 1 ? "" : "s"}`;
    if (exc) return `${category || "incident"} · ${exc}`;
  }
  if (id === "auditor") {
    const findings = Array.isArray(out.findings)
      ? (out.findings as Array<Record<string, unknown>>)
      : [];
    if (findings.length > 0) {
      const first = findings[0];
      const rule = typeof first.rule === "string" ? first.rule : "finding";
      const line = typeof first.line === "number" ? ` · L${first.line}` : "";
      const extra = findings.length > 1 ? ` +${findings.length - 1}` : "";
      return `${rule}${line}${extra}`;
    }
    if (node.state === "passed") return "0 static blockers";
  }
  if (id === "patch") {
    const risk =
      typeof out.risk_score === "number"
        ? `risk ${Math.round(out.risk_score * 100)}%`
        : "";
    if (risk) return `${risk} · unified diff`;
  }
  if (id === "verifier") {
    const code = typeof out.exit_code === "number" ? out.exit_code : null;
    const critical = Array.isArray(out.remaining_critical_findings)
      ? out.remaining_critical_findings.length
      : 0;
    if (code !== null)
      return `exit ${code} · ${critical} critical finding${critical === 1 ? "" : "s"}`;
  }
  return null;
}

export default function Dag({
  nodes,
  loops,
  onInspect,
  active,
}: {
  nodes: Record<string, NodeState>;
  loops: number;
  onInspect: (node: string) => void;
  active: boolean;
}) {
  const looping = nodes.verifier?.state === "failed" && active;
  const completed = agents.filter((a) => nodes[a.id]?.state === "passed");
  const progress = Math.round((completed.length / agents.length) * 100);
  return (
    <div className={`dag-canvas ${active ? "is-active" : ""}`}>
      <div className="dag-glow" aria-hidden="true" />
      <div className="dag-grid">
        {agents.map((agent, i) => {
          const node = nodes[agent.id],
            state = node?.state || "waiting",
            Icon = agent.icon,
            next = nodes[agents[i + 1]?.id]?.state,
            signal = agentSignal(agent.id, node);
          return (
            <Fragment key={agent.id}>
              <button
                className={`agent-node ${agent.color} ${state}`}
                onClick={() => onInspect(agent.id)}
                aria-label={`Inspect ${agent.label} agent`}
              >
                <span className="agent-sheen" aria-hidden="true" />
                <div className="agent-top">
                  <span className="agent-icon">
                    <Icon size={18} />
                  </span>
                  <span className={`node-state ${state}`}>
                    {state === "running" ? (
                      <LoaderCircle size={12} className="spin" />
                    ) : state === "passed" ? (
                      <Check size={12} />
                    ) : state === "failed" ? (
                      <X size={12} />
                    ) : (
                      <span className="tiny-dot" />
                    )}
                    {state === "waiting"
                      ? "Ready"
                      : state === "running"
                        ? "Working"
                        : state === "passed"
                          ? "Complete"
                          : "Rejected"}
                  </span>
                </div>
                <h3>
                  {agent.label}
                  <span>0{i + 1}</span>
                </h3>
                <p>{agent.job}</p>
                <div
                  className={`agent-signal ${signal ? "populated" : ""}`}
                  title={signal || undefined}
                >
                  {signal ||
                    (state === "running" ? "Analyzing live trace…" : "Standby")}
                </div>
                <div className="agent-meta">
                  <span>
                    {state === "running"
                      ? "Processing…"
                      : node
                        ? `${node.duration_ms.toLocaleString()} ms`
                        : "Awaiting input"}
                  </span>
                  <span>
                    {node?.attempt ? `try ${node.attempt}/3` : "inspect"}{" "}
                    <ChevronRight size={11} />
                  </span>
                </div>
              </button>
              {i < 3 && (
                <div
                  className={`dag-link ${next === "running" ? "flowing" : ""} ${next === "passed" || next === "failed" ? "done" : ""}`}
                  aria-hidden="true"
                >
                  <span className="dag-wire">
                    <i />
                  </span>
                  <ChevronRight size={14} />
                </div>
              )}
            </Fragment>
          );
        })}
        <div className={`feedback-wrap ${looping ? "looping" : ""}`}>
          <div className="feedback-path">
            <svg
              className="feedback-line"
              viewBox="0 0 100 40"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              <path
                d="M 99 0 L 99 30 Q 99 38 91 38 L 9 38 Q 1 38 1 30 L 1 2"
                vectorEffect="non-scaling-stroke"
              />
            </svg>
            <span className="feedback-head" aria-hidden="true" />
            <p>
              <RotateCcw size={11} />
              Verification feedback{" "}
              <b>
                {loops > 0
                  ? `${loops} repair loop${loops > 1 ? "s" : ""}`
                  : "up to 3 attempts"}
              </b>
            </p>
          </div>
        </div>
      </div>
      <div className="dag-bottom">
        <span>
          <i className={active ? "status-dot pulse" : "status-dot muted"} />
          {active ? "Orchestrator executing" : "Dependency-driven execution"}
        </span>
        <span
          className="dag-progress"
          role="progressbar"
          aria-label="Agents completed"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={progress}
        >
          {agents.map((agent) => (
            <i
              key={agent.id}
              className={`${agent.color} ${nodes[agent.id]?.state || "waiting"}`}
            />
          ))}
          <b>
            {completed.length}/{agents.length}
          </b>
        </span>
        <span>
          Click any agent to inspect its output <ChevronRight size={12} />
        </span>
      </div>
    </div>
  );
}

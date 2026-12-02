import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { diffLines } from "diff";
import {
  Activity,
  ArrowDownToLine,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  CheckCheck,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  Clock3,
  Code2,
  Copy,
  ExternalLink,
  FileCode2,
  GitBranch,
  History,
  KeyRound,
  Layers3,
  LoaderCircle,
  LockKeyhole,
  Play,
  Plus,
  Radio,
  RotateCcw,
  Settings2,
  ShieldCheck,
  ShieldEllipsis,
  Sparkles,
  Square,
  Terminal,
  Unplug,
  X,
  Zap,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Dag from "./Dag";
import DiffViewer from "./DiffViewer";
import type { Metrics, NodeState, Run, Scenario, StreamEvent } from "./types";
import { terminalStatuses } from "./types";

const API =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(
    /\/$/,
    "",
  ) || "";
const emptyMetrics: Metrics = {
  total_runs: 0,
  completed_runs: 0,
  passed_runs: 0,
  pass_rate: 0,
  mean_repair_loops: 0,
  p95_latency_ms: 0,
  total_tokens: 0,
};
const formatTime = (ms: number) => `${(ms / 1000).toFixed(1)}s`;
const icons: LucideIcon[] = [LockKeyhole, GitBranch, KeyRound];
const presets: Record<
  string,
  { label: string; note: string; base_url: string; model: string }
> = {
  agnes: {
    label: "Agnes AI",
    note: "agnes-3.0-flash",
    base_url: "https://api.agnes-ai.cn/v1",
    model: "agnes-3.0-flash",
  },
  openai: {
    label: "OpenAI",
    note: "gpt-4o-mini",
    base_url: "https://api.openai.com/v1",
    model: "gpt-4o-mini",
  },
  gemini: {
    label: "Gemini",
    note: "gemini-2.5-flash",
    base_url: "https://generativelanguage.googleapis.com/v1beta/openai",
    model: "gemini-2.5-flash",
  },
  openrouter: {
    label: "OpenRouter",
    note: "openai/gpt-4o-mini",
    base_url: "https://openrouter.ai/api/v1",
    model: "openai/gpt-4o-mini",
  },
};
const lineTone = (line: string) =>
  /^=+.*(passed|failed|error).*=+$/i.test(line.trim())
    ? /failed|error/i.test(line)
      ? "sum bad"
      : "sum ok"
    : /\bPASSED\b|✓/.test(line)
      ? "ok"
      : /\bFAILED\b|\bERROR\b|Error:|Traceback|^E\s/.test(line)
        ? "bad"
        : /^test_[\w./\\-]+::test_/.test(line.trim())
          ? "case"
          : /^(platform|rootdir|collect|cachedir|plugins)/.test(line)
            ? "meta"
            : "";
function TerminalText({ text }: { text: string }) {
  const lines = text.split("\n");
  return (
    <pre>
      {lines.map((line, index) => (
        <span className={`term-line ${lineTone(line)}`} key={index}>
          {line}
          {index < lines.length - 1 ? "\n" : ""}
        </span>
      ))}
    </pre>
  );
}
function JsonView({ value }: { value: unknown }) {
  const raw = JSON.stringify(value, null, 2);
  const pattern =
    /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g;
  const parts: Array<{ cls?: string; text: string }> = [];
  let last = 0;
  for (const match of raw.matchAll(pattern)) {
    const idx = match.index ?? 0;
    if (idx > last) parts.push({ text: raw.slice(last, idx) });
    if (match[1] !== undefined) {
      parts.push({ cls: match[2] ? "j-key" : "j-str", text: match[1] });
      if (match[2]) parts.push({ text: match[2] });
    } else if (match[3] !== undefined) {
      parts.push({ cls: "j-bool", text: match[0] });
    } else {
      parts.push({ cls: "j-num", text: match[0] });
    }
    last = idx + match[0].length;
  }
  if (last < raw.length) parts.push({ text: raw.slice(last) });
  return (
    <pre className="json-view">
      {parts.map((part, i) =>
        part.cls ? (
          <span className={part.cls} key={i}>
            {part.text}
          </span>
        ) : (
          part.text
        ),
      )}
    </pre>
  );
}
const customDefault =
  "def collect(items):\n    result = []\n    for i in range(len(items) + 1):\n        result.append(items[i])\n    return result\n";
const testsDefault =
  "from app import collect\n\ndef test_collect():\n    assert collect([1, 2, 3]) == [1, 2, 3]\n\ndef test_empty():\n    assert collect([]) == []\n";

export default function App() {
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [selectedScenario, setSelectedScenario] = useState("sql-auth");
  const [run, setRun] = useState<Run | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [events, setEvents] = useState<StreamEvent[]>([]);
  const [metrics, setMetrics] = useState<Metrics>(emptyMetrics);
  const [view, setView] = useState<"mission" | "history" | "guide">("mission");
  const [modal, setModal] = useState<"provider" | "custom" | null>(null);
  const [inspect, setInspect] = useState<string | null>(null);
  const [mode, setMode] = useState<"deterministic" | "byok">("deterministic");
  const [provider, setProvider] = useState({
    base_url: "https://api.openai.com/v1",
    model: "gpt-4o-mini",
    api_key: "",
  });
  const [apiToken, setApiToken] = useState("");
  const [custom, setCustom] = useState({
    title: "Custom regression incident",
    code: customDefault,
    tests: testsDefault,
    logs: "FAILED test_collect: IndexError: list index out of range",
  });
  const [online, setOnline] = useState(false);
  const [authRequired, setAuthRequired] = useState(false);
  const [streamState, setStreamState] = useState("idle");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [jsonCopied, setJsonCopied] = useState(false);
  const [diffFocus, setDiffFocus] = useState(false);
  const [replaying, setReplaying] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const terminalRef = useRef<HTMLDivElement>(null);
  const replayTimer = useRef<ReturnType<typeof setInterval> | null>(null);
  const selection = useRef(0);
  const configLoaded = useRef(false);
  const runId = run?.id;
  const active = !!run && !terminalStatuses.has(run.status);
  const scenario = scenarios.find((s) => s.id === selectedScenario);

  const api = useCallback(
    async <T,>(path: string, init?: RequestInit): Promise<T> => {
      const response = await fetch(API + path, {
        ...init,
        headers: {
          "Content-Type": "application/json",
          ...(apiToken ? { Authorization: `Bearer ${apiToken}` } : {}),
          ...init?.headers,
        },
      });
      if (!response.ok) {
        let detail = `Request failed (${response.status})`;
        try {
          const body = await response.json();
          detail =
            typeof body.detail === "string"
              ? body.detail
              : JSON.stringify(body.detail);
        } catch {
          /* retain HTTP status */
        }
        throw new Error(detail);
      }
      return response.json() as Promise<T>;
    },
    [apiToken],
  );

  const refresh = useCallback(async () => {
    const [history, reliability] = await Promise.all([
      api<Run[]>("/api/runs"),
      api<Metrics>("/api/metrics"),
    ]);
    setRuns(history);
    setMetrics(reliability);
  }, [api]);

  useEffect(() => {
    let disposed = false;
    const load = async () => {
      try {
        const health = await api<{ auth_required: boolean }>("/api/health");
        if (disposed) return;
        setOnline(true);
        setAuthRequired(health.auth_required);
        const [items, history, reliability, config] = await Promise.all([
          api<Scenario[]>("/api/scenarios"),
          api<Run[]>("/api/runs"),
          api<Metrics>("/api/metrics"),
          api<{ llm_base_url: string; llm_model: string }>("/api/config"),
        ]);
        if (!disposed) {
          setScenarios(items);
          setRuns(history);
          setMetrics(reliability);
          if (!configLoaded.current) {
            configLoaded.current = true;
            setProvider((current) => ({
              ...current,
              base_url: config.llm_base_url,
              model: config.llm_model,
            }));
          }
        }
      } catch (e) {
        if (!disposed) setError((e as Error).message);
      }
    };
    void load();
    const heartbeat = setInterval(() => {
      void api("/api/health")
        .then(() => {
          if (!disposed) setOnline(true);
        })
        .catch(() => {
          if (!disposed) setOnline(false);
        });
    }, 10000);
    return () => {
      disposed = true;
      clearInterval(heartbeat);
    };
  }, [api]);

  useEffect(() => {
    if (!active || !run) {
      setElapsed(run?.duration_ms || 0);
      return;
    }
    const update = () =>
      setElapsed(Date.now() - new Date(run.created_at).getTime());
    update();
    const timer = setInterval(update, 100);
    return () => clearInterval(timer);
  }, [active, run]);

  useEffect(() => {
    if (!runId || replaying) return;
    let closed = false,
      socket: WebSocket | null = null,
      reconnect: ReturnType<typeof setTimeout> | undefined;
    let cursor = 0,
      finished = false;
    const append = (incoming: StreamEvent[]) => {
      const fresh = incoming.filter((event) => event.seq > cursor);
      if (!fresh.length || closed) return;
      cursor = fresh[fresh.length - 1].seq;
      setEvents((previous) => {
        const map = new Map(previous.map((event) => [event.seq, event]));
        fresh.forEach((event) => map.set(event.seq, event));
        return [...map.values()].sort((a, b) => a.seq - b.seq);
      });
      if (fresh.some((event) => event.type === "run_finished")) {
        finished = true;
        setStreamState("complete");
        void api<Run>(`/api/runs/${runId}`)
          .then((detail) => {
            if (!closed) setRun(detail);
          })
          .catch((e) => {
            if (!closed) setError(e.message);
          });
        void refresh().catch(() => undefined);
      }
    };
    const connect = () => {
      if (closed || finished) return;
      setStreamState("connecting");
      const base = API || window.location.origin;
      socket = new WebSocket(
        `${base.replace(/^http/, "ws")}/ws/runs/${runId}?after=${cursor}`,
      );
      socket.onopen = () => {
        if (!closed) {
          setStreamState("live");
          if (apiToken) socket?.send(JSON.stringify({ token: apiToken }));
        }
      };
      socket.onmessage = (message) => {
        try {
          append([JSON.parse(message.data) as StreamEvent]);
        } catch {
          setError("The event stream returned an invalid message");
        }
      };
      socket.onerror = () => {
        if (!closed) setStreamState("reconnecting");
      };
      socket.onclose = () => {
        if (!closed && !finished) {
          setStreamState("reconnecting");
          reconnect = setTimeout(connect, 1500);
        }
      };
    };
    connect();
    // Durable REST catch-up also recovers when a proxy drops WebSockets.
    const fallback = setInterval(() => {
      if (!finished)
        void api<StreamEvent[]>(`/api/runs/${runId}/events?after=${cursor}`)
          .then(append)
          .catch(() => undefined);
    }, 1800);
    return () => {
      closed = true;
      clearInterval(fallback);
      clearTimeout(reconnect);
      socket?.close();
    };
  }, [runId, replaying, api, apiToken, refresh]);

  useEffect(() => {
    terminalRef.current?.scrollTo({
      top: terminalRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [events]);
  useEffect(
    () => () => {
      if (replayTimer.current) clearInterval(replayTimer.current);
    },
    [],
  );

  useEffect(() => {
    if (!modal && !inspect) return;
    const previous = document.activeElement as HTMLElement | null;
    const dialog = document.querySelector<HTMLElement>('[role="dialog"]');
    const selectors =
      'button:not([disabled]), input, select, textarea, [tabindex="0"]';
    const first = dialog?.querySelector<HTMLElement>(selectors);
    first?.focus();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setModal(null);
        setInspect(null);
      }
      if (event.key !== "Tab" || !dialog) return;
      const items = [...dialog.querySelectorAll<HTMLElement>(selectors)];
      if (!items.length) return;
      if (event.shiftKey && document.activeElement === items[0]) {
        event.preventDefault();
        items[items.length - 1].focus();
      } else if (
        !event.shiftKey &&
        document.activeElement === items[items.length - 1]
      ) {
        event.preventDefault();
        items[0].focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = overflow;
      document.removeEventListener("keydown", onKey);
      previous?.focus();
    };
  }, [modal, inspect]);

  const nodes = useMemo(() => {
    const state: Record<string, NodeState> = {};
    for (const event of events)
      if (event.type === "node")
        state[String(event.data.node)] = event.data as unknown as NodeState;
    return state;
  }, [events]);
  const loops = events.filter((event) => event.type === "repair_loop").length;
  const lastPatch = [...events]
    .reverse()
    .find((event) => event.type === "patch");
  const before = run?.original_code ?? scenario?.code ?? "";
  const after = String(
    lastPatch?.data.code || (replaying ? "" : run?.patched_code) || "",
  );
  const terminalEvents = events.filter((event) => event.type === "terminal");
  const lastVerification = [...events]
    .reverse()
    .find((event) => event.type === "verification");
  const baseline = events.find(
    (event) => event.type === "verification" && event.data.phase === "baseline",
  );
  const timeline = events
    .filter((event) =>
      [
        "run_started",
        "baseline_started",
        "node",
        "verification",
        "repair_loop",
        "provider_retry",
        "circuit",
        "run_finished",
        "error",
      ].includes(event.type),
    )
    .slice(-5);
  const currentTokens =
    [...events].reverse().find((event) => event.type === "provider_usage")?.data
      .tokens ??
    run?.tokens ??
    0;
  const activePreset =
    Object.entries(presets).find(
      ([, preset]) =>
        preset.base_url === provider.base_url.replace(/\/$/, "") &&
        preset.model === provider.model,
    )?.[0] ?? "custom";
  const diffStats = useMemo(() => {
    if (!before || !after) return null;
    let added = 0,
      removed = 0;
    for (const part of diffLines(before, after)) {
      const count = part.value.replace(/\n$/, "").split("\n").length;
      if (part.added) added += count;
      if (part.removed) removed += count;
    }
    return { added, removed };
  }, [before, after]);
  const pipelineDone = ["triage", "auditor", "patch", "verifier"].filter(
    (id) => nodes[id]?.state === "passed",
  ).length;

  const stopReplay = () => {
    if (replayTimer.current) clearInterval(replayTimer.current);
    replayTimer.current = null;
    setReplaying(false);
  };

  async function launch(id?: string) {
    setBusy(true);
    setError("");
    stopReplay();
    const generation = ++selection.current;
    try {
      const response = await api<{ id: string }>("/api/runs", {
        method: "POST",
        body: JSON.stringify({
          ...(id ? { scenario_id: id } : custom),
          mode,
          ...(mode === "byok" ? { provider } : {}),
        }),
      });
      const detail = await api<Run>(`/api/runs/${response.id}`);
      if (selection.current !== generation) return;
      setEvents([]);
      setRun(detail);
      setSelectedScenario(id || "");
      setView("mission");
      setModal(null);
      setInspect(null);
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function selectRun(item: Run, replay = false) {
    setError("");
    stopReplay();
    const generation = ++selection.current;
    try {
      const detail = await api<Run>(`/api/runs/${item.id}`);
      if (selection.current !== generation) return;
      setRun(detail);
      setSelectedScenario(detail.scenario_id || "");
      setView("mission");
      setEvents([]);
      if (replay && terminalStatuses.has(item.status)) {
        setReplaying(true);
        setStreamState("replay");
        const saved: StreamEvent[] = [];
        let cursor = 0;
        while (true) {
          const page = await api<StreamEvent[]>(
            `/api/runs/${item.id}/events?after=${cursor}`,
          );
          if (selection.current !== generation) return;
          saved.push(...page);
          if (page.length < 1000) break;
          cursor = page[page.length - 1].seq;
        }
        let index = 0;
        replayTimer.current = setInterval(() => {
          index += 1;
          setEvents(saved.slice(0, index));
          if (index >= saved.length) stopReplay();
        }, 130);
      }
    } catch (e) {
      setError((e as Error).message);
      stopReplay();
    }
  }

  async function download() {
    if (!run) return;
    try {
      const response = await fetch(`${API}/api/runs/${run.id}/patch`, {
        headers: apiToken ? { Authorization: `Bearer ${apiToken}` } : {},
      });
      if (!response.ok) throw new Error("Patch download is unavailable");
      const url = URL.createObjectURL(await response.blob()),
        anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `sentinelflow-${run.id.slice(0, 8)}.patch`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function cancel() {
    if (!run) return;
    try {
      await api(`/api/runs/${run.id}/cancel`, { method: "POST" });
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function olderRuns() {
    setBusy(true);
    try {
      const page = await api<Run[]>(`/api/runs?limit=50&offset=${runs.length}`);
      setRuns((current) => [
        ...new Map(
          [...current, ...page].map((item) => [item.id, item]),
        ).values(),
      ]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function eventLabel(event: StreamEvent) {
    const d = event.data;
    if (event.type === "node")
      return `${String(d.node)[0].toUpperCase() + String(d.node).slice(1)} ${d.state === "running" ? "started" : d.state === "passed" ? "completed" : "rejected candidate"}`;
    if (event.type === "verification")
      return `${d.phase === "baseline" ? "Baseline" : "Sandbox"} tests ${d.passed ? "passed" : "failed"} · exit ${d.exit_code}`;
    if (event.type === "repair_loop")
      return `Feedback routed to Patch · attempt ${d.next_attempt}`;
    if (event.type === "run_finished")
      return `Run ${d.status} · ${formatTime(Number(d.duration_ms))}`;
    if (event.type === "provider_retry")
      return `Provider retry ${d.attempt} · ${d.reason}`;
    if (event.type === "circuit") return `Circuit breaker ${d.state}`;
    if (event.type === "error") return String(d.message);
    return event.type === "baseline_started"
      ? "Reproducing incident in sandbox"
      : "Orchestration run started";
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a
          className="brand"
          href="#"
          onClick={(e) => {
            e.preventDefault();
            setView("mission");
          }}
        >
          <span className="brand-mark">
            <ShieldCheck size={25} />
          </span>
          <span>
            Sentinel<span className="brand-light">Flow</span>
            <small>AUTONOMOUS ENGINEERING</small>
          </span>
        </a>
        <div className="workspace-picker">
          <span className="workspace-avatar">S</span>
          <span>
            Sentinel workspace<small>Local environment</small>
          </span>
          <ChevronDown size={14} />
        </div>
        <div className="nav-caption">WORKSPACE</div>
        <nav aria-label="Main navigation">
          <button
            className={view === "mission" ? "nav-item selected" : "nav-item"}
            onClick={() => setView("mission")}
          >
            <Layers3 size={17} />
            Mission Control<span className="nav-key">01</span>
          </button>
          <button
            className={view === "history" ? "nav-item selected" : "nav-item"}
            onClick={() => {
              setView("history");
              void refresh().catch((e) => setError(e.message));
            }}
          >
            <History size={17} />
            Run history<span className="nav-count">{metrics.total_runs}</span>
          </button>
          <button
            className={view === "guide" ? "nav-item selected" : "nav-item"}
            onClick={() => setView("guide")}
          >
            <BookOpen size={17} />
            Field guide
          </button>
        </nav>
        <div className="nav-caption second-caption">CONFIGURATION</div>
        <button className="nav-item" onClick={() => setModal("provider")}>
          <Settings2 size={17} />
          Model connection
          <ChevronRight size={13} className="ml-auto" />
        </button>
        <div className="sidebar-spacer" />
        <div className="engine-card">
          <span className="engine-card-icon">
            <Zap size={17} />
          </span>
          <b>{mode === "deterministic" ? "Zero-key engine" : "BYOK engine"}</b>
          <p>
            {mode === "deterministic"
              ? "Real code. Real tests.\nNo API key required."
              : `${provider.model}\n${activePreset === "custom" ? "OpenAI-compatible adapter" : `${presets[activePreset].label} · OpenAI-compatible`}`}
          </p>
          <button onClick={() => setModal("provider")}>
            Configure engine <ArrowRight size={13} />
          </button>
        </div>
        <div className="sidebar-bottom">
          <span className={`status-dot ${online ? "" : "offline"}`} />
          <span>
            {online ? "All systems operational" : "Backend disconnected"}
          </span>
          <span className="version">v1.0</span>
        </div>
        <button className="profile" onClick={() => setView("guide")}>
          <span className="profile-avatar">SF</span>
          <span>
            Local operator<small>Mission administrator</small>
          </span>
          <CircleHelp size={16} />
        </button>
      </aside>

      <div className="main-shell">
        <div className="aurora" aria-hidden="true">
          <i />
          <i />
          <i />
        </div>
        <header className="topbar">
          <div className="breadcrumbs">
            <span>Workspace</span>
            <ChevronRight size={13} />
            <strong>
              {view === "mission"
                ? "Mission Control"
                : view === "history"
                  ? "Run history"
                  : "Field guide"}
            </strong>
          </div>
          <div className="topbar-right">
            <span className="local-badge">
              <span className="status-dot" /> LOCAL
            </span>
            <span className="topbar-divider" />
            <button onClick={() => setModal("provider")}>
              <KeyRound size={14} />
              {mode === "deterministic" ? "Zero-key mode" : provider.model}
              <ChevronDown size={12} />
            </button>
          </div>
        </header>
        <main>
          {error && (
            <div className="error-banner" role="alert">
              <Unplug size={17} />
              <span>{error}</span>
              {authRequired && (
                <button onClick={() => setModal("provider")}>
                  Set access token
                </button>
              )}
              <button aria-label="Dismiss error" onClick={() => setError("")}>
                <X size={16} />
              </button>
            </div>
          )}
          <div className="page-heading">
            <div>
              <div className="eyebrow">
                <span className="mini-line" /> ENGINEERING, ON AUTOPILOT
              </div>
              <h1>
                {view === "mission"
                  ? "Mission Control"
                  : view === "history"
                    ? "Every run. Every decision."
                    : "Inside the repair loop."}
              </h1>
              <p>
                {view === "mission"
                  ? "Detect the failure. Trace the cause. Ship a verified fix."
                  : view === "history"
                    ? "A durable record of patches, verification evidence, and agent decisions."
                    : "Four specialized agents. One independent acceptance gate."}
              </p>
              {view === "mission" && (
                <div className="hero-pills">
                  <span>
                    <GitBranch size={12} /> 4 agents · enforced DAG
                  </span>
                  <span>
                    <Terminal size={12} /> Real sandbox execution
                  </span>
                  <span>
                    <ShieldCheck size={12} /> Verifier-gated success
                  </span>
                </div>
              )}
            </div>
            <button
              className="secondary-button"
              onClick={() => setModal("custom")}
            >
              <Plus size={15} />
              Custom incident
            </button>
          </div>

          <section className="metrics-grid" aria-label="Reliability metrics">
            <Metric
              icon={Activity}
              label="Verified pass rate"
              value={
                metrics.completed_runs
                  ? `${Math.round(metrics.pass_rate * 100)}%`
                  : "—"
              }
              note={`${metrics.passed_runs} / ${metrics.completed_runs} completed runs`}
              accent
              ratio={
                metrics.completed_runs
                  ? Math.round(metrics.pass_rate * 100)
                  : undefined
              }
            />
            <Metric
              icon={RotateCcw}
              label="Mean repair loops"
              value={
                metrics.completed_runs
                  ? metrics.mean_repair_loops.toFixed(1)
                  : "—"
              }
              note="Feedback cycles after first attempt"
              tone="violet"
            />
            <Metric
              icon={Clock3}
              label="P95 repair latency"
              value={
                metrics.completed_runs
                  ? formatTime(metrics.p95_latency_ms)
                  : "—"
              }
              note="End-to-end · completed runs"
              tone="amber"
            />
            <Metric
              icon={ShieldCheck}
              label="Incidents processed"
              value={String(metrics.total_runs).padStart(2, "0")}
              note={`${metrics.total_tokens.toLocaleString()} provider tokens used`}
              tone="blue"
            />
          </section>

          {view === "mission" && (
            <>
              <section className="scenario-section">
                <div className="section-label">
                  <span>BREAK SOMETHING. WATCH IT HEAL.</span>
                  <span>
                    3 real incidents <span className="small-dot">·</span> click
                    to launch <ArrowDownToLine size={12} />
                  </span>
                </div>
                <div className="scenario-grid">
                  {scenarios.map((item, index) => {
                    const Icon = icons[index];
                    return (
                      <button
                        disabled={busy || active}
                        key={item.id}
                        className={`scenario-card ${selectedScenario === item.id ? "chosen" : ""}`}
                        onClick={() => void launch(item.id)}
                        aria-label={`Launch ${item.title}`}
                      >
                        <div className={`scenario-icon scenario-${index}`}>
                          <Icon size={19} />
                        </div>
                        <div className="scenario-info">
                          <div className="scenario-topline">
                            <span>INCIDENT 0{index + 1}</span>
                            <span className={`severity ${item.severity}`}>
                              {item.severity}
                            </span>
                          </div>
                          <h3>{item.title}</h3>
                          <p>{item.subtitle}</p>
                          <div className="scenario-tags">
                            <span>{item.tags[0]}</span>
                            <span>
                              {item.language === "python"
                                ? "Python"
                                : "JavaScript"}
                            </span>
                          </div>
                        </div>
                        <span className="scenario-arrow">
                          <span>Launch</span>
                          <ArrowRight size={14} />
                        </span>
                      </button>
                    );
                  })}
                </div>
                {!scenarios.length && (
                  <div className="empty-state">
                    {online
                      ? authRequired && !apiToken
                        ? "Connect your access token to load incidents."
                        : "Loading the incident library…"
                      : "Connecting to the SentinelFlow backend…"}
                  </div>
                )}
              </section>

              <section className="panel orchestration-panel">
                <div className="panel-header">
                  <div className="panel-title">
                    <GitBranch size={16} />
                    <h2>Agent orchestration</h2>
                    <span className="soft-badge">DAG</span>
                  </div>
                  <div className="panel-controls">
                    {run && (
                      <span
                        className={`run-status ${run.status}`}
                        data-testid="run-status"
                      >
                        {replaying ? "REPLAYING" : run.status.toUpperCase()}
                      </span>
                    )}
                    <span className="run-id">
                      {run
                        ? `RUN / ${run.id.slice(0, 8)}`
                        : "AWAITING INCIDENT"}
                    </span>
                    {active ? (
                      <button
                        className="stop-button"
                        onClick={() => void cancel()}
                      >
                        <Square size={11} /> Stop
                      </button>
                    ) : (
                      <button
                        className="launch-button"
                        disabled={busy || !scenario || !online}
                        onClick={() => void launch(selectedScenario)}
                      >
                        {busy ? (
                          <LoaderCircle size={13} className="spin" />
                        ) : (
                          <Play size={12} fill="currentColor" />
                        )}
                        Run incident
                      </button>
                    )}
                  </div>
                </div>
                <div
                  className={`pipeline-bar ${run ? run.status : "idle"} ${active ? "active" : ""}`}
                  aria-hidden="true"
                >
                  <span style={{ width: `${pipelineDone * 25}%` }} />
                </div>
                <Dag
                  nodes={nodes}
                  loops={loops}
                  onInspect={setInspect}
                  active={active || replaying}
                />
                {run && (
                  <div className={`run-result ${run.status}`}>
                    <span>
                      {run.status === "passed" ? (
                        <CheckCheck size={16} />
                      ) : active ? (
                        <LoaderCircle className="spin" size={16} />
                      ) : (
                        <ShieldEllipsis size={16} />
                      )}
                      <b>
                        {replaying
                          ? "Replaying persisted execution evidence"
                          : run.status === "passed"
                            ? "Patch verified. Regression tests passed."
                            : active
                              ? "Agents are investigating this incident…"
                              : run.error || `Run ${run.status}`}
                      </b>
                    </span>
                    <span>
                      {formatTime(elapsed)}
                      <i />
                      {run.attempts || 0} attempt{run.attempts === 1 ? "" : "s"}
                      <i />
                      {String(currentTokens)} tokens
                    </span>
                  </div>
                )}
              </section>

              <div className="evidence-grid">
                <section className="panel diff-panel">
                  <div className="panel-header">
                    <div className="panel-title">
                      <FileCode2 size={15} />
                      <h2>Patch review</h2>
                      <span className="soft-badge">
                        {run?.language === "javascript" ||
                        (!run && scenario?.language === "javascript")
                          ? "app.js"
                          : "app.py"}
                      </span>
                      {diffStats && (
                        <span className="diff-stats" aria-label="Diff size">
                          <b className="plus">+{diffStats.added}</b>
                          <b className="minus">−{diffStats.removed}</b>
                        </span>
                      )}
                    </div>
                    <div className="panel-controls">
                      {diffStats && (
                        <div
                          className="seg-toggle"
                          role="group"
                          aria-label="Diff view mode"
                        >
                          <button
                            type="button"
                            className={!diffFocus ? "active" : ""}
                            onClick={() => setDiffFocus(false)}
                          >
                            Full
                          </button>
                          <button
                            type="button"
                            className={diffFocus ? "active" : ""}
                            onClick={() => setDiffFocus(true)}
                          >
                            Hunks
                          </button>
                        </div>
                      )}
                      <button
                        aria-label="Copy patch"
                        disabled={!lastPatch && !run?.diff}
                        onClick={() => {
                          void navigator.clipboard
                            .writeText(
                              String(lastPatch?.data.diff || run?.diff || ""),
                            )
                            .then(() => {
                              setCopied(true);
                              setTimeout(() => setCopied(false), 1500);
                            })
                            .catch(() =>
                              setError(
                                "Clipboard access unavailable; use Download patch.",
                              ),
                            );
                        }}
                      >
                        {copied ? <Check size={15} /> : <Copy size={15} />}
                      </button>
                      <button
                        aria-label="Download patch"
                        disabled={!lastPatch && !run?.diff}
                        onClick={() => void download()}
                      >
                        <ArrowDownToLine size={15} />
                      </button>
                    </div>
                  </div>
                  <div className="diff-headings">
                    <span>
                      <i className="diff-dot red" />
                      Original source
                    </span>
                    <span>
                      <i className="diff-dot green" />
                      {after ? "Proposed repair" : "Awaiting repair"}
                      {run?.status === "passed" && <b>VERIFIED</b>}
                    </span>
                  </div>
                  <DiffViewer
                    before={before}
                    after={after}
                    changesOnly={diffFocus}
                  />
                  <div className="panel-footer">
                    <span>
                      <GitBranch size={12} />
                      {after
                        ? "Unified diff available"
                        : "Source preview · select an incident"}
                    </span>
                    <span>
                      {lastPatch
                        ? `risk ${Math.round(Number(lastPatch.data.risk_score) * 100)}%`
                        : "Independent tests preserved"}
                    </span>
                  </div>
                </section>
                <section className="panel terminal-panel">
                  <div className="panel-header">
                    <div className="panel-title">
                      <span className="traffic" aria-hidden="true">
                        <i />
                        <i />
                        <i />
                      </span>
                      <Terminal size={16} />
                      <h2>Sandbox terminal</h2>
                    </div>
                    <span
                      className={`stream-label ${active ? "streaming" : ""}`}
                    >
                      <span className="status-dot" />
                      {replaying
                        ? "REPLAY"
                        : streamState === "live"
                          ? "LIVE OUTPUT"
                          : streamState === "reconnecting"
                            ? "RECONNECTING"
                            : streamState === "complete"
                              ? "COMPLETE"
                              : "ISOLATED PROCESS"}
                    </span>
                  </div>
                  <div className="terminal-tabs">
                    <span>
                      <Terminal size={12} /> pytest / stdout
                    </span>
                    <span>
                      temp workspace <LockKeyhole size={11} />
                    </span>
                  </div>
                  <div
                    className="terminal-output"
                    ref={terminalRef}
                    tabIndex={0}
                    aria-label="Live pytest output"
                    data-testid="terminal"
                  >
                    {!terminalEvents.length ? (
                      <div className="terminal-welcome">
                        <span className="terminal-comment">
                          # SentinelFlow verification sandbox
                        </span>
                        <br />
                        <span className="terminal-comment">
                          # Real subprocesses. Unchanged regression tests.
                        </span>
                        <br />
                        <br />
                        <span className="prompt">❯</span> waiting for incident
                        <span className="cursor" />
                        <br />
                        <br />
                        <span className="terminal-dim">
                          Launch a scenario to reproduce the failure.
                        </span>
                      </div>
                    ) : (
                      terminalEvents.map((event, idx) => {
                        const phase = String(event.data.phase || "");
                        const prevPhase =
                          idx > 0
                            ? String(terminalEvents[idx - 1].data.phase || "")
                            : "";
                        const isBaseline = phase === "baseline";
                        const showPhase = phase && phase !== prevPhase;
                        return (
                          <div
                            className={`terminal-chunk ${isBaseline ? "baseline" : "candidate"} ${event.data.stream === "system" ? "system" : ""} ${event.data.stream === "stderr" ? "stderr" : ""}`}
                            key={event.seq}
                          >
                            {showPhase && (
                              <div
                                className={`terminal-phase ${isBaseline ? "baseline" : "candidate"}`}
                              >
                                <span
                                  className={`diff-dot ${isBaseline ? "red" : "green"}`}
                                />
                                <span>
                                  {isBaseline
                                    ? "BASELINE REPRODUCTION"
                                    : `CANDIDATE VERIFICATION · ${phase.toUpperCase()}`}
                                </span>
                              </div>
                            )}
                            <TerminalText text={String(event.data.text)} />
                          </div>
                        );
                      })
                    )}
                  </div>
                  <div className="terminal-footer">
                    <span>
                      {baseline ? (
                        <>
                          <span
                            className={`diff-dot ${baseline.data.passed ? "green" : "red"}`}
                          />
                          Baseline {baseline.data.passed ? "passed" : "failed"}
                        </>
                      ) : (
                        <>
                          <span className="diff-dot muted" />
                          No execution yet
                        </>
                      )}
                    </span>
                    <ArrowRight size={12} />
                    <span>
                      {lastVerification &&
                      lastVerification.data.phase !== "baseline" ? (
                        <>
                          <span
                            className={`diff-dot ${lastVerification.data.passed ? "green" : "red"}`}
                          />
                          Candidate{" "}
                          {lastVerification.data.passed ? "passed" : "failed"}
                        </>
                      ) : (
                        "Awaiting candidate"
                      )}
                    </span>
                  </div>
                </section>
              </div>

              {lastPatch && (
                <div className="rationale">
                  <Sparkles size={14} />
                  <span>
                    <b>Agent rationale</b>
                    {String(lastPatch.data.rationale)}
                  </span>
                </div>
              )}
              <section className="activity-section">
                <div className="section-label">
                  <span>
                    <Radio size={13} /> EXECUTION FEED
                  </span>
                  <span>
                    {run
                      ? `${events.length} journaled events`
                      : "No active run"}
                  </span>
                </div>
                <div className="activity-list">
                  {timeline.length ? (
                    timeline.map((event) => (
                      <div className="activity-row" key={event.seq}>
                        <span
                          className={`activity-dot ${event.type === "repair_loop" ? "amber-dot" : ""}`}
                        />
                        <span>{eventLabel(event)}</span>
                        <time>
                          {new Date(event.timestamp).toLocaleTimeString([], {
                            hour12: false,
                          })}
                        </time>
                        <span className="event-seq">
                          #{event.seq.toString().padStart(3, "0")}
                        </span>
                      </div>
                    ))
                  ) : (
                    <div className="activity-empty">
                      <span className="status-dot muted" />
                      All quiet. Your next verified fix starts with an incident.
                    </div>
                  )}
                </div>
              </section>
            </>
          )}

          {view === "history" && (
            <section className="panel history-panel">
              <div className="panel-header">
                <div className="panel-title">
                  <History size={16} />
                  <h2>Run journal</h2>
                  <span className="soft-badge">SQLite</span>
                </div>
                <button
                  className="text-button"
                  onClick={() =>
                    void refresh().catch((e) => setError(e.message))
                  }
                >
                  <RotateCcw size={13} /> Refresh
                </button>
              </div>
              {!runs.length ? (
                <div className="empty-state">
                  <History size={30} />
                  <h3>Your run journal starts here.</h3>
                  <p>
                    Launch a real incident from Mission Control. Every agent
                    decision and test result is saved automatically.
                  </p>
                  <button
                    className="primary-button"
                    onClick={() => setView("mission")}
                  >
                    Open Mission Control <ArrowRight size={14} />
                  </button>
                </div>
              ) : (
                <div className="history-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>INCIDENT / RUN</th>
                        <th>STATUS</th>
                        <th>ATTEMPTS</th>
                        <th>LATENCY</th>
                        <th>ENGINE</th>
                        <th>REPLAY</th>
                      </tr>
                    </thead>
                    <tbody>
                      {runs.map((item) => (
                        <tr key={item.id}>
                          <td>
                            <button
                              className="history-title"
                              onClick={() => void selectRun(item)}
                            >
                              {item.title}
                              <small>
                                {item.id.slice(0, 8)} <span>·</span>{" "}
                                {new Date(item.created_at).toLocaleString()}
                              </small>
                            </button>
                          </td>
                          <td>
                            <span className={`run-status ${item.status}`}>
                              {item.status}
                            </span>
                          </td>
                          <td>{item.attempts} / 3</td>
                          <td>{formatTime(item.duration_ms)}</td>
                          <td>
                            <span className="soft-badge">
                              {item.mode === "deterministic"
                                ? "Zero-key"
                                : "BYOK"}
                            </span>
                          </td>
                          <td>
                            <button
                              className="replay-button"
                              aria-label={`Replay ${item.title}`}
                              onClick={() => void selectRun(item, true)}
                            >
                              <Play size={13} />
                              {terminalStatuses.has(item.status)
                                ? "Replay"
                                : "Watch"}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {view === "history" &&
            runs.length > 0 &&
            runs.length < metrics.total_runs && (
              <div className="history-pagination">
                <span>
                  {runs.length} of {metrics.total_runs} runs
                </span>
                <button
                  className="secondary-button"
                  disabled={busy}
                  onClick={() => void olderRuns()}
                >
                  {busy ? (
                    <LoaderCircle size={13} className="spin" />
                  ) : (
                    <History size={13} />
                  )}
                  Load older runs
                </button>
              </div>
            )}
          {view === "guide" && (
            <div className="guide-grid">
              <section className="panel guide-card">
                <div className="guide-icon">
                  <GitBranch size={24} />
                </div>
                <h2>Evidence before confidence.</h2>
                <p>
                  Every incident starts by executing the original code against
                  its regression tests. Triage structures that evidence. Auditor
                  locates risky AST nodes and security patterns. Patch proposes
                  a minimal change. Verifier compiles the candidate and reruns
                  the same tests in a fresh temporary workspace.
                </p>
                <p>
                  If verification fails, real output returns to Patch for up to
                  three attempts. Critical static findings also block
                  acceptance. Only a successful verifier can mark a run as
                  passed.
                </p>
                <button
                  className="secondary-button"
                  onClick={() => setView("mission")}
                >
                  <ArrowLeft size={14} /> Back to Mission Control
                </button>
              </section>
              <section className="panel guide-card">
                <div className="guide-icon purple">
                  <KeyRound size={24} />
                </div>
                <h2>Two engines. One acceptance gate.</h2>
                <p>
                  The zero-key engine repairs the three bundled scenarios and a
                  supported Python range boundary pattern using deterministic
                  source transformations. It does not use a language model.
                </p>
                <p>
                  BYOK sends source, audit findings, and verification feedback
                  to your OpenAI-compatible chat-completions endpoint. Keys stay
                  in memory and are never intentionally persisted. Configure
                  Agnes AI, OpenAI, Gemini, OpenRouter, or your own compatible
                  gateway.
                </p>
                <p className="guide-note">
                  The subprocess sandbox uses source policy checks, a sanitized
                  environment, time and output limits. It is not a VM security
                  boundary. Keep the service local; use stronger per-run
                  isolation for hostile code.
                </p>
                <button
                  className="secondary-button"
                  onClick={() => setModal("provider")}
                >
                  Connect a model <ExternalLink size={13} />
                </button>
              </section>
            </div>
          )}
          <footer className="main-footer">
            <span>
              <ShieldCheck size={13} /> Built to verify. Designed to recover.
            </span>
            <span>
              SentinelFlow <span className="small-dot">/</span> self-healing
              engineering
            </span>
          </footer>
        </main>
      </div>

      <nav className="mobile-nav" aria-label="Mobile navigation">
        <button
          className={view === "mission" ? "active" : ""}
          onClick={() => setView("mission")}
        >
          <Layers3 size={17} />
          <span>Mission</span>
        </button>
        <button
          className={view === "history" ? "active" : ""}
          onClick={() => {
            setView("history");
            void refresh().catch((e) => setError(e.message));
          }}
        >
          <History size={17} />
          <span>History</span>
        </button>
        <button
          className={view === "guide" ? "active" : ""}
          onClick={() => setView("guide")}
        >
          <BookOpen size={17} />
          <span>Guide</span>
        </button>
        <button onClick={() => setModal("provider")}>
          <Settings2 size={17} />
          <span>Connection</span>
        </button>
      </nav>

      {inspect && (
        <div className="drawer-backdrop" onClick={() => setInspect(null)}>
          <aside
            className="inspector"
            role="dialog"
            aria-modal="true"
            aria-label={`${inspect} agent output`}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="panel-header">
              <div className="panel-title">
                <Code2 size={16} />
                <h2>
                  {inspect[0].toUpperCase() + inspect.slice(1)} inspection
                </h2>
              </div>
              <button
                aria-label="Close inspection"
                onClick={() => setInspect(null)}
              >
                <X size={18} />
              </button>
            </div>
            <div className="inspector-body">
              <div className="inspector-top">
                <span className="eyebrow">STRUCTURED AGENT OUTPUT</span>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => {
                    const payload = JSON.stringify(
                      nodes[inspect] || { state: "waiting" },
                      null,
                      2,
                    );
                    void navigator.clipboard
                      .writeText(payload)
                      .then(() => {
                        setJsonCopied(true);
                        setTimeout(() => setJsonCopied(false), 1500);
                      })
                      .catch(() => undefined);
                  }}
                >
                  {jsonCopied ? <Check size={13} /> : <Copy size={13} />}
                  {jsonCopied ? "Copied" : "Copy JSON"}
                </button>
              </div>
              <h3>{nodes[inspect]?.state || "Awaiting execution"}</h3>
              {nodes[inspect] && (
                <div className="inspector-pills">
                  <span className={`run-status ${nodes[inspect].state}`}>
                    {nodes[inspect].state}
                  </span>
                  <span className="soft-badge">
                    {nodes[inspect].duration_ms.toLocaleString()} ms
                  </span>
                  {nodes[inspect].attempt > 0 && (
                    <span className="soft-badge">
                      attempt {nodes[inspect].attempt} / 3
                    </span>
                  )}
                </div>
              )}
              <p>
                Node output is persisted in the run journal and replayed from
                the same event stream.
              </p>
              <JsonView
                value={
                  nodes[inspect] || {
                    state: "waiting",
                    message:
                      "Launch an incident to inspect this agent’s live output.",
                  }
                }
              />
            </div>
          </aside>
        </div>
      )}

      {modal && (
        <div className="modal-backdrop" onClick={() => setModal(null)}>
          <section
            className={`modal ${modal === "custom" ? "wide-modal" : ""}`}
            role="dialog"
            aria-modal="true"
            aria-label={
              modal === "custom" ? "Custom incident" : "Model connection"
            }
            onClick={(e) => e.stopPropagation()}
          >
            <div className="modal-header">
              <div>
                <span className="eyebrow">
                  {modal === "custom"
                    ? "BRING YOUR OWN BUG"
                    : "ENGINE CONFIGURATION"}
                </span>
                <h2>
                  {modal === "custom"
                    ? "Investigate custom code"
                    : "Model connection"}
                </h2>
              </div>
              <button aria-label="Close dialog" onClick={() => setModal(null)}>
                <X size={19} />
              </button>
            </div>
            {modal === "provider" ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  setModal(null);
                  setError("");
                }}
              >
                <div className="mode-options">
                  <button
                    type="button"
                    className={
                      mode === "deterministic"
                        ? "mode-option active"
                        : "mode-option"
                    }
                    onClick={() => setMode("deterministic")}
                  >
                    <Zap size={18} />
                    <b>Zero-key</b>
                    <small>Deterministic, live repairs</small>
                  </button>
                  <button
                    type="button"
                    className={
                      mode === "byok" ? "mode-option active" : "mode-option"
                    }
                    onClick={() => setMode("byok")}
                  >
                    <Sparkles size={18} />
                    <b>Bring your key</b>
                    <small>Agnes · any OpenAI-compatible API</small>
                  </button>
                </div>
                {mode === "byok" && (
                  <>
                    <div className="preset-field">
                      <span className="field-label">Provider preset</span>
                      <div
                        className="preset-grid"
                        role="radiogroup"
                        aria-label="Provider preset"
                      >
                        {Object.entries(presets).map(([key, preset]) => (
                          <button
                            type="button"
                            role="radio"
                            aria-checked={activePreset === key}
                            key={key}
                            className={`preset-chip ${activePreset === key ? "active" : ""} ${key}`}
                            onClick={() =>
                              setProvider((p) => ({
                                ...p,
                                base_url: preset.base_url,
                                model: preset.model,
                              }))
                            }
                          >
                            <b>
                              {preset.label}
                              {key === "agnes" && <em>Featured</em>}
                            </b>
                            <small>{preset.note}</small>
                          </button>
                        ))}
                        <span
                          className={`preset-chip custom ${activePreset === "custom" ? "active" : ""}`}
                          aria-hidden="true"
                        >
                          <b>Custom</b>
                          <small>Any compatible gateway</small>
                        </span>
                      </div>
                    </div>
                    <label>
                      API base URL
                      <input
                        type="url"
                        required
                        value={provider.base_url}
                        onChange={(e) =>
                          setProvider({ ...provider, base_url: e.target.value })
                        }
                      />
                    </label>
                    <label>
                      Model
                      <input
                        required
                        value={provider.model}
                        onChange={(e) =>
                          setProvider({ ...provider, model: e.target.value })
                        }
                      />
                    </label>
                    <label>
                      API key
                      <input
                        type="password"
                        autoComplete="off"
                        placeholder="Leave empty to use server LLM_API_KEY"
                        value={provider.api_key}
                        onChange={(e) =>
                          setProvider({ ...provider, api_key: e.target.value })
                        }
                      />
                    </label>
                    <p className="form-note">
                      <LockKeyhole size={13} />
                      Stored in memory for this tab only. Source is sent to your
                      chosen provider. No connection is made until you run an
                      incident.
                    </p>
                  </>
                )}
                <label>
                  SentinelFlow access token{" "}
                  <span className="optional">
                    {authRequired
                      ? "Required by server"
                      : "Optional · if enabled on server"}
                  </span>
                  <input
                    type="password"
                    autoComplete="off"
                    value={apiToken}
                    onChange={(e) => setApiToken(e.target.value)}
                    placeholder="SENTINELFLOW_API_TOKEN"
                  />
                </label>
                <button className="primary-button full-width" type="submit">
                  Save connection <Check size={15} />
                </button>
              </form>
            ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void launch();
                }}
              >
                <p className="form-description">
                  Paste Python source and independent pytest regression tests.
                  Import the source as <code>app</code>. The supplied example
                  reproduces and repairs a real off-by-one error.
                </p>
                <label>
                  Incident title
                  <input
                    required
                    maxLength={120}
                    value={custom.title}
                    onChange={(e) =>
                      setCustom({ ...custom, title: e.target.value })
                    }
                  />
                </label>
                <div className="custom-code-grid">
                  <label>
                    Source · app.py
                    <textarea
                      spellCheck={false}
                      required
                      value={custom.code}
                      onChange={(e) =>
                        setCustom({ ...custom, code: e.target.value })
                      }
                    />
                  </label>
                  <label>
                    Regression tests · pytest
                    <textarea
                      spellCheck={false}
                      required
                      value={custom.tests}
                      onChange={(e) =>
                        setCustom({ ...custom, tests: e.target.value })
                      }
                    />
                  </label>
                </div>
                <label>
                  CI logs / security alert
                  <textarea
                    className="logs-input"
                    value={custom.logs}
                    onChange={(e) =>
                      setCustom({ ...custom, logs: e.target.value })
                    }
                  />
                </label>
                <p className="form-note">
                  Zero-key repairs supported patterns. Choose BYOK for broader
                  repairs. Execution rejects imports and operations outside the
                  sandbox policy.
                </p>
                <button
                  className="primary-button full-width"
                  disabled={busy || active}
                  type="submit"
                >
                  {busy ? (
                    <LoaderCircle size={15} className="spin" />
                  ) : (
                    <Play size={14} />
                  )}{" "}
                  Launch investigation
                </button>
              </form>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

function Metric({
  icon: Icon,
  label,
  value,
  note,
  accent = false,
  tone = "mint",
  ratio,
}: {
  icon: LucideIcon;
  label: string;
  value: string;
  note: string;
  accent?: boolean;
  tone?: "mint" | "violet" | "amber" | "blue";
  ratio?: number;
}) {
  return (
    <div className={`metric-card tone-${tone}`}>
      <div className="metric-label">
        <span>{label}</span>
        <span className="metric-icon">
          <Icon size={15} />
        </span>
      </div>
      <div className={`metric-value ${accent ? "mint-text" : ""}`}>
        {value}
        {accent && value !== "—" && (
          <span className="metric-indicator">
            <CheckCheck size={14} /> VERIFIED
          </span>
        )}
      </div>
      <p>{note}</p>
      {typeof ratio === "number" && (
        <div className="metric-bar" aria-hidden="true">
          <span style={{ width: `${Math.max(0, Math.min(100, ratio))}%` }} />
        </div>
      )}
    </div>
  );
}

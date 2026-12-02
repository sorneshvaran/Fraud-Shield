import React, {
  useEffect,
  useState,
  useCallback,
  useRef,
  useContext,
  createContext,
} from "react";
import {
  LayoutDashboard,
  ArrowLeftRight,
  ShieldAlert,
  Users,
  ChartNoAxesCombined,
  ClipboardList,
  Activity,
  Search,
  Bell,
  ChevronLeft,
  ChevronRight,
  ArrowUpRight,
  RefreshCw,
  ShieldCheck,
  Sun,
  Moon,
  Menu,
  X,
  AlertTriangle,
  CheckCircle2,
  Clock3,
  Database,
  BrainCircuit,
  GitBranch,
  Plus,
  FileSearch,
  Info,
  SlidersHorizontal,
  Copy,
  ExternalLink,
  Upload,
  Sparkles,
} from "lucide-react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  BarChart,
  Bar,
  Cell,
  PieChart,
  Pie,
} from "recharts";
import { apiRoot, request, qs, subscribeChanges } from "./api";
import Assistant from "./Assistant.jsx";
const menu = [
  ["overview", "Overview", LayoutDashboard],
  ["transactions", "Transactions", ArrowLeftRight],
  ["import", "Import transactions", Upload],
  ["predictions", "Fraud detection", ShieldAlert],
  ["customers", "Customers", Users],
  ["analytics", "Analytics", ChartNoAxesCombined],
  ["cases", "Investigations", ClipboardList],
  ["assistant", "AI assistant", Sparkles],
  ["monitoring", "System monitoring", Activity],
  ["models", "Model management", GitBranch],
  ["comparisons", "Model comparisons", ChartNoAxesCombined],
];
const money = (v) =>
  v === null || v === undefined
    ? "—"
    : new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        maximumFractionDigits: 0,
      }).format(Number(v));
const num = (v) =>
  v === null || v === undefined
    ? "—"
    : new Intl.NumberFormat("en-IN").format(Number(v));
const shortDate = (v) =>
  v
    ? new Date(v).toLocaleString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
const text = (v) =>
  v === null || v === undefined || v === "" ? "—" : String(v);
function useApi(path, dependencies = []) {
  const [state, set] = useState({ data: null, loading: true, error: "" });
  const lastPath = useRef(null);
  const { active } = useContext(MotionContext);
  useEffect(() => {
    if (!path) {
      lastPath.current = null;
      set({ data: null, loading: false, error: "" });
      return;
    }
    const changed = lastPath.current !== path;
    lastPath.current = path;
    const ac = new AbortController();
    let pending = false,
      queued = false;
    if (changed) set({ data: null, loading: true, error: "" });
    const refresh = async () => {
      if (ac.signal.aborted) return;
      if (pending) {
        queued = true;
        return;
      }
      pending = true;
      try {
        const data = await request(path, { signal: ac.signal });
        if (!ac.signal.aborted)
          set((s) =>
            !s.loading &&
            !s.error &&
            JSON.stringify(s.data) === JSON.stringify(data)
              ? s
              : { data, loading: false, error: "" },
          );
      } catch (e) {
        if (!ac.signal.aborted && e.name !== "AbortError")
          set((s) => ({ ...s, loading: false, error: e.message }));
      } finally {
        pending = false;
        if (queued && !ac.signal.aborted) {
          queued = false;
          refresh();
        }
      }
    };
    const unsubscribe = subscribeChanges(refresh);
    refresh();
    return () => {
      unsubscribe();
      ac.abort();
    };
  }, [path, active, ...dependencies]);
  return state;
}
function ErrorBox({ message }) {
  return message ? (
    <div className="error">
      <AlertTriangle size={17} />
      <span>{message}</span>
    </div>
  ) : null;
}
function Loading() {
  return (
    <div className="mono-skeleton" role="status" aria-label="Loading">
      <i />
      <i />
      <i />
    </div>
  );
}
function Empty({ children = "No records found." }) {
  return (
    <div className="empty">
      <FileSearch size={27} />
      <p>{children}</p>
    </div>
  );
}
const MotionContext = createContext({ active: "", intro: false });
function CountUp({ value }) {
  const { active, intro } = useContext(MotionContext);
  const ref = useRef(null),
    previous = useRef(0),
    page = useRef("");
  const raw = String(value ?? "—");
  const match = raw.match(/^([₹$£€]?\s*)(-?\d[\d,]*)(\.\d+)?(%?)$/);
  const target = match
    ? Number((match[2] + (match[3] || "")).replaceAll(",", ""))
    : NaN;
  const [shown, setShown] = useState(raw);
  useEffect(() => {
    if (!Number.isFinite(target)) {
      setShown(raw);
      previous.current = 0;
      return;
    }
    if (intro || !ref.current?.getClientRects().length) return;
    const reset = page.current !== active;
    page.current = active;
    const from = reset ? 0 : previous.current,
      decimals = match[3] ? match[3].length - 1 : 0;
    const format = (v) =>
      match[1] +
      v.toLocaleString("en-IN", {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      }) +
      match[4];
    if (
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
      from === target
    ) {
      previous.current = target;
      setShown(raw);
      return;
    }
    let frame;
    const start = performance.now();
    setShown(format(from));
    const tick = (now) => {
      const t = Math.min(1, Math.max(0, (now - start) / 1000));
      const v = from + (target - from) * (1 - Math.pow(1 - t, 3));
      previous.current = v;
      setShown(t === 1 ? raw : format(v));
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [raw, active, intro]);
  return (
    <span ref={ref} className="fs-countup" aria-label={raw}>
      <span aria-hidden="true">{Number.isFinite(target) ? shown : raw}</span>
    </span>
  );
}
function MotionTitle({ children }) {
  const { active, intro } = useContext(MotionContext);
  if (typeof children !== "string") return children;
  return (
    <span
      className="fs-motion-title"
      key={active + String(intro) + children}
      aria-label={children}
    >
      {children.split(" ").map((word, i) => (
        <React.Fragment key={i}>
          {i > 0 ? " " : null}
          <span className="fs-motion-word" aria-hidden="true">
            {Array.from(word).map((c, j) => (
              <span
                key={j}
                style={{
                  animationDelay: `${Math.min(240, (i * 4 + j) * 18)}ms`,
                }}
              >
                {c}
              </span>
            ))}
          </span>
        </React.Fragment>
      ))}
    </span>
  );
}
// Smart process navigation: explicit actions only, never background polling.
function goSection(id) {
  requestAnimationFrame(() =>
    requestAnimationFrame(() => {
      const el = document.getElementById(id);
      if (!el?.getClientRects().length) return;
      const reduced = window.matchMedia(
        "(prefers-reduced-motion: reduce)",
      ).matches;
      el.scrollIntoView({
        behavior: reduced ? "instant" : "smooth",
        block: "start",
      });
      el.classList.remove("fs-process-highlight");
      void el.offsetWidth;
      el.classList.add("fs-process-highlight");
    }),
  );
}
function useProcessScroll(id, ready, token) {
  const { active, intro } = useContext(MotionContext);
  const last = useRef(null);
  useEffect(() => {
    if (!ready || !token || intro || last.current === token) return;
    const el = document.getElementById(id);
    if (!el?.getClientRects().length) return;
    last.current = token;
    goSection(id);
  }, [id, ready, token, active, intro]);
}
function Panel({
  title,
  subtitle,
  action,
  children,
  className = "",
  sectionId,
}) {
  return (
    <section id={sectionId} className={"panel " + className}>
      <div className="panel-head">
        <div>
          <h3>{title}</h3>
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
function Stat({
  icon: Icon,
  label,
  value,
  detail,
  tone = "blue",
  textValue = false,
}) {
  return (
    <div className="stat">
      <div className="stat-top">
        <span>{label}</span>
        <span className={"stat-icon " + tone}>
          <Icon size={19} />
        </span>
      </div>
      <strong className={textValue ? "fs-stat-text" : ""}>
        {textValue ? value : <CountUp value={value} />}
      </strong>
      <small>{detail}</small>
    </div>
  );
}
function Status({ value }) {
  const s = String(value || "unknown").toLowerCase();
  return (
    <span
      className={
        "status " +
        (s.includes("success") || s === "closed"
          ? "good"
          : s.includes("fail") || s === "open"
            ? "bad"
            : s.includes("investigat")
              ? "warn"
              : "neutral")
      }
    >
      <span className="dot" />
      {text(value)}
    </span>
  );
}
function Table({
  headers,
  rows,
  empty = "No records match your filters.",
  columnWidths,
  layoutClass = "",
}) {
  return (
    <div className={"table-scroll " + layoutClass}>
      <table
        style={
          columnWidths
            ? {
                tableLayout: "fixed",
                width: "100%",
                minWidth: layoutClass === "fs-model-registry" ? 680 : 480,
              }
            : undefined
        }
      >
        {columnWidths && (
          <colgroup>
            {columnWidths.map((width, i) => (
              <col key={i} style={{ width }} />
            ))}
          </colgroup>
        )}
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length ? (
            rows
          ) : (
            <tr>
              <td colSpan={headers.length}>
                <Empty>{empty}</Empty>
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
function MerchantMix({ data, owner = "overview" }) {
  const { active: page, intro } = useContext(MotionContext);
  const visible = !intro && page === owner;
  const [hover, setHover] = useState(null),
    [selected, setSelected] = useState(null);
  const rows = data
    .filter((d) => Number(d.transaction_count) > 0)
    .map((d) => ({ ...d, transaction_count: Number(d.transaction_count) }))
    .sort((a, b) => b.transaction_count - a.transaction_count);
  const total = rows.reduce((a, d) => a + d.transaction_count, 0);
  const shown =
    rows.length > 8
      ? [
          ...rows.slice(0, 7),
          {
            category: "Other categories",
            transaction_count: rows
              .slice(7)
              .reduce((a, d) => a + d.transaction_count, 0),
          },
        ]
      : rows;
  const shades = [
    "#2DD4BF",
    "#60A5FA",
    "#FBBF24",
    "#A78BFA",
    "#FB7185",
    "#94A3B8",
    "#5EEAD4",
    "#C4B5FD",
  ];
  const ranked = [...shown].sort(
    (a, b) => b.transaction_count - a.transaction_count,
  );
  const rankOf = (d) => ranked.findIndex((r) => r.category === d.category) + 1;
  const active = hover ?? selected,
    current = shown.find((d) => d.category === active);
  const [sweep, setSweep] = useState(0);
  const hasData = total > 0;
  useEffect(() => {
    if (!visible || !hasData) {
      setSweep(0);
      return;
    }
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0,
      timer = 0;
    const start = () => {
      if (media.matches) {
        setSweep(1);
        return;
      }
      let first = null;
      const tick = (now) => {
        if (first === null) first = now;
        const t = Math.min(1, (now - first) / 1000);
        setSweep(1 - Math.pow(1 - t, 3));
        if (t < 1) frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    };
    setSweep(media.matches ? 1 : 0);
    timer = window.setTimeout(start, 380);
    const reduce = () => {
      if (media.matches) {
        clearTimeout(timer);
        cancelAnimationFrame(frame);
        setSweep(1);
      }
    };
    media.addEventListener("change", reduce);
    return () => {
      clearTimeout(timer);
      cancelAnimationFrame(frame);
      media.removeEventListener("change", reduce);
    };
  }, [visible, hasData]);
  if (!total) return <Empty />;
  return (
    <div className="fs-merchant-layout">
      <div className="fs-merchant-ring">
        {visible && (
          <ResponsiveContainer key={page} width="100%" height="100%">
            <PieChart>
              <Pie
                data={ranked}
                dataKey="transaction_count"
                nameKey="category"
                innerRadius="65%"
                outerRadius="91%"
                startAngle={90}
                endAngle={90 - 360 * sweep}
                paddingAngle={0}
                cornerRadius={0}
                stroke="none"
                isAnimationActive={false}
                onMouseEnter={(d) => {
                  if (sweep === 1) setHover(d.category);
                }}
                onMouseLeave={() => setHover(null)}
                onClick={(d) => {
                  if (sweep === 1)
                    setSelected((v) => (v === d.category ? null : d.category));
                }}
              >
                {ranked.map((d, i) => (
                  <Cell
                    key={d.category}
                    fill={shades[i]}
                    opacity={
                      !current || current.category === d.category ? 1 : 0.18
                    }
                  />
                ))}
              </Pie>
              <Tooltip
                formatter={(v, n) => [
                  `${num(v)} (${((100 * v) / total).toFixed(2)}%)`,
                  n,
                ]}
                offset={18}
                wrapperStyle={{ zIndex: 20, pointerEvents: "none" }}
                contentStyle={{
                  background: "#fff",
                  border: "1px solid #ddd",
                  borderRadius: 4,
                  color: "#000",
                  boxShadow: "0 4px 12px rgba(0,0,0,.2)",
                }}
                itemStyle={{ color: "#000" }}
                labelStyle={{ color: "#000" }}
              />
            </PieChart>
          </ResponsiveContainer>
        )}
        <div className="fs-merchant-center">
          <strong>
            <CountUp value={num(current?.transaction_count ?? total)} />
          </strong>
          <small>{current?.category || "Transactions"}</small>
          {current && (
            <small>
              {((100 * current.transaction_count) / total).toFixed(2)}%
            </small>
          )}
        </div>
      </div>
      <div className="fs-merchant-legend">
        {shown.map((d, i) => (
          <button
            key={d.category}
            type="button"
            aria-pressed={selected === d.category}
            onMouseEnter={() => setHover(d.category)}
            onMouseLeave={() => setHover(null)}
            onFocus={() => setHover(d.category)}
            onBlur={() => setHover(null)}
            onClick={() =>
              setSelected((v) => (v === d.category ? null : d.category))
            }
            style={{
              opacity: !current || current.category === d.category ? 1 : 0.35,
            }}
          >
            <i className={"fs-swatch s" + rankOf(d)} />
            <span>{d.category}</span>
            <strong>{num(d.transaction_count)}</strong>
            <small>{((100 * d.transaction_count) / total).toFixed(1)}%</small>
          </button>
        ))}
      </div>
    </div>
  );
}
function PaymentDonut({ data }) {
  return (
    <MerchantMix
      owner="analytics"
      data={data.map((d) => ({
        category: d.status,
        transaction_count: d.count,
      }))}
    />
  );
}
function TrendChart({ data, days = 30, interval = "day" }) {
  const rows = Array.isArray(data) ? data : [];
  const [metric, setMetric] = useState("transaction_count");
  const motion = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!rows.length) return <Empty />;
  const label = (v) => {
    const d = new Date(
      String(v).replace(" ", "T") +
        (String(v).length === 10
          ? "T00:00:00Z"
          : String(v).length === 19
            ? "Z"
            : ""),
    );
    if (!Number.isFinite(+d)) return String(v);
    return new Intl.DateTimeFormat("en-GB", {
      timeZone: "UTC",
      ...(interval === "hour"
        ? { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }
        : interval === "year"
          ? { year: "numeric" }
          : interval === "month" || interval === "quarter"
            ? { month: "short", year: "2-digit" }
            : { day: "numeric", month: "short", year: "2-digit" }),
    }).format(d);
  };
  return (
    <div className="fs-trend">
      <div className="fs-trend-controls">
        <button
          className={metric === "transaction_count" ? "primary" : "secondary"}
          onClick={() => setMetric("transaction_count")}
        >
          Transactions
        </button>
        <button
          className={metric === "total_amount" ? "primary" : "secondary"}
          onClick={() => setMetric("total_amount")}
        >
          Value
        </button>
      </div>
      <div className="chart fs-adaptive-chart">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart
            data={rows}
            margin={{ top: 12, right: 18, bottom: 8, left: 4 }}
          >
            <CartesianGrid
              stroke="#303030"
              strokeDasharray="3 5"
              vertical={false}
            />
            <XAxis
              dataKey="date"
              tick={{ fill: "#aaa", fontSize: 12 }}
              tickFormatter={label}
              minTickGap={38}
              axisLine={false}
              tickLine={false}
            />
            <YAxis
              width={64}
              domain={[0, "auto"]}
              tick={{ fill: "#aaa", fontSize: 12 }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(v) =>
                new Intl.NumberFormat("en-IN", {
                  notation: "compact",
                  maximumFractionDigits: 1,
                }).format(v)
              }
            />
            <Tooltip
              labelFormatter={(v) => `${v} UTC`}
              formatter={(v) => [
                metric === "total_amount" ? money(v) : num(v),
                metric === "total_amount"
                  ? "Transaction value"
                  : "Transactions",
              ]}
              offset={18}
              wrapperStyle={{ zIndex: 20, pointerEvents: "none" }}
              contentStyle={{
                background: "#fff",
                border: "1px solid #ddd",
                borderRadius: 4,
                color: "#000",
                boxShadow: "0 4px 12px rgba(0,0,0,.2)",
              }}
              itemStyle={{ color: "#000" }}
              labelStyle={{ color: "#000" }}
            />
            <Area
              key={metric}
              type="monotone"
              dataKey={metric}
              stroke="#f5f5f5"
              strokeWidth={2.5}
              fill="#888888"
              fillOpacity={0.12}
              dot={rows.length === 1}
              activeDot={{ r: 5, fill: "#fff", stroke: "#111" }}
              isAnimationActive={motion}
              animationBegin={0}
              animationDuration={1000}
              animationEasing="ease-out"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
function Overview({ navigate }) {
  const overview = useApi("/api/v1/analytics/overview");
  const trends = useApi(
    "/api/v1/analytics/transaction-trends?full_history=true",
  );
  const categories = useApi(
    "/api/v1/analytics/merchant-categories?limit=50&all_categories=true",
  );
  const tx = useApi("/api/v1/transactions?page_size=7");
  const scored = useApi("/api/v1/predictions/customer-summary");
  const v = overview.data?.transactions || {};
  return (
    <>
      <div className="intro v2-hero">
        <div>
          <h1>FraudShield</h1>
        </div>
        <button className="primary" onClick={() => navigate("predictions")}>
          <ShieldAlert size={17} /> Analyze transaction
        </button>
      </div>
      <ErrorBox message={overview.error} />
      <div className="fs-overview-kpis stats">
        <Stat
          icon={ArrowLeftRight}
          label="Total transactions"
          value={num(v.total_transactions)}
          detail="All imported transactions"
        />
        <Stat
          icon={Users}
          label="Registered customers"
          value={num(overview.data?.registered_customers)}
          detail="Customer profiles"
          tone="purple"
        />
        <Stat
          icon={Database}
          label="Total transaction value"
          value={money(v.total_amount)}
          detail="Sum of transaction amounts"
          tone="green"
        />
        <Stat
          icon={AlertTriangle}
          label="Failed transactions"
          value={num(v.failed_transactions)}
          detail="Payment status, not fraud labels"
          tone="amber"
        />
      </div>
      <div className="stats three fs-overview-risk-kpis">
        <Stat
          icon={ShieldAlert}
          label="Customers with model alerts"
          value={
            scored.error ? "Unavailable" : num(scored.data?.flagged_customers)
          }
          detail="Unique scored customers with ≥1 alert"
          tone="amber"
        />
        <Stat
          icon={ShieldCheck}
          label="Scored customers without alerts"
          value={
            scored.error ? "Unavailable" : num(scored.data?.no_alert_customers)
          }
          detail="Not confirmed legitimate"
          tone="green"
        />
        <Stat
          icon={BrainCircuit}
          label="Customers assessed by model"
          value={
            scored.error ? "Unavailable" : num(scored.data?.scored_customers)
          }
          detail="Only customers with saved predictions"
          tone="purple"
        />
      </div>
      <ErrorBox message={scored.error} />
      <div className="split v2-charts fs-overview-charts">
        <Panel
          title="Transaction activity"
          subtitle="Full dataset history"
          action={
            <span className="pill">
              {trends.data?.interval_label || "Full history"}
            </span>
          }
        >
          {trends.loading ? <Loading /> : <ErrorBox message={trends.error} />}
          {!trends.loading &&
            !trends.error &&
            (trends.data?.data?.length ? (
              <TrendChart
                data={trends.data.data}
                interval={trends.data?.interval || "day"}
              />
            ) : (
              <Empty />
            ))}
        </Panel>
        <Panel
          title="Merchant mix"
          subtitle="All merchant categories by transaction count"
          action={<span className="pill">All categories</span>}
        >
          {categories.loading ? (
            <Loading />
          ) : (
            <ErrorBox message={categories.error} />
          )}
          {!categories.loading &&
            !categories.error &&
            (categories.data?.data?.length ? (
              <MerchantMix data={categories.data.data} />
            ) : (
              <Empty />
            ))}
        </Panel>
      </div>
      <Panel
        title="Recent transactions"
        subtitle="Latest records in your database"
        action={
          <button className="text-btn" onClick={() => navigate("transactions")}>
            View all <ArrowUpRight size={16} />
          </button>
        }
      >
        {tx.loading ? <Loading /> : <ErrorBox message={tx.error} />}
        {!tx.loading && !tx.error && (
          <Table
            headers={[
              "Transaction ID",
              "Customer",
              "Date & time",
              "Amount",
              "Status",
            ]}
            rows={(tx.data?.data || []).map((t) => (
              <tr key={t.transaction_id}>
                <td className="mono accent">{t.transaction_id}</td>
                <td className="mono">{t.customer_id}</td>
                <td>{shortDate(t.timestamp)}</td>
                <td className="amount">{money(t.amount)}</td>
                <td>
                  <Status value={t.transaction_status} />
                </td>
              </tr>
            ))}
          />
        )}
      </Panel>
      <div className="notice">
        <Info size={17} /> Fraud labels and risk scores are not stored on
        imported transactions. A failed payment is not automatically fraudulent;
        use Fraud detection to score an individual transaction.
      </div>
    </>
  );
}
function FourModelExplanation({ report }) {
  const models = report.models || [];
  const available = models.filter(
    (m) =>
      m.prediction_status !== "failed" && m.explanation?.status === "available",
  );
  const [selected, setSelected] = useState(
    available[0]?.model_version || models[0]?.model_version,
  );
  const [compare, setCompare] = useState(false);
  const current = models.find((m) => m.model_version === selected);
  const contributions = (m) =>
    (m?.explanation?.contributions || [])
      .filter(
        (c) => c.shap_value != null && Number.isFinite(Number(c.shap_value)),
      )
      .sort((a, b) => Math.abs(b.shap_value) - Math.abs(a.shap_value));
  const rows = contributions(current),
    max = Math.max(1e-12, ...rows.map((c) => Math.abs(c.shap_value)));
  const features = [
    ...new Set(
      available.flatMap((m) => contributions(m).map((c) => c.feature)),
    ),
  ];
  const signed = (v) => `${v > 0 ? "+" : ""}${Number(v).toFixed(4)}`;
  const probability = (v) =>
    v != null && Number.isFinite(Number(v))
      ? (Number(v) * 100).toFixed(2) + "%"
      : "Unavailable";
  return (
    <div id="fs-four-results" className="fs-four-results">
      <div className="fs-four-summary">
        <strong>{report.transaction_id}</strong>
        <span>
          {report.completed_models} / {report.total_models} models available
        </span>
        <strong>
          {report.completed_models !== report.total_models
            ? "Incomplete analysis"
            : report.alerting_models
              ? "Review required"
              : "No model alert"}
        </strong>
        <span>
          {report.alerting_models} / {report.completed_models} flagged
        </span>
        {report.model_disagreement && <span>Models disagree</span>}
      </div>
      <div className="fs-four-grid">
        {models.map((m) => (
          <button
            type="button"
            key={m.model_version}
            className={
              "fs-four-card " +
              (!compare && selected === m.model_version ? "is-selected" : "")
            }
            aria-pressed={!compare && selected === m.model_version}
            onClick={() => {
              setSelected(m.model_version);
              setCompare(false);
              goSection("fs-four-shap");
            }}
          >
            <strong>{professionalModelName(m.model_version)}</strong>
            {m.prediction_status === "failed" ? (
              <small>{m.error || "Prediction unavailable"}</small>
            ) : (
              <>
                <span className="fs-four-score">
                  <CountUp value={probability(m.fraud_probability)} />
                </span>
                <small>Estimated fraud probability</small>
                <span className="status">
                  {m.alert ? "Fraud alert" : "No model alert"}
                </span>
                <small>Threshold: {probability(m.threshold)}</small>
                <small>
                  {m.prediction_status === "created"
                    ? "New prediction"
                    : "Saved prediction"}{" "}
                  · {text(m.scored_at)}
                </small>
              </>
            )}
            <span className="fs-four-link">
              {!compare && selected === m.model_version
                ? "Viewing explanation"
                : "View explanation →"}
            </span>
          </button>
        ))}
      </div>
      <section id="fs-four-shap" className="fs-shap-panel">
        <div className="fs-shap-heading">
          <div>
            <small>EXPLAINABLE AI</small>
            <h3>Prediction drivers</h3>
          </div>
          <div className="fs-shap-tabs">
            <button
              type="button"
              className={!compare ? "primary" : "secondary"}
              onClick={() => setCompare(false)}
            >
              Individual model
            </button>
            <button
              type="button"
              className={compare ? "primary" : "secondary"}
              onClick={() => setCompare(true)}
            >
              Compare models
            </button>
          </div>
        </div>
        {compare ? (
          <>
            <p>
              Direction of reported contributions. A dash means not returned,
              not zero.
            </p>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Feature</th>
                    {models.map((m) => (
                      <th key={m.model_version}>
                        {professionalModelName(m.model_version)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {features.map((f) => (
                    <tr key={f}>
                      <td>{readableFeature(f)}</td>
                      {models.map((m) => {
                        const c = contributions(m).find((x) => x.feature === f);
                        return (
                          <td key={m.model_version}>
                            {!c
                              ? "—"
                              : c.shap_value > 0
                                ? "↑ Raises"
                                : c.shap_value < 0
                                  ? "↓ Lowers"
                                  : "No change"}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!features.length && <Empty>No explanations available.</Empty>}
          </>
        ) : (
          <>
            <h4>{professionalModelName(selected)}</h4>
            {current?.explanation?.status === "available" ? (
              <>
                <div className="fs-shap-meta">
                  <span>
                    Reference probability{" "}
                    <strong>
                      {probability(current.explanation.baseline_probability)}
                    </strong>
                  </span>
                  <span>
                    Explained probability{" "}
                    <strong>
                      {probability(current.explanation.model_probability)}
                    </strong>
                  </span>
                </div>
                <div className="fs-shap-axis">
                  <span>← Lowers score</span>
                  <span>Raises score →</span>
                </div>
                {rows.map((c, i) => {
                  const v = Number(c.shap_value),
                    w = (Math.abs(v) / max) * 50;
                  return (
                    <div className="fs-shap-row" key={c.feature + i}>
                      <span>{readableFeature(c.feature)}</span>
                      <div className="fs-shap-track">
                        <i
                          className={v < 0 ? "negative" : "positive"}
                          style={{
                            left: (v < 0 ? 50 - w : 50) + "%",
                            width: w + "%",
                          }}
                        />
                      </div>
                      <strong className="fs-shap-value">{signed(v)}</strong>
                    </div>
                  );
                })}
                {!rows.length && <Empty>No contributions returned.</Empty>}
                <details>
                  <summary>Technical SHAP details</summary>
                  <p>
                    {current.explanation.units ||
                      "Signed contributions to model output"}
                    . Bars are scaled within the selected model. Only returned
                    features are displayed; omitted features may contribute.
                  </p>
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Feature</th>
                          <th>SHAP value</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((c, i) => (
                          <tr key={i}>
                            <td>{readableFeature(c.feature)}</td>
                            <td>{signed(c.shap_value)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              </>
            ) : (
              <Empty>
                {current?.explanation?.error || "SHAP explanation unavailable."}
              </Empty>
            )}
          </>
        )}
        <p>
          SHAP describes model behavior, not proof of fraud. Explanations use
          the installed model and may differ from an older saved prediction.
        </p>
      </section>
    </div>
  );
}
function MultiModelTransactionAnalysis({ initialId = "" }) {
  const [id, setId] = useState(initialId),
    [report, setReport] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    if (initialId) {
      setId(initialId);
      setReport(null);
      setError("");
    }
  }, [initialId]);
  useProcessScroll("fs-four-results", Boolean(report), report);
  const analyze = async (event) => {
    event.preventDefault();
    if (!id.trim()) return;
    setBusy(true);
    setError("");
    setReport(null);
    try {
      setReport(
        await request("/api/v1/transactions/analyze", {
          method: "POST",
          body: { transaction_id: id.trim(), explain: true, top_n: 10 },
        }),
      );
    } catch (exc) {
      setError(exc.message || String(exc));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel sectionId="fs-four-input" title="Four-model transaction analysis">
      <form
        onSubmit={analyze}
        style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 14 }}
      >
        <input
          style={{ flex: 1, minWidth: 200 }}
          value={id}
          onChange={(e) => setId(e.target.value)}
          placeholder="Enter exact transaction ID"
          required
        />
        <button className="primary" disabled={busy || !id.trim()} type="submit">
          <BrainCircuit size={16} />
          {busy ? "Analyzing four models…" : "Analyze all four models"}
        </button>
      </form>
      <ErrorBox message={error} />
      {busy && <Loading />}
      {report && <FourModelExplanation report={report} />}
    </Panel>
  );
}

function Transactions({ openPrediction, openCustomer }) {
  const [analyzeId, setAnalyzeId] = useState("");
  const [draft, setDraft] = useState({
    transaction_id: "",
    customer_id: "",
    transaction_status: "",
    min_amount: "",
  });
  const [filters, setFilters] = useState(draft);
  const [page, setPage] = useState(1);
  const { data, loading, error } = useApi(
    "/api/v1/transactions?" + qs({ ...filters, page, page_size: 20 }),
  );
  const pagination = data?.pagination || {};
  return (
    <>
      <Heading
        tag="TRANSACTION EXPLORER"
        title="Transaction ledger"
        description="Search, inspect and analyze records with all four fraud models."
      />
      <MultiModelTransactionAnalysis initialId={analyzeId} />
      <Panel
        title="Filter transactions"
        subtitle="Queries run against SQLite, not a browser-side million-row dataset"
      >
        <form
          className="filter-grid"
          onSubmit={(e) => {
            e.preventDefault();
            setPage(1);
            setFilters({ ...draft });
          }}
        >
          <input
            placeholder="Transaction ID"
            value={draft.transaction_id}
            onChange={(e) =>
              setDraft({ ...draft, transaction_id: e.target.value })
            }
          />
          <input
            placeholder="Customer ID"
            value={draft.customer_id}
            onChange={(e) =>
              setDraft({ ...draft, customer_id: e.target.value })
            }
          />
          <select
            value={draft.transaction_status}
            onChange={(e) =>
              setDraft({ ...draft, transaction_status: e.target.value })
            }
          >
            <option value="">All statuses</option>
            <option value="SUCCESS">SUCCESS</option>
            <option value="FAILED">FAILED</option>
            <option value="PENDING">PENDING</option>
          </select>
          <input
            type="number"
            min="0"
            placeholder="Minimum amount"
            value={draft.min_amount}
            onChange={(e) => setDraft({ ...draft, min_amount: e.target.value })}
          />
          <button className="primary" type="submit">
            <Search size={16} /> Apply filters
          </button>
          <button
            className="secondary"
            type="button"
            onClick={() => {
              const f = {
                transaction_id: "",
                customer_id: "",
                transaction_status: "",
                min_amount: "",
              };
              setDraft(f);
              setFilters(f);
              setPage(1);
            }}
          >
            Reset
          </button>
        </form>
      </Panel>
      <Panel
        title="All transactions"
        subtitle={
          pagination.total_records !== undefined
            ? `${num(pagination.total_records)} matching records`
            : "Loading records"
        }
      >
        {loading ? <Loading /> : <ErrorBox message={error} />}
        {!loading && !error && (
          <>
            <Table
              headers={[
                "Transaction ID",
                "Customer",
                "Merchant category",
                "Timestamp",
                "Amount",
                "Status",
                "Actions",
              ]}
              rows={(data?.data || []).map((t) => (
                <tr key={t.transaction_id}>
                  <td className="mono accent">{t.transaction_id}</td>
                  <td>
                    <button
                      className="inline-link mono"
                      onClick={() => openCustomer(t.customer_id)}
                    >
                      {t.customer_id}
                    </button>
                  </td>
                  <td>{text(t.merchant_category)}</td>
                  <td>{shortDate(t.timestamp)}</td>
                  <td className="amount">{money(t.amount)}</td>
                  <td>
                    <Status value={t.transaction_status} />
                  </td>
                  <td>
                    <button
                      className="secondary"
                      type="button"
                      title="Analyze this transaction"
                      onClick={() => {
                        setAnalyzeId(t.transaction_id);
                        goSection("fs-four-input");
                      }}
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 6,
                        padding: "7px 11px",
                        whiteSpace: "nowrap",
                      }}
                    >
                      <ShieldAlert size={16} /> Analyze
                    </button>
                  </td>
                </tr>
              ))}
            />
            <div className="pager">
              <span>
                Page {pagination.page || page} of{" "}
                {num(pagination.total_pages || 0)}
              </span>
              <div>
                <button
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                >
                  <ChevronLeft size={17} />
                </button>
                <button
                  disabled={page >= (pagination.total_pages || 1)}
                  onClick={() => setPage((p) => p + 1)}
                >
                  <ChevronRight size={17} />
                </button>
              </div>
            </div>
          </>
        )}
      </Panel>
    </>
  );
}
function Heading({ tag, title, description }) {
  return (
    <div className="intro">
      <div>
        <span className="eyebrow">{tag}</span>
        <h1>
          <MotionTitle>{title}</MotionTitle>
        </h1>
      </div>
    </div>
  );
}
const featureLabels = {
  transaction_velocity: "Recent transaction activity",
  customer_velocity_change: "Change in transaction frequency",
  merchant_risk_score: "Merchant risk history",
  new_device: "New device",
  device_change: "Device changed",
  new_payee: "New payee",
  card_present: "Card present",
  amount_deviation_ratio: "Amount compared with spending history",
  distance_from_home_km: "Distance from home",
  transaction_hour: "Transaction hour",
  amount: "Transaction amount",
  customer_prior_transaction_count: "Previous successful transactions",
  transaction_day: "Day of week",
  is_weekend: "Weekend transaction",
  is_international: "International transaction",
  account_age_days: "Account age",
  transactions_last_1h: "Transactions in past hour",
  transactions_last_24h: "Transactions in past 24 hours",
  failed_attempts_24h: "Failed payments in past 24 hours",
  customer_avg_amount_prior: "Previous average transaction amount",
  customer_std_amount_prior: "Previous spending variation",
  unusual_transaction_time: "Unusual transaction time",
  new_merchant_for_customer: "New merchant",
  has_time_history: "Time history available",
  has_merchant_history: "Merchant history available",
  has_payee_history: "Payee history available",
  hours_since_last_transaction: "Hours since last transaction",
  transactions_last_7d: "Transactions in past 7 days",
  transactions_last_30d: "Transactions in past 30 days",
  unique_payees_last_30d: "Different recipients in past 30 days",
  amount_vs_recent_average: "Amount compared with recent average",
  transaction_type: "Transaction type",
  transaction_subtype: "Transaction subtype",
  merchant_category: "Merchant category",
};
function readableFeature(name) {
  const raw = String(name || "");
  const numeric = raw.startsWith("num__");
  const categorical = raw.startsWith("cat__");
  const key = numeric || categorical ? raw.slice(5) : raw;
  if (categorical) {
    const base = Object.keys(featureLabels)
      .filter((k) =>
        [
          "transaction_type",
          "transaction_subtype",
          "merchant_category",
        ].includes(k),
      )
      .find((k) => key.startsWith(k + "_"));
    if (base)
      return (
        featureLabels[base] +
        ": " +
        key
          .slice(base.length + 1)
          .replaceAll("_", " ")
          .toLowerCase()
          .replace(/\b\w/g, (c) => c.toUpperCase())
      );
  }
  return (
    featureLabels[key] ||
    key.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase())
  );
}
const percent = (v) =>
  Number.isFinite(Number(v)) ? (Number(v) * 100).toFixed(1) + "%" : "—";
function Predictions({ initialId = "", openInvestigation }) {
  const [id, setId] = useState(initialId),
    [transaction, setTransaction] = useState(null),
    [customerProfile, setCustomerProfile] = useState(null),
    [contextError, setContextError] = useState(""),
    [result, setResult] = useState(null),
    [explanation, setExplanation] = useState(null),
    [busy, setBusy] = useState(false),
    [explaining, setExplaining] = useState(false),
    [error, setError] = useState(""),
    [explainError, setExplainError] = useState("");
  useEffect(() => {
    if (initialId) {
      setId(initialId);
      setResult(null);
      setExplanation(null);
      setTransaction(null);
      setCustomerProfile(null);
      setContextError("");
      setError("");
      setExplainError("");
    }
  }, [initialId]);
  const model = useApi("/api/v1/predictions/model");
  const submit = async (e) => {
    e.preventDefault();
    const target = id.trim();
    if (!target) return;
    setBusy(true);
    setError("");
    setExplainError("");
    setResult(null);
    setExplanation(null);
    setTransaction(null);
    setCustomerProfile(null);
    setContextError("");
    try {
      const prediction = await request("/api/v1/predictions", {
        method: "POST",
        body: { transaction_id: target },
      });
      setResult(prediction);
      const [txResponse, profileResponse] = await Promise.allSettled([
        request(
          "/api/v1/transactions/" +
            encodeURIComponent(prediction.transaction_id),
        ),
        request(
          "/api/v1/customers/" + encodeURIComponent(prediction.customer_id),
        ),
      ]);
      if (txResponse.status === "fulfilled") setTransaction(txResponse.value);
      else setContextError("Transaction details could not be loaded.");
      if (profileResponse.status === "fulfilled")
        setCustomerProfile(profileResponse.value);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  const explain = async () => {
    if (!result) return;
    setExplaining(true);
    setExplainError("");
    setExplanation(null);
    try {
      setExplanation(
        await request(
          "/api/v1/explanations/" + encodeURIComponent(result.transaction_id),
        ),
      );
    } catch (err) {
      setExplainError(err.message);
    } finally {
      setExplaining(false);
    }
  };
  useProcessScroll("fs-single-result", Boolean(result), result);
  useProcessScroll("fs-single-shap", Boolean(explanation), explanation);
  const probability = Number(result?.fraud_probability ?? result?.probability),
    threshold = Number(result?.threshold),
    validProbability = Number.isFinite(probability),
    validThreshold = Number.isFinite(threshold),
    alert = Boolean(result?.alert);
  const contributions = (
    Array.isArray(explanation?.contributions) ? explanation.contributions : []
  )
    .filter((c) => Number.isFinite(Number(c.shap_value)))
    .sort(
      (x, y) => Math.abs(Number(y.shap_value)) - Math.abs(Number(x.shap_value)),
    );
  const maxContribution = Math.max(
    0.001,
    ...contributions.map((c) => Math.abs(Number(c.shap_value))),
  );
  const describeContribution = (c) => {
    const name = String(c.feature || ""),
      v = Number(c.shap_value),
      direction = v >= 0 ? "increased" : "reduced";
    if (name.includes("device_change"))
      return `Device-change behavior ${direction} the model's fraud score. The transaction device ID is ${text(transaction?.device_id)}; the model uses earlier customer transactions to assess changes.`;
    if (name.includes("new_payee"))
      return `Payee history ${direction} the model's score. The recorded payee ID is ${text(transaction?.payee_id)}. A payee's identity alone does not establish fraud.`;
    if (name.includes("card_present"))
      return `Card-presence information ${direction} the model's score. This transaction was recorded as ${transaction?.card_present === true ? "card present" : transaction?.card_present === false ? "card not present" : "card-presence unknown"}.`;
    if (
      name.includes("amount_deviation_ratio") ||
      name.includes("amount_vs_recent_average")
    )
      return `The amount of ${transaction ? money(transaction.amount) : "this transaction"} relative to prior successful spending ${direction} the model's score. This comparison comes from the customer's historical transactions.`;
    if (name.includes("distance_from_home_km"))
      return `The transaction's distance from the customer's registered coordinates ${direction} the model's score. Coordinates indicate locations, not proof of the customer's physical presence.`;
    if (name.includes("transaction_hour"))
      return `The recorded transaction time (${transaction ? shortDate(transaction.timestamp) : "unavailable"}) ${direction} the model's score.`;
    if (name.includes("merchant_category"))
      return `The merchant category (${text(transaction?.merchant_category)}) ${direction} the model's score.`;
    if (name.includes("transaction_subtype"))
      return `The transaction subtype (${text(transaction?.transaction_subtype)}) ${direction} the model's score.`;
    if (name.includes("amount"))
      return `The transaction amount (${transaction ? money(transaction.amount) : "unavailable"}) ${direction} the model's score.`;
    if (name.includes("customer_prior_transaction_count"))
      return `The customer's earlier successful transaction history ${direction} the model's score.`;
    return `${readableFeature(c.feature)} ${direction} the model's fraud score.`;
  };
  const detailRow = (label, value) => (
    <div style={{ display: "grid", gap: 4 }}>
      <small style={{ color: "var(--fs-muted)" }}>{label}</small>
      <strong style={{ fontSize: 13, overflowWrap: "anywhere" }}>
        {text(value)}
      </strong>
    </div>
  );
  const surface = {
    background: "var(--fs-surface-raised)",
    border: "1px solid #3a3a3a",
    borderRadius: 4,
    padding: 16,
  };
  return (
    <>
      <Heading
        tag="AI RISK ENGINE"
        title="Fraud detection"
        description="Evaluate a stored transaction using the currently active saved model."
      />
      <div className="split prediction-layout">
        <Panel
          title="Analyze a transaction"
          subtitle="Use an existing transaction ID from the ledger"
        >
          <form onSubmit={submit} className="predict-form">
            <label htmlFor="txid">Transaction ID</label>
            <div className="input-row">
              <input
                id="txid"
                value={id}
                onChange={(e) => setId(e.target.value)}
                placeholder="Enter transaction ID"
              />
              <button
                className="primary"
                disabled={busy || !id.trim()}
                type="submit"
              >
                {busy ? (
                  <RefreshCw size={17} className="spin" />
                ) : (
                  <ShieldAlert size={17} />
                )}{" "}
                {busy ? "Analyzing…" : "Analyze"}
              </button>
            </div>
          </form>
          <ErrorBox message={error} />
          {result && (
            <div
              id="fs-single-result"
              className="result"
              style={{ display: "grid", gap: 16 }}
            >
              <div style={{ ...surface, display: "grid", gap: 14 }}>
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 12,
                    flexWrap: "wrap",
                  }}
                >
                  <div>
                    <span className="eyebrow">FRAUD RISK ASSESSMENT</span>
                    <div
                      className="mono"
                      style={{
                        marginTop: 6,
                        fontWeight: 700,
                        overflowWrap: "anywhere",
                      }}
                    >
                      {result.transaction_id}
                    </div>
                  </div>
                  <span className={"status " + (alert ? "bad" : "good")}>
                    <span className="dot" />
                    {alert ? "Model alert" : "No model alert"}
                  </span>
                </div>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit,minmax(150px,1fr))",
                    gap: 12,
                  }}
                >
                  <div>
                    <small style={{ color: "var(--fs-muted)" }}>
                      Estimated fraud probability
                    </small>
                    <div className="score" style={{ marginTop: 6 }}>
                      {validProbability ? percent(probability) : "—"}
                    </div>
                  </div>
                  <div>
                    <small style={{ color: "var(--fs-muted)" }}>
                      Alert threshold
                    </small>
                    <div
                      style={{ fontSize: 28, fontWeight: 750, marginTop: 6 }}
                    >
                      {validThreshold ? percent(threshold) : "—"}
                    </div>
                  </div>
                </div>
                {validProbability && (
                  <div
                    style={{
                      height: 9,
                      background: "var(--fs-surface-raised)",
                      borderRadius: 4,
                      overflow: "hidden",
                    }}
                  >
                    <div
                      style={{
                        height: "100%",
                        width: `${Math.max(0, Math.min(100, probability * 100))}%`,
                        background: alert ? "#a1a1a1" : "#9c9c9c",
                        borderRadius: 4,
                      }}
                    />
                  </div>
                )}
                <p
                  style={{
                    margin: 0,
                    color: "var(--fs-muted)",
                    lineHeight: 1.55,
                  }}
                >
                  {alert
                    ? "The model flagged this transaction for review. This is not confirmation of fraud."
                    : "The estimated probability is below the alert threshold. This does not guarantee the transaction is legitimate."}
                </p>
                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    gap: 12,
                    fontSize: 12,
                    color: "var(--fs-muted)",
                  }}
                >
                  <span>
                    Customer:{" "}
                    <strong style={{ color: "var(--fs-text)" }}>
                      {text(result.customer_id)}
                    </strong>
                  </span>
                  <span>
                    Model:{" "}
                    <strong style={{ color: "var(--fs-text)" }}>
                      {text(result.model_name)}
                    </strong>
                  </span>
                </div>
              </div>
              <div style={{ ...surface, display: "grid", gap: 12 }}>
                <h4 style={{ margin: 0 }}>Customer and transaction details</h4>
                <ErrorBox message={contextError} />
                {transaction ? (
                  <div
                    style={{
                      display: "grid",
                      gridTemplateColumns: "repeat(auto-fit,minmax(135px,1fr))",
                      gap: 14,
                    }}
                  >
                    {detailRow("Customer ID", transaction.customer_id)}
                    {detailRow("Amount", money(transaction.amount))}
                    {detailRow(
                      "Transaction date",
                      shortDate(transaction.timestamp),
                    )}
                    {detailRow(
                      "Payment status",
                      transaction.transaction_status,
                    )}
                    {detailRow("Merchant", transaction.merchant_id)}
                    {detailRow(
                      "Merchant category",
                      transaction.merchant_category,
                    )}
                    {detailRow("Payment type", transaction.transaction_type)}
                    {detailRow(
                      "Payment subtype",
                      transaction.transaction_subtype,
                    )}
                    {detailRow("Payee ID", transaction.payee_id)}
                    {detailRow("Device ID", transaction.device_id)}
                    {detailRow(
                      "Card present",
                      transaction.card_present == null
                        ? "Unknown"
                        : transaction.card_present
                          ? "Yes"
                          : "No",
                    )}
                    {detailRow(
                      "International",
                      transaction.is_international == null
                        ? "Unknown"
                        : transaction.is_international
                          ? "Yes"
                          : "No",
                    )}
                    {detailRow(
                      "Transaction coordinates",
                      transaction.transaction_latitude != null &&
                        transaction.transaction_longitude != null
                        ? `${transaction.transaction_latitude}, ${transaction.transaction_longitude}`
                        : "Not recorded",
                    )}
                    {detailRow(
                      "Registered coordinates",
                      customerProfile?.customer?.customer_registered_latitude !=
                        null &&
                        customerProfile?.customer
                          ?.customer_registered_longitude != null
                        ? `${customerProfile.customer.customer_registered_latitude}, ${customerProfile.customer.customer_registered_longitude}`
                        : "Not available",
                    )}
                    {detailRow(
                      "Customer transactions in database",
                      customerProfile?.statistics?.n != null
                        ? num(customerProfile.statistics.n)
                        : "Not available",
                    )}
                    {detailRow(
                      "Customer failed payments in database",
                      customerProfile?.statistics?.failed_count != null
                        ? num(customerProfile.statistics.failed_count)
                        : "Not available",
                    )}
                  </div>
                ) : (
                  <p style={{ color: "var(--fs-muted)", margin: 0 }}>
                    Loading transaction details…
                  </p>
                )}
                <small style={{ color: "var(--fs-muted)" }}>
                  Customer statistics cover the stored dataset and may include
                  transactions after the one being assessed. They are for
                  context, not the model's historical inputs.
                </small>
              </div>
              <div style={{ ...surface, display: "grid", gap: 8 }}>
                <h4 style={{ margin: 0 }}>Employee assessment</h4>
                <p
                  style={{
                    margin: 0,
                    lineHeight: 1.65,
                    color: "var(--fs-text)",
                  }}
                >
                  For customer <strong>{text(result.customer_id)}</strong>, the{" "}
                  {transaction
                    ? `${money(transaction.amount)} ${text(transaction.transaction_type).toLowerCase()} transaction at ${text(transaction.merchant_category)} on ${shortDate(transaction.timestamp)}`
                    : "selected transaction"}{" "}
                  received an estimated fraud probability of{" "}
                  <strong>
                    {validProbability ? percent(probability) : "—"}
                  </strong>
                  .{" "}
                  {alert
                    ? "The model flagged it for investigation."
                    : "The model did not generate an automatic fraud alert."}{" "}
                  {explanation && contributions.length
                    ? `The strongest factor raising the model score was ${readableFeature(contributions.find((c) => Number(c.shap_value) > 0)?.feature || contributions[0].feature).toLowerCase()}; other features may have reduced the overall score.`
                    : ""}
                </p>
                <p
                  style={{
                    margin: 0,
                    color: "var(--fs-muted)",
                    lineHeight: 1.55,
                  }}
                >
                  <strong>Suggested employee action:</strong>{" "}
                  {alert
                    ? "Review the transaction with the customer and verify unusual activity before deciding whether it is fraudulent."
                    : "No automatic escalation is indicated by this model result. Review any unusual details or customer reports before closing the assessment."}
                </p>
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                <button
                  className="primary"
                  type="button"
                  onClick={() =>
                    openInvestigation(result.transaction_id || id.trim())
                  }
                >
                  <ClipboardList size={16} /> Open investigation
                </button>
                <button
                  className="secondary"
                  type="button"
                  disabled={explaining}
                  onClick={explain}
                >
                  {explaining ? (
                    <RefreshCw size={16} className="spin" />
                  ) : (
                    <BrainCircuit size={16} />
                  )}{" "}
                  {explaining
                    ? "Explaining…"
                    : explanation
                      ? "Refresh explanation"
                      : "Explain with SHAP"}
                </button>
              </div>
              <ErrorBox message={explainError} />
              {explanation && (
                <div
                  id="fs-single-shap"
                  style={{ ...surface, display: "grid", gap: 14 }}
                >
                  <div>
                    <h4 style={{ margin: "0 0 5px" }}>
                      What influenced this customer's assessment?
                    </h4>
                    <p
                      style={{
                        margin: 0,
                        color: "var(--fs-muted)",
                        fontSize: 12,
                      }}
                    >
                      Plain-language explanations based on the model's
                      contributions and the recorded transaction. These are
                      model associations, not confirmed reasons for fraud.
                    </p>
                  </div>
                  {contributions.length ? (
                    contributions.slice(0, 6).map((c, i) => (
                      <div
                        key={String(c.feature) + "-" + i}
                        style={{
                          padding: "10px 0",
                          borderBottom: "1px solid #363636",
                        }}
                      >
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            gap: 10,
                            flexWrap: "wrap",
                          }}
                        >
                          <strong style={{ fontSize: 13 }}>
                            {readableFeature(c.feature)}
                          </strong>
                          <span
                            className={
                              Number(c.shap_value) >= 0
                                ? "shap-up"
                                : "shap-down"
                            }
                            style={{ fontSize: 12 }}
                          >
                            {Number(c.shap_value) >= 0
                              ? "Raised model score"
                              : "Lowered model score"}
                          </span>
                        </div>
                        <p
                          style={{
                            margin: "7px 0 0",
                            fontSize: 13,
                            lineHeight: 1.6,
                            color: "var(--fs-muted)",
                          }}
                        >
                          {describeContribution(c)}
                        </p>
                      </div>
                    ))
                  ) : (
                    <p style={{ color: "var(--fs-muted)" }}>
                      No explanation was returned.
                    </p>
                  )}
                  <details>
                    <summary
                      style={{
                        cursor: "pointer",
                        color: "var(--fs-accent)",
                        fontSize: 12,
                      }}
                    >
                      Show technical SHAP values
                    </summary>
                    <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
                      {contributions.map((c, i) => (
                        <div
                          key={i}
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            gap: 8,
                            fontSize: 12,
                          }}
                        >
                          <span>{readableFeature(c.feature)}</span>
                          <span>{Number(c.shap_value).toFixed(4)}</span>
                        </div>
                      ))}
                    </div>
                  </details>
                  <small style={{ color: "var(--fs-muted)", lineHeight: 1.5 }}>
                    SHAP values describe contributions to the model output, not
                    percentage-point changes or proof of fraud.
                  </small>
                </div>
              )}
            </div>
          )}
        </Panel>
        <Panel
          title="Model configuration"
          subtitle="Read-only details from your saved artifact"
        >
          {model.loading ? <Loading /> : <ErrorBox message={model.error} />}
          {model.data && (
            <div className="model-info">
              <div>
                <span>Model</span>
                <strong>{text(model.data.model_name)}</strong>
              </div>
              <div>
                <span>Decision threshold</span>
                <strong>{Number(model.data.threshold).toFixed(4)}</strong>
              </div>
              <div>
                <span>Input features</span>
                <strong>{num(model.data.feature_count)}</strong>
              </div>
              <div>
                <span>Validation average precision</span>
                <strong>
                  {model.data.validation_average_precision != null
                    ? Number(model.data.validation_average_precision).toFixed(3)
                    : "—"}
                </strong>
              </div>
              <div className="feature-tags">
                {(model.data.features || []).map((f) => (
                  <span key={f} title={f}>
                    {readableFeature(f)}
                  </span>
                ))}
              </div>
            </div>
          )}
        </Panel>
      </div>
      <div className="notice">
        <Info size={17} /> A model alert is a risk signal, not proof of fraud.
        Feature parity with training data has not yet been established.
      </div>
    </>
  );
}
const locationCache = new Map();
function RegisteredLocation({ latitude, longitude }) {
  const lat = Number(latitude),
    lon = Number(longitude);
  const valid =
    latitude != null &&
    longitude != null &&
    Number.isFinite(lat) &&
    Number.isFinite(lon) &&
    Math.abs(lat) <= 90 &&
    Math.abs(lon) <= 180;
  const key = valid ? `${lat.toFixed(5)},${lon.toFixed(5)}` : "";
  const [location, setLocation] = useState({
    key: "",
    name: "",
    loading: false,
    error: "",
  });
  useEffect(() => {
    if (!valid) {
      setLocation({ key, name: "", loading: false, error: "" });
      return;
    }
    if (locationCache.has(key)) {
      setLocation({
        key,
        name: locationCache.get(key),
        loading: false,
        error: "",
      });
      return;
    }
    const controller = new AbortController();
    setLocation({ key, name: "", loading: true, error: "" });
    const url = `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}&zoom=10&addressdetails=1`;
    fetch(url, {
      signal: controller.signal,
      headers: { Accept: "application/json" },
    })
      .then((r) => {
        if (!r.ok) throw new Error("Location service unavailable");
        return r.json();
      })
      .then((result) => {
        const a = result.address || {};
        const names = [
          a.suburb || a.neighbourhood || a.city_district,
          a.city || a.town || a.village || a.municipality || a.county,
          a.state,
          a.country,
        ];
        const place = [...new Set(names.filter(Boolean))].join(", ");
        if (!place) throw new Error("Place name unavailable");
        locationCache.set(key, place);
        setLocation({ key, name: place, loading: false, error: "" });
      })
      .catch((e) => {
        if (e.name !== "AbortError")
          setLocation({
            key,
            name: "",
            loading: false,
            error: "Place name unavailable; coordinates remain available.",
          });
      });
    return () => controller.abort();
  }, [key]);
  const current =
    location.key === key
      ? location
      : { key, name: "", loading: valid, error: "" };
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <div
          style={{
            background: "var(--fs-surface-raised)",
            borderRadius: 4,
            padding: 12,
            color: "var(--fs-accent)",
            display: "flex",
          }}
        >
          <ExternalLink size={19} />
        </div>
        <div style={{ display: "grid", gap: 5, minWidth: 0 }}>
          <span style={{ fontSize: 12, color: "var(--fs-muted)" }}>
            Approximate registered location
          </span>
          <strong
            style={{
              fontSize: 17,
              color: "var(--fs-text)",
              lineHeight: 1.4,
              overflowWrap: "anywhere",
            }}
          >
            {!valid
              ? "Coordinates unavailable"
              : current.loading
                ? "Locating registered area…"
                : current.name || "Location name unavailable"}
          </strong>
        </div>
      </div>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
          flexWrap: "wrap",
          borderTop: "1px solid var(--fs-line)",
          paddingTop: 12,
        }}
      >
        <div style={{ display: "grid", gap: 4 }}>
          <span style={{ fontSize: 11, color: "var(--fs-muted)" }}>
            Registered coordinates
          </span>
          <strong style={{ fontSize: 13, color: "var(--fs-text)" }}>
            {valid
              ? `${Math.abs(lat).toFixed(6)}° ${lat >= 0 ? "N" : "S"}  ·  ${Math.abs(lon).toFixed(6)}° ${lon >= 0 ? "E" : "W"}`
              : "Not recorded"}
          </strong>
        </div>
        {valid && (
          <a
            className="secondary"
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 7,
              textDecoration: "none",
              padding: "9px 13px",
              whiteSpace: "nowrap",
            }}
            target="_blank"
            rel="noopener noreferrer"
            href={`https://www.openstreetmap.org/?mlat=${lat}&mlon=${lon}#map=12/${lat}/${lon}`}
          >
            <ExternalLink size={15} /> View on map
          </a>
        )}
      </div>
      {current.error && (
        <span style={{ color: "#bdbdbd", fontSize: 12 }}>{current.error}</span>
      )}
      <small
        style={{ fontSize: 11, lineHeight: 1.5, color: "var(--fs-muted)" }}
      >
        Area names are approximate, not verified home addresses. Opening a
        customer profile automatically sends their coordinates to OpenStreetMap
        Nominatim for lookup. © OpenStreetMap contributors.
      </small>
    </div>
  );
}
function Customers({ initialId = "" }) {
  const [id, setId] = useState(initialId),
    [selected, setSelected] = useState(initialId);
  useEffect(() => {
    if (initialId) {
      setId(initialId);
      setSelected(initialId);
    }
  }, [initialId]);
  const profile = useApi(
    selected ? "/api/v1/customers/" + encodeURIComponent(selected) : null,
  );
  const history = useApi(
    selected
      ? "/api/v1/customers/" +
          encodeURIComponent(selected) +
          "/transactions?page_size=15"
      : null,
  );
  const customer = profile.data?.customer || {};
  useProcessScroll(
    "fs-customer-profile",
    !profile.loading && !profile.error && customer.customer_id === selected,
    selected,
  );
  return (
    <>
      <Heading
        tag="CUSTOMER INTELLIGENCE"
        title="Customer profiles"
        description="Review registered locations, account history and payment behavior."
      />
      <Panel title="Find a customer" subtitle="Enter an existing customer ID">
        <form
          className="lookup"
          onSubmit={(e) => {
            e.preventDefault();
            setSelected(id.trim());
            if (selected === id.trim() && !profile.error)
              goSection("fs-customer-profile");
          }}
        >
          <input
            value={id}
            onChange={(e) => setId(e.target.value)}
            placeholder="Customer ID"
          />
          <button className="primary" disabled={!id.trim()}>
            <Search size={17} /> Look up
          </button>
        </form>
      </Panel>
      {selected &&
        (profile.loading ? <Loading /> : <ErrorBox message={profile.error} />)}
      {profile.data && (
        <>
          <div className="stats three">
            <Stat
              icon={ArrowLeftRight}
              label="Transactions"
              value={num(profile.data.statistics?.n)}
              detail="Lifetime records"
            />
            <Stat
              icon={Database}
              label="Total transaction value"
              value={money(profile.data.statistics?.total_amount)}
              detail="Lifetime sum"
              tone="green"
            />
            <Stat
              icon={AlertTriangle}
              label="Failed payments"
              value={num(profile.data.statistics?.failed_count)}
              detail="Not necessarily fraudulent"
              tone="amber"
            />
          </div>
          <Panel
            sectionId="fs-customer-profile"
            title="Customer profile"
            subtitle="Registered details and approximate geographic area"
          >
            <div style={{ display: "grid", gap: 18 }}>
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit,minmax(230px,1fr))",
                  gap: 12,
                }}
              >
                <div
                  style={{
                    display: "grid",
                    gap: 7,
                    padding: "16px 18px",
                    background: "var(--fs-surface-raised)",
                    border: "1px solid #3a3a3a",
                    borderRadius: 4,
                  }}
                >
                  <small style={{ color: "var(--fs-muted)", fontSize: 12 }}>
                    Customer ID
                  </small>
                  <strong style={{ fontSize: 17, color: "var(--fs-text)" }}>
                    {text(customer.customer_id)}
                  </strong>
                </div>
                <div
                  style={{
                    display: "grid",
                    gap: 7,
                    padding: "16px 18px",
                    background: "var(--fs-surface-raised)",
                    border: "1px solid #3a3a3a",
                    borderRadius: 4,
                  }}
                >
                  <small style={{ color: "var(--fs-muted)", fontSize: 12 }}>
                    Account created
                  </small>
                  <strong style={{ fontSize: 17, color: "var(--fs-text)" }}>
                    {customer.account_creation_date
                      ? new Date(
                          customer.account_creation_date,
                        ).toLocaleDateString("en-IN", {
                          day: "2-digit",
                          month: "long",
                          year: "numeric",
                        })
                      : "Not available"}
                  </strong>
                </div>
              </div>
              <div
                style={{
                  background: "var(--fs-surface-raised)",
                  border: "1px solid #3a3a3a",
                  borderRadius: 4,
                  padding: "18px 20px",
                }}
              >
                <RegisteredLocation
                  latitude={customer.customer_registered_latitude}
                  longitude={customer.customer_registered_longitude}
                />
              </div>
            </div>
          </Panel>
          <Panel title="Recent customer transactions">
            {history.loading ? (
              <Loading />
            ) : (
              <ErrorBox message={history.error} />
            )}
            {history.data && (
              <Table
                headers={[
                  "Transaction",
                  "Date",
                  "Amount",
                  "Status",
                  "Merchant",
                ]}
                rows={(history.data.data || []).map((t) => (
                  <tr key={t.transaction_id}>
                    <td className="mono accent">{t.transaction_id}</td>
                    <td>{shortDate(t.timestamp)}</td>
                    <td className="amount">{money(t.amount)}</td>
                    <td>
                      <Status value={t.transaction_status} />
                    </td>
                    <td>{text(t.merchant_category)}</td>
                  </tr>
                ))}
              />
            )}
          </Panel>
        </>
      )}
    </>
  );
}
function ModelCustomerSummary() {
  const scored = useApi("/api/v1/predictions/customer-summary");
  return (
    <>
      <div className="stats three" style={{ marginBottom: 16 }}>
        <Stat
          icon={ShieldAlert}
          label="Customers with model alerts"
          value={
            scored.error ? "Unavailable" : num(scored.data?.flagged_customers)
          }
          detail="At least one flagged prediction"
          tone="amber"
        />
        <Stat
          icon={ShieldCheck}
          label="Scored customers without alerts"
          value={
            scored.error ? "Unavailable" : num(scored.data?.no_alert_customers)
          }
          detail="Not verified legitimate"
          tone="green"
        />
        <Stat
          icon={BrainCircuit}
          label="Customers assessed"
          value={
            scored.error ? "Unavailable" : num(scored.data?.scored_customers)
          }
          detail="Unique customers with saved predictions"
          tone="purple"
        />
      </div>
      <ErrorBox message={scored.error} />
    </>
  );
}
function Analytics() {
  const categories = useApi("/api/v1/analytics/merchant-categories?limit=50");
  const status = useApi("/api/v1/analytics/status-distribution");
  const trends = useApi("/api/v1/analytics/transaction-trends?days=90");
  const colors = [
    "#a6a6a6",
    "#b8b8b8",
    "#a9a9a9",
    "#c6c6c6",
    "#a6a6a6",
    "#9c9c9c",
  ];
  return (
    <>
      <Heading
        tag="DATA EXPLORATION"
        title="Transaction analytics"
        description="Explore operational activity, merchant segments and payment statuses."
      />
      <ModelCustomerSummary />
      <div className="split fs-analytics-donuts">
        <Panel
          title="Payment status breakdown"
          subtitle="Counts reflect transaction outcomes, not fraud verdicts"
        >
          {status.loading ? <Loading /> : <ErrorBox message={status.error} />}
          {status.data?.data?.length > 0 && (
            <PaymentDonut data={status.data.data} />
          )}
        </Panel>
        <Panel
          title="Merchant categories"
          subtitle="Transaction volume by merchant type"
        >
          {categories.loading ? (
            <Loading />
          ) : (
            <ErrorBox message={categories.error} />
          )}
          {categories.data?.data?.length > 0 && (
            <MerchantMix owner="analytics" data={categories.data.data} />
          )}
        </Panel>
      </div>
      <Panel
        title="90-day transaction trend"
        subtitle="Relative to the latest timestamp in the imported dataset"
      >
        {trends.loading ? <Loading /> : <ErrorBox message={trends.error} />}
        {trends.data?.data?.length > 0 && (
          <TrendChart data={trends.data.data} days={90} />
        )}
      </Panel>
    </>
  );
}
function Cases({ initialTx = "" }) {
  const [reload, setReload] = useState(0);
  const [filter, setFilter] = useState("");
  const { data, loading, error } = useApi(
    "/api/v1/cases?" + qs({ status: filter, limit: 50 }),
    [reload],
  );
  const [tx, setTx] = useState(initialTx);
  useEffect(() => {
    if (initialTx) setTx(initialTx);
  }, [initialTx]);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState("");
  const [notice, setNotice] = useState("");
  const create = async (e) => {
    e.preventDefault();
    setBusy(true);
    setFormError("");
    setNotice("");
    try {
      await request("/api/v1/cases", {
        method: "POST",
        body: { transaction_id: tx.trim(), notes },
      });
      setTx("");
      setNotes("");
      setNotice("Case created successfully.");
      setReload((n) => n + 1);
      goSection("fs-case-queue");
    } catch (e) {
      setFormError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const update = async (id, status, notes) => {
    try {
      await request("/api/v1/cases/" + id, {
        method: "PATCH",
        body: { status, notes },
      });
      setNotice("Case updated.");
      setReload((n) => n + 1);
    } catch (e) {
      setFormError(e.message);
    }
  };
  return (
    <>
      <Heading
        tag="CASE MANAGEMENT"
        title="Investigations"
        description="Track and update reviews of suspicious transactions."
      />
      <div className="split case-layout">
        <Panel
          title="Open an investigation"
          subtitle="Create a case for a transaction in your database"
        >
          <form onSubmit={create} className="case-form">
            <label>
              Transaction ID
              <input
                value={tx}
                onChange={(e) => setTx(e.target.value)}
                required
                placeholder="Existing transaction ID"
              />
            </label>
            <label>
              Investigator notes
              <textarea
                rows={4}
                maxLength={4000}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Reason for review (optional)"
              />
            </label>
            <button disabled={busy || !tx.trim()} className="primary">
              <Plus size={17} />
              {busy ? "Creating…" : "Create case"}
            </button>
          </form>
          <ErrorBox message={formError} />
          {notice && (
            <p className="success-msg">
              <CheckCircle2 size={16} />
              {notice}
            </p>
          )}
        </Panel>
        <Panel
          sectionId="fs-case-queue"
          title="Investigation queue"
          subtitle="Latest 50 cases"
          action={
            <select
              className="small-select"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="">All cases</option>
              <option value="open">Open</option>
              <option value="investigating">Investigating</option>
              <option value="closed">Closed</option>
            </select>
          }
        >
          {loading ? <Loading /> : <ErrorBox message={error} />}
          {data && (
            <div className="case-list">
              {!data.data?.length ? (
                <Empty>No investigation cases yet.</Empty>
              ) : (
                data.data.map((c) => (
                  <div className="case-item" key={c.id}>
                    <div className="case-top">
                      <strong>Case #{c.id}</strong>
                      <Status value={c.status} />
                    </div>
                    <span className="mono accent">{c.transaction_id}</span>
                    <p>{c.notes || "No notes added"}</p>
                    <div className="case-bottom">
                      <small>{shortDate(c.updated_at)}</small>
                      <select
                        value={c.status}
                        onChange={(e) => update(c.id, e.target.value, c.notes)}
                      >
                        <option value="open">Open</option>
                        <option value="investigating">Investigating</option>
                        <option value="closed">Closed</option>
                      </select>
                    </div>
                  </div>
                ))
              )}
            </div>
          )}
        </Panel>
      </div>
    </>
  );
}
function useMonitoringPoll(path) {
  return useApi(path);
}
function Monitoring() {
  const [clockTick, setClockTick] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setClockTick(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const status = useMonitoringPoll("/api/v1/monitoring/status");
  const health = useMonitoringPoll("/health");
  const monitoringHistory = useMonitoringPoll(
    "/api/v1/monitoring/history?limit=25",
  );
  const data = status.data;
  // Automatic drift display correction
  const historicalDrift = data?.drift || {};
  const automatic = data?.automatic_drift || {};
  const autoBaseline = automatic.baseline || {};
  const lastAuto = automatic.last_evaluation || {};
  const hasAutoEvaluation = Boolean(lastAuto.evaluated_at_utc);
  const drift = hasAutoEvaluation
    ? lastAuto
    : {
        status: "not_evaluated",
        message: "Waiting for the first completed automatic drift evaluation.",
      };
  const runningAuto = automatic.status === "evaluating";
  const autoDone = Number(automatic.processed || 0),
    autoTotal = Number(automatic.total || 0);
  const autoPercent =
    autoTotal > 0 ? Math.min(100, Math.round((autoDone / autoTotal) * 100)) : 0;
  const nextAutoMs = automatic.next_evaluation_at_utc
    ? Date.parse(automatic.next_evaluation_at_utc)
    : NaN;
  const nextAutoSeconds = Number.isFinite(nextAutoMs)
    ? Math.max(0, Math.ceil((nextAutoMs - clockTick) / 1000))
    : null;
  const countdown =
    nextAutoSeconds === null
      ? "Not scheduled"
      : `${Math.floor(nextAutoSeconds / 60)}m ${String(nextAutoSeconds % 60).padStart(2, "0")}s`;
  const localAutoTime = (v) => {
    if (!v) return "—";
    const d = new Date(v);
    if (!Number.isFinite(d.getTime())) return "—";
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Kolkata",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
    }).formatToParts(d);
    const m = Object.fromEntries(parts.map((x) => [x.type, x.value]));
    return `${m.year}-${m.month}-${m.day} ${m.hour}:${m.minute}:${m.second} IST`;
  };
  const autoFeatures = Array.isArray(lastAuto.features)
    ? lastAuto.features
    : [];
  const autoValidFeatures = autoFeatures.filter(
    (f) => f.psi != null && Number.isFinite(Number(f.psi)),
  );
  const autoPsiMax = Math.max(
    0.3,
    ...autoValidFeatures.map((f) => Number(f.psi)),
  );
  const metadata = historicalDrift.metadata || {};
  const features = autoFeatures;
  const validFeatures = features.filter(
    (f) =>
      f.psi !== null && f.psi !== undefined && Number.isFinite(Number(f.psi)),
  );
  const driftClass = (s) =>
    s === "High"
      ? "drift-high"
      : s === "Moderate"
        ? "drift-moderate"
        : s === "Low"
          ? "drift-low"
          : "drift-none";
  const severity =
    drift.status === "high_drift"
      ? "High drift"
      : drift.status === "moderate_drift"
        ? "Moderate drift"
        : drift.status === "low_drift"
          ? "Low drift"
          : "Not evaluated";
  const lastUpdated = lastAuto.evaluated_at_utc;
  const psiMax = Math.max(0.3, ...validFeatures.map((f) => Number(f.psi)));
  const hasHistoricalReport = Boolean(
    historicalDrift.status &&
    historicalDrift.status !== "not_evaluated" &&
    Array.isArray(historicalDrift.features) &&
    historicalDrift.features.length,
  );
  return (
    <>
      <div className="intro">
        <div>
          <span className="eyebrow">SYSTEM HEALTH / MODEL GOVERNANCE</span>
          <h1>
            <MotionTitle>Model & system monitoring</MotionTitle>
          </h1>
          <p>Database health and automatic feature drift monitoring.</p>
        </div>
      </div>
      <ErrorBox message={status.error} />
      <ErrorBox message={health.error} />
      <style>{` .fs-monitor-v2{display:grid;gap:18px;max-width:none;margin-inline:0;width:100%;min-width:0}.fs-monitor-v2 .panel{margin:0;padding:22px;min-width:0}.fs-monitor-v2 .panel-head{margin-bottom:18px}.fs-monitor-v2 .panel h3{font-size:16px}.fs-monitor-v2 .monitor-columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;align-items:stretch}.fs-monitor-v2 .monitor-assessment-panel{grid-column:1;grid-row:1}.fs-monitor-v2 .monitor-model-panel{grid-column:2;grid-row:1}.fs-monitor-v2 .monitor-feature-panel,.fs-monitor-v2 .monitor-worker-panel{grid-column:1/-1}.fs-monitor-v2 .monitor-feature-panel{grid-row:2}.fs-monitor-v2 .monitor-worker-panel{grid-row:3}.fs-monitor-v2 .monitor-metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0;padding:6px 0 16px;border-bottom:1px solid var(--fs-line)}.fs-monitor-v2 .monitor-metric{padding:4px 20px;border-left:1px solid var(--fs-line);min-width:0}.fs-monitor-v2 .monitor-metric:first-child{border-left:0;padding-left:0}.fs-monitor-v2 .monitor-metric strong{display:block;font-size:clamp(17px,1.5vw,24px);margin-top:8px;overflow-wrap:anywhere}.fs-monitor-v2 .monitor-metric small{display:block;color:var(--fs-muted);margin-top:5px;font-size:12px}.fs-monitor-v2 .monitor-schedule{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 24px}.fs-monitor-v2 .monitor-schedule>div{padding:12px 0;border-bottom:1px solid var(--fs-line);display:grid;gap:6px;overflow-wrap:anywhere}.fs-monitor-v2 .monitor-feature{display:grid;grid-template-columns:minmax(180px,260px) minmax(80px,1fr) 90px 75px;gap:16px;align-items:center;padding:9px 0;border-bottom:1px solid var(--fs-line)}.fs-monitor-v2 .monitor-feature>strong{font-size:13px}.fs-monitor-v2 .monitor-feature>span{text-align:right}.fs-monitor-v2 .monitor-feature>small{grid-column:1/-1}.fs-monitor-v2 .monitor-history{margin-top:16px}.fs-monitor-v2 .monitor-history table{width:100%;min-width:760px}.fs-monitor-v2 .monitor-history th:not(:first-child),.fs-monitor-v2 .monitor-history td:not(:first-child){text-align:center}.fs-monitor-v2 .monitor-history td{vertical-align:middle;padding-block:14px}.fs-monitor-v2 .model-info>div{padding-block:16px}.fs-monitor-v2 .notice{margin:0}@media(max-width:900px){.fs-monitor-v2 .monitor-columns{grid-template-columns:1fr}.fs-monitor-v2 .monitor-columns>.panel{grid-column:1;grid-row:auto}.fs-monitor-v2 .monitor-schedule{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:650px){.fs-monitor-v2 .panel{padding:16px}.fs-monitor-v2 .monitor-metrics,.fs-monitor-v2 .monitor-schedule{grid-template-columns:1fr}.fs-monitor-v2 .monitor-metric{border-left:0;padding:10px 0}.fs-monitor-v2 .monitor-feature{grid-template-columns:minmax(0,1fr) 80px 55px;gap:8px}.fs-monitor-v2 .monitor-feature .monitor-bar{grid-column:1/-1!important;grid-row:2!important}.fs-monitor-v2 .monitor-feature>span:nth-child(2){grid-column:2!important}.fs-monitor-v2 .monitor-feature>span:nth-child(3){grid-column:3!important}} .fs-monitor-v2 .monitor-clean-metrics,.fs-monitor-v2 .monitor-clean-schedule{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.fs-monitor-v2 .monitor-clean-metrics>div{padding:16px;background:var(--fs-surface-raised);border:1px solid var(--fs-line);border-radius:4px}.fs-monitor-v2 .monitor-clean-metrics small,.fs-monitor-v2 .monitor-clean-schedule small{display:block;color:var(--fs-muted);font-size:12px;margin-bottom:8px}.fs-monitor-v2 .monitor-clean-metrics strong{display:block;font-size:24px}.fs-monitor-v2 .monitor-clean-schedule{grid-template-columns:repeat(4,minmax(0,1fr))}.fs-monitor-v2 .monitor-clean-schedule>div{min-width:0;padding:16px;background:var(--fs-surface-raised);border:1px solid var(--fs-line);border-radius:4px}.fs-monitor-v2 .monitor-clean-schedule strong{font-size:13px;overflow-wrap:anywhere}.fs-monitor-v2 .monitor-clean-history{margin-top:0}.fs-monitor-v2 .monitor-clean-history .status{display:inline-flex;box-sizing:border-box;width:168px;min-width:168px;max-width:168px;min-height:32px;justify-content:center;align-items:center;white-space:normal;text-align:center;padding:6px 10px}.fs-monitor-v2 .monitor-clean-history th:nth-child(2),.fs-monitor-v2 .monitor-clean-history td:nth-child(2){text-align:center;width:192px}@media(max-width:900px){.fs-monitor-v2 .monitor-clean-schedule{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:650px){.fs-monitor-v2 .monitor-clean-metrics,.fs-monitor-v2 .monitor-clean-schedule{grid-template-columns:1fr}}`}</style>
      <div className="fs-monitor-v2">
        <div className="stats three">
          <Stat
            icon={Database}
            label="Monitored transactions"
            value={num(automatic.cumulative?.monitored_transactions)}
            detail="Evaluated imports"
          />
          <Stat
            icon={BrainCircuit}
            label="Active model"
            value={text(data?.model?.name).replace(/^FraudShield /, "")}
            detail="Used for future predictions"
            textValue
          />
          <Stat
            icon={ShieldCheck}
            label="System status"
            value={
              health.error
                ? "Unavailable"
                : health.data?.status === "ok"
                  ? "Online"
                  : health.loading
                    ? "Checking…"
                    : "Unavailable"
            }
            detail={
              automatic.status === "failed"
                ? "Monitoring failed"
                : automatic.enabled && automatic.worker_alive
                  ? "Monitoring active"
                  : "Monitoring inactive"
            }
            textValue
          />
        </div>
        <div className="monitor-columns">
          {" "}
          <Panel
            className="monitor-assessment-panel"
            title="Latest automatic drift assessment"
            subtitle="Latest completed automatic evaluation"
          >
            {status.loading && !data ? <Loading /> : null}
            {data && (
              <div style={{ display: "grid", gap: 13 }}>
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 12,
                    flexWrap: "wrap",
                  }}
                >
                  <span
                    className={"status " + driftClass(severity.split(" ")[0])}
                  >
                    <span className="dot" />
                    {severity}
                  </span>
                  <span style={{ color: "var(--fs-muted)", fontSize: 12 }}>
                    {num(drift.features_evaluated ?? validFeatures.length)} of{" "}
                    {num(drift.features_monitored ?? features.length)} features
                    evaluated
                  </span>
                </div>
                <p
                  style={{
                    margin: 0,
                    color: "var(--fs-muted)",
                    lineHeight: 1.6,
                  }}
                >
                  {text(drift.message)}
                </p>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(3,minmax(0,1fr))",
                    gap: 10,
                  }}
                >
                  {[
                    ["High", drift.high_drift_features],
                    ["Moderate", drift.moderate_drift_features],
                    ["Low", drift.low_drift_features],
                  ].map(([label, count]) => (
                    <div
                      key={label}
                      style={{
                        background: "var(--fs-surface-raised)",
                        border: "1px solid #3a3a3a",
                        borderRadius: 4,
                        padding: 12,
                      }}
                    >
                      <span style={{ fontSize: 12, color: "var(--fs-muted)" }}>
                        {label}
                      </span>
                      <strong
                        className={"drift-" + label.toLowerCase()}
                        style={{ display: "block", fontSize: 23, marginTop: 4 }}
                      >
                        {num(count)}
                      </strong>
                    </div>
                  ))}
                </div>
                <small style={{ color: "var(--fs-muted)" }}>
                  Report updated: {localAutoTime(lastUpdated)}
                </small>
              </div>
            )}
          </Panel>
          <Panel
            className="monitor-model-panel"
            title="Model details"
            subtitle="Read-only information from the saved training artifact"
          >
            {status.loading && !data ? <Loading /> : null}
            {data && (
              <div className="model-info">
                <div>
                  <span>Name</span>
                  <strong>
                    {{
                      "FraudShield XGBoost": "XGBoost",
                      "FraudShield Hist Gradient Boosting":
                        "Histogram Gradient Boosting",
                      "FraudShield Histogram Gradient Boosting":
                        "Histogram Gradient Boosting",
                      "FraudShield Random Forest": "Random Forest",
                      "FraudShield Logistic Regression": "Logistic Regression",
                    }[data.model?.name] || text(data.model?.name)}
                  </strong>
                </div>
                <div>
                  <span>Decision threshold</span>
                  <strong>
                    {data.model?.threshold != null
                      ? Number(data.model.threshold).toFixed(4)
                      : "—"}
                  </strong>
                </div>
                <div>
                  <span>Validation average precision</span>
                  <strong>
                    {data.model?.validation_average_precision != null
                      ? Number(data.model.validation_average_precision).toFixed(
                          4,
                        )
                      : "—"}
                  </strong>
                </div>
              </div>
            )}
          </Panel>
          <Panel
            className="monitor-feature-panel"
            title="Feature drift analysis"
            subtitle="Population Stability Index (PSI) — higher values indicate greater distribution change"
          >
            {status.loading && !data ? <Loading /> : null}
            {data &&
              (!validFeatures.length ? (
                <Empty>
                  Waiting for the first completed automatic drift evaluation.
                </Empty>
              ) : (
                <div style={{ display: "grid", gap: 3 }}>
                  {validFeatures.map((f) => {
                    const psi = Number(f.psi),
                      cls = driftClass(f.status),
                      width = Math.max(0, Math.min(100, (psi / psiMax) * 100));
                    return (
                      <div key={f.feature} className="monitor-feature">
                        <strong
                          style={{ fontSize: 13, overflowWrap: "anywhere" }}
                        >
                          {readableFeature(f.feature)}
                        </strong>
                        <span
                          style={{
                            gridColumn: 3,
                            gridRow: 1,
                            fontVariantNumeric: "tabular-nums",
                            fontSize: 12,
                            color: "var(--fs-text)",
                          }}
                        >
                          {psi.toFixed(6)}
                        </span>
                        <span
                          className={cls}
                          style={{
                            gridColumn: 4,
                            gridRow: 1,
                            fontSize: 12,
                            textAlign: "right",
                          }}
                        >
                          {text(f.status)}
                        </span>
                        <div
                          className="monitor-bar"
                          style={{
                            gridColumn: 2,
                            gridRow: 1,
                            height: 8,
                            background: "var(--fs-surface-raised)",
                            borderRadius: 4,
                            overflow: "hidden",
                          }}
                          role="img"
                          aria-label={`${readableFeature(f.feature)} PSI ${psi.toFixed(6)}, ${f.status} drift`}
                        >
                          <div
                            className={"drift-bar " + cls}
                            style={{
                              height: "100%",
                              width: `${width}%`,
                              background: "currentColor",
                              borderRadius: 4,
                            }}
                          />
                        </div>
                        {f.reason && (
                          <small style={{ color: "#adadad" }}>{f.reason}</small>
                        )}
                      </div>
                    );
                  })}
                  <p
                    style={{
                      margin: 0,
                      fontSize: 12,
                      color: "var(--fs-muted)",
                    }}
                  >
                    Classification thresholds: Low below 0.10 · Moderate from
                    0.10 to below 0.25 · High at 0.25 or above. These are
                    monitoring heuristics, not fraud verdicts.
                  </p>
                </div>
              ))}
          </Panel>
          <Panel
            className="monitor-worker-panel"
            title="Automatic drift monitoring"
            action={
              <span className="status">
                <span className="dot" />
                {!data
                  ? status.error
                    ? "Unavailable"
                    : "Checking…"
                  : !automatic.enabled
                    ? "Disabled"
                    : automatic.status === "failed"
                      ? "Failed"
                      : !automatic.worker_alive
                        ? "Inactive"
                        : runningAuto
                          ? "Evaluating"
                          : automatic.status === "idle"
                            ? "Idle"
                            : text(automatic.status).replaceAll("_", " ")}
              </span>
            }
          >
            <div style={{ display: "grid", gap: 16 }}>
              <div className="monitor-clean-metrics">
                {[
                  ["Adaptive baseline", num(autoBaseline.baseline_rows)],
                  [
                    "Latest evaluated batch",
                    num(lastAuto.new_transactions_evaluated),
                  ],
                  ["Pending transactions", num(automatic.pending_transactions)],
                ].map(([label, value]) => (
                  <div key={label}>
                    <small>{label}</small>
                    <strong>{value}</strong>
                  </div>
                ))}
              </div>
              {runningAuto && (
                <div
                  style={{
                    padding: 15,
                    border: "1px solid #454545",
                    background: "var(--fs-surface-raised)",
                    borderRadius: 4,
                    display: "grid",
                    gap: 10,
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      gap: 12,
                      flexWrap: "wrap",
                    }}
                  >
                    <strong style={{ fontSize: 13 }}>
                      Evaluating · {text(automatic.stage).replaceAll("_", " ")}
                    </strong>
                    <strong style={{ color: "var(--fs-accent)" }}>
                      {autoTotal > 0 ? `${autoPercent}%` : "Preparing batch…"}
                    </strong>
                  </div>
                  <div
                    role="progressbar"
                    aria-valuemin={0}
                    aria-valuemax={autoTotal || undefined}
                    aria-valuenow={autoTotal ? autoDone : undefined}
                    style={{
                      height: 12,
                      background: "var(--fs-surface-raised)",
                      borderRadius: 4,
                      overflow: "hidden",
                    }}
                  >
                    <div
                      style={{
                        width: `${autoPercent}%`,
                        height: "100%",
                        background: "#a6a6a6",
                        transition: "width .4s",
                      }}
                    />
                  </div>
                  <small style={{ color: "var(--fs-muted)" }}>
                    {autoTotal
                      ? `${num(autoDone)} / ${num(autoTotal)} features extracted`
                      : "Waiting for batch size from backend"}
                  </small>
                </div>
              )}
              {automatic.status === "failed" && (
                <ErrorBox
                  message={
                    automatic.error ||
                    "Monitoring failed; inspect backend logs."
                  }
                />
              )}
              <div className="monitor-clean-schedule">
                {[
                  [
                    "Next check",
                    !data
                      ? "—"
                      : automatic.enabled && automatic.worker_alive
                        ? countdown
                        : "Not scheduled",
                  ],
                  [
                    "Scheduled time",
                    localAutoTime(automatic.next_evaluation_at_utc),
                  ],
                  ["Last check", localAutoTime(automatic.last_checked_at_utc)],
                  [
                    "Interval",
                    automatic.interval_seconds
                      ? `${Math.round(automatic.interval_seconds / 60)} min`
                      : "—",
                  ],
                ].map(([label, value]) => (
                  <div key={label}>
                    <small>{label}</small>
                    <strong>{value}</strong>
                  </div>
                ))}
              </div>
              {autoBaseline.warning && (
                <small style={{ color: "var(--fs-muted)" }}>
                  Baseline policy: {autoBaseline.warning}
                </small>
              )}
            </div>
          </Panel>
        </div>
        <Panel
          className="monitor-history-panel"
          title="Automatic monitoring history"
          action={
            <small style={{ color: "var(--fs-muted)" }}>
              {monitoringHistory.data
                ? `${num(monitoringHistory.data.total_records)} evaluations · Latest 25`
                : "Latest 25 evaluations"}
            </small>
          }
        >
          {monitoringHistory.loading && !monitoringHistory.data ? (
            <Loading />
          ) : null}
          <ErrorBox message={monitoringHistory.error} />
          {monitoringHistory.data &&
            (!monitoringHistory.data?.data?.length ? (
              <Empty>No evaluations recorded yet.</Empty>
            ) : (
              <div className="monitor-history monitor-clean-history">
                <Table
                  headers={[
                    "Evaluated at",
                    "Drift status",
                    "Transactions",
                    "High",
                    "Moderate",
                    "Low",
                    "Pending",
                  ]}
                  rows={monitoringHistory.data.data.map((r, i) => (
                    <tr key={r.evaluated_at_utc || i}>
                      <td>{shortDate(r.evaluated_at_utc)}</td>
                      <td>
                        <span className="status">
                          <span className="dot" />
                          {text(r.status).replaceAll("_", " ")}
                        </span>
                      </td>
                      <td>{num(r.new_transactions_evaluated)}</td>
                      <td>{num(r.high_drift_features)}</td>
                      <td>{num(r.moderate_drift_features)}</td>
                      <td>{num(r.low_drift_features)}</td>
                      <td>{num(r.pending_transactions)}</td>
                    </tr>
                  ))}
                />
              </div>
            ))}
        </Panel>
        <div className="notice">
          <Info size={17} /> Validation average precision comes from model
          training, not live performance. Drift assessments are not fraud
          verdicts.
        </div>
      </div>
    </>
  );
}

const IMPORT_JOB_KEY = "fraudshield_import_last_job_v2";
const importNum = (v) => new Intl.NumberFormat("en-IN").format(Number(v || 0));
const importTerminal = new Set([
  "completed",
  "failed",
  "cancelled",
  "preview_expired",
  "interrupted",
  "master_sync_pending",
]);
const importLabels = {
  previewing: "Validating workbook",
  preview_customers: "Validating customers",
  preview_transactions: "Validating transactions",
  customers: "Importing customers into SQLite",
  transactions: "Importing transactions into SQLite",
  completed: "Import completed",
  master_transactions: "Exporting master transactions",
  master_customers: "Exporting master customers",
  master_finalizing: "Finalizing master CSV",
  master_verifying: "Verifying generated CSV",
  master_backup: "Creating recovery backup",
  master_replacing: "Replacing master CSV safely",
  master_complete: "Master workbook saved",
  preview_expired: "Preview expired",
  interrupted: "Import interrupted",
  master_sync_pending: "Master synchronization pending",
};
function ImportErrorNotice({ message }) {
  return message ? (
    <div className="error" role="alert">
      <AlertTriangle size={17} />
      {message}
    </div>
  ) : null;
}
function ImportMetric({ label, value, detail }) {
  return (
    <div className="stat">
      <div className="stat-top">
        <span>{label}</span>
      </div>
      <strong>{importNum(value)}</strong>
      <small>{detail}</small>
    </div>
  );
}
function ImportProgress({ job, uploadPercent }) {
  if (uploadPercent !== null)
    return (
      <div style={{ display: "grid", gap: 9, marginTop: 14 }}>
        <strong>Uploading workbook</strong>
        <div
          role="progressbar"
          aria-valuenow={uploadPercent}
          aria-valuemin={0}
          aria-valuemax={100}
          style={{
            height: 11,
            background: "var(--fs-surface-raised)",
            borderRadius: 4,
            overflow: "hidden",
          }}
        >
          <div
            style={{
              width: `${uploadPercent}%`,
              height: "100%",
              background: "#9b9b9b",
            }}
          />
        </div>
        <small>{uploadPercent}% of file bytes transferred</small>
      </div>
    );
  if (!job) return null;
  const stage = job.stage || job.status;
  const done = Number(job.processed || 0),
    total = Number(job.total || 0);
  const measurable =
    total > 0 &&
    ![
      "master_finalizing",
      "master_verifying",
      "master_backup",
      "master_replacing",
    ].includes(stage);
  const pct = measurable ? Math.min(100, (done / total) * 100) : null;
  const finished = job.status === "completed";
  const ready = job.status === "awaiting_confirmation";
  return (
    <div
      style={{
        display: "grid",
        gap: 10,
        marginTop: 16,
        padding: 16,
        background: "var(--fs-surface-raised)",
        border: "1px solid #3a3a3a",
        borderRadius: 4,
      }}
      aria-live="polite"
    >
      <strong>
        {finished
          ? "Import completed"
          : importLabels[stage] || String(stage).replaceAll("_", " ")}
      </strong>
      <small style={{ color: "var(--fs-muted)" }}>
        Job {job.job_id?.slice(0, 12)} · {job.filename || "Excel workbook"}
      </small>
      {ready && (
        <span className="success-msg">
          <CheckCircle2 size={16} /> Preview finished. Awaiting your decision;
          no import is running.
        </span>
      )}
      {!ready && !importTerminal.has(job.status) && (
        <>
          {measurable ? (
            <>
              <div
                role="progressbar"
                aria-valuenow={Math.round(pct)}
                aria-valuemin={0}
                aria-valuemax={100}
                style={{
                  height: 11,
                  background: "var(--fs-surface-raised)",
                  borderRadius: 4,
                  overflow: "hidden",
                }}
              >
                <div
                  style={{
                    width: `${pct}%`,
                    height: "100%",
                    background: "#9b9b9b",
                    transition: "width .3s",
                  }}
                />
              </div>
              <small>
                {importNum(done)} / {importNum(total)} rows · {pct.toFixed(1)}%
                of this stage
              </small>
              {pct === 100 && (
                <small style={{ color: "var(--fs-muted)" }}>
                  This stage is complete; the entire import is not yet finished.
                </small>
              )}
            </>
          ) : (
            <div
              style={{
                display: "flex",
                gap: 9,
                alignItems: "center",
                color: "var(--fs-muted)",
              }}
            >
              <RefreshCw size={15} className="spin" /> Working — completion time
              cannot be measured accurately for this step.
            </div>
          )}
        </>
      )}
      {finished && (
        <span className="success-msg">
          <CheckCircle2 size={16} /> Database import and master CSV save
          confirmed.
        </span>
      )}
      {job.status === "master_sync_pending" && (
        <ImportErrorNotice
          message={
            job.error ||
            "Database import committed, but master CSV synchronization is pending. Do not reimport."
          }
        />
      )}
      {job.error && job.status !== "master_sync_pending" && (
        <ImportErrorNotice message={job.error} />
      )}
    </div>
  );
}

function ImportTransactions() {
  const [file, setFile] = useState(null),
    [job, setJob] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [history, setHistory] = useState([]),
    [historyError, setHistoryError] = useState("");
  const [verified, setVerified] = useState(false),
    [permanent, setPermanent] = useState(false),
    [uploadPercent, setUploadPercent] = useState(null);
  const inFlight = useRef(false);
  const refreshHistory = useCallback(async () => {
    try {
      const response = await request("/api/v1/transactions/import/history");
      setHistory(response.data || []);
      setHistoryError("");
    } catch (e) {
      setHistoryError(e.message);
    }
  }, []);
  const refreshJob = useCallback(
    async (id) => {
      if (!id) return;
      const response = await request(
        "/api/v1/transactions/import/" + encodeURIComponent(id),
      );
      setJob(response);
      if (importTerminal.has(response.status)) refreshHistory();
    },
    [refreshHistory],
  );
  useEffect(() => {
    refreshHistory();

    try {
      const id = window.localStorage.getItem(IMPORT_JOB_KEY);

      if (!id) return;

      refreshJob(id).catch((e) => {
        const message = String(e.message || "").trim();

        if (message.toLowerCase() === "unknown import job") {
          try {
            if (window.localStorage.getItem(IMPORT_JOB_KEY) === id) {
              window.localStorage.removeItem(IMPORT_JOB_KEY);
              setJob((current) => (current?.job_id === id ? null : current));
              setError("");
            }
          } catch {}

          refreshHistory();
          return;
        }

        setError("Unable to recover import status: " + message);
      });
    } catch {}
  }, [refreshHistory, refreshJob]);
  useEffect(() => subscribeChanges(refreshHistory), [refreshHistory]);
  useEffect(() => {
    const t = setInterval(() => {
      refreshHistory();
      if (job?.job_id) refreshJob(job.job_id).catch((e) => setError(e.message));
    }, 15000);
    return () => clearInterval(t);
  }, [refreshHistory, refreshJob, job?.job_id]);
  useEffect(() => {
    if (!job?.job_id) return;
    try {
      window.localStorage.setItem(IMPORT_JOB_KEY, job.job_id);
    } catch {}
  }, [job?.job_id]);
  useEffect(() => {
    if (!job?.job_id || !["previewing", "processing"].includes(job.status))
      return;
    let cancelled = false,
      pending = false;
    const poll = async () => {
      if (cancelled || pending) return;
      pending = true;
      try {
        const r = await request(
          "/api/v1/transactions/import/" + encodeURIComponent(job.job_id),
        );
        if (!cancelled) {
          setJob(r);
          setError("");
          if (importTerminal.has(r.status)) refreshHistory();
        }
      } catch (e) {
        if (!cancelled)
          setError(
            "ImportProgress connection lost: " +
              e.message +
              ". Automatic polling will retry; do not reimport until history is checked.",
          );
      } finally {
        pending = false;
      }
    };
    poll();
    const timer = setInterval(poll, 1200);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [job?.job_id, job?.status, refreshHistory]);
  const upload = async (e) => {
    e.preventDefault();
    if (!file || inFlight.current) return;
    navigationJob.current = true;
    inFlight.current = true;
    setBusy(true);
    setError("");
    setJob(null);
    setUploadPercent(0);
    setVerified(false);
    setPermanent(false);
    try {
      const form = new FormData();
      form.append("file", file);
      const response = await new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", apiRoot + "/api/v1/transactions/import");
        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable)
            setUploadPercent(
              Math.min(100, Math.round((e.loaded / e.total) * 100)),
            );
        };
        xhr.onload = () => {
          let data = {};
          try {
            data = JSON.parse(xhr.responseText || "{}");
          } catch {}
          if (xhr.status >= 200 && xhr.status < 300) resolve(data);
          else
            reject(
              new Error(
                typeof data.detail === "string" ? data.detail : "Upload failed",
              ),
            );
        };
        xhr.onerror = () =>
          reject(new Error("Network error while uploading workbook"));
        xhr.send(form);
      });
      setJob(response);
      refreshHistory();
      if (
        response.status !== "awaiting_confirmation" &&
        response.status !== "completed"
      )
        goSection("fs-import-progress");
    } catch (e) {
      setError(e.message);
    } finally {
      inFlight.current = false;
      setBusy(false);
      setUploadPercent(null);
    }
  };
  const perform = async (action) => {
    if (!job || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      const response = await request(
        "/api/v1/transactions/import/" +
          encodeURIComponent(job.job_id) +
          "/" +
          action,
        {
          method: "POST",
          ...(action === "confirm"
            ? {
                body: {
                  verified_correct_file: verified,
                  accepts_no_undo: permanent,
                  filename: job.filename,
                },
              }
            : {}),
        },
      );
      setJob((old) => ({
        ...old,
        ...response,
        stage: action === "confirm" ? "customers" : old?.stage,
        processed: 0,
        total: 0,
      }));
      if (action === "confirm") {
        navigationJob.current = true;
        if (response.status !== "completed") goSection("fs-import-progress");
      }
      if (action === "cancel") {
        setVerified(false);
        setPermanent(false);
        setFile(null);
      }
      refreshHistory();
    } catch (e) {
      setError(e.message);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };
  const preview = job?.preview,
    result = job?.result;
  const navigationJob = useRef(false);
  useProcessScroll(
    "fs-import-review",
    navigationJob.current &&
      job?.status === "awaiting_confirmation" &&
      Boolean(preview),
    job?.job_id,
  );
  useProcessScroll(
    "fs-import-complete",
    navigationJob.current && job?.status === "completed" && Boolean(result),
    job?.job_id,
  );

  const validNew =
    Number(preview?.customers?.new || 0) +
    Number(preview?.transactions?.new || 0);
  const hasImportableRows = validNew > 0;
  const invalidTotal =
    Number(preview?.customers?.invalid || 0) +
    Number(preview?.transactions?.invalid || 0) +
    Number(preview?.transactions?.unknown_customer || 0);
  const active = [
    "previewing",
    "processing",
    "awaiting_confirmation",
    "master_sync_pending",
  ].includes(job?.status);
  return (
    <>
      <div className="intro">
        <div>
          <span className="eyebrow">SAFE DATA INGESTION</span>
          <h1>
            <MotionTitle>Excel import management</MotionTitle>
          </h1>
          <p>
            Preview and permanently import validated records into SQLite and
            FraudShield_Master.csv.
          </p>
        </div>
      </div>

      <div className="fs-import-stepper">
        <div
          className={
            "fs-import-step " +
            (!job || job.status === "previewing" ? "current" : "")
          }
        >
          <span className="fs-step-number">01</span>
          <div>
            <strong>Upload</strong>
            <small>Select workbook</small>
          </div>
        </div>

        <div className="fs-step-connector" />

        <div
          className={
            "fs-import-step " +
            (job?.status === "awaiting_confirmation" ? "current" : "")
          }
        >
          <span className="fs-step-number">02</span>
          <div>
            <strong>Review</strong>
            <small>Validate and authorize</small>
          </div>
        </div>

        <div className="fs-step-connector" />

        <div
          className={
            "fs-import-step " +
            (["processing", "master_sync_pending", "completed"].includes(
              job?.status,
            )
              ? "current"
              : "")
          }
        >
          <span className="fs-step-number">03</span>
          <div>
            <strong>Import</strong>
            <small>Commit records</small>
          </div>
        </div>
      </div>
      <section className="panel fs-import-upload">
        <div className="panel-head">
          <div>
            <h3>01 / Upload workbook</h3>
            <p>
              One .xlsx workbook with exactly two sheets: Transactions and
              Customers
            </p>
          </div>
        </div>
        <form
          onSubmit={upload}
          style={{ display: "grid", gap: 14, maxWidth: 720 }}
        >
          <input
            type="file"
            accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            disabled={
              [
                "previewing",
                "processing",
                "master_sync_pending",
                "awaiting_confirmation",
              ].includes(job?.status) || busy
            }
            onChange={(e) => {
              setFile(e.target.files?.[0] || null);
              setVerified(false);
              setPermanent(false);
              setError("");
              if (job?.status !== "awaiting_confirmation") setJob(null);
            }}
          />
          <p style={{ color: "var(--fs-muted)", fontSize: 12 }}>
            Transactions require transaction_id, customer_id, timestamp and
            amount. Customers require customer_id, account_creation_date,
            customer_registered_latitude and customer_registered_longitude.
            Preview never inserts records.
          </p>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <button
              className="primary"
              disabled={!file || busy || active}
              type="submit"
            >
              <FileSearch size={16} />{" "}
              {busy ? "Uploading…" : "Preview workbook"}
            </button>
          </div>
        </form>
        <ImportErrorNotice message={error} />
        <div id="fs-import-progress">
          <ImportProgress job={job} uploadPercent={uploadPercent} />
        </div>
      </section>
      {preview && job.status === "awaiting_confirmation" && (
        <section id="fs-import-review" className="panel fs-import-review">
          <div className="panel-head">
            <div>
              <h3>02 / Review and authorize</h3>
              <p>Preview estimates; revalidation occurs during import.</p>
            </div>
          </div>
          <div className="stats three">
            <ImportMetric
              label="New customers"
              value={preview.customers?.new}
              detail={`${importNum(preview.customers?.existing)} existing`}
            />
            <ImportMetric
              label="New transactions"
              value={preview.transactions?.new}
              detail={`${importNum(preview.transactions?.existing)} existing`}
            />
            <ImportMetric
              label="Invalid / unknown"
              value={
                (preview.customers?.invalid || 0) +
                (preview.transactions?.invalid || 0) +
                (preview.transactions?.unknown_customer || 0)
              }
              detail="Potentially skipped rows"
            />
          </div>
          <p style={{ color: "var(--fs-muted)", fontSize: 13 }}>
            Customers: {importNum(preview.customers?.rows)} rows · Transactions:{" "}
            {importNum(preview.transactions?.rows)} rows
          </p>
          {!hasImportableRows && (
            <div className="error" role="alert">
              <AlertTriangle size={18} /> Nothing to import: all records are
              invalid, duplicates, or otherwise ineligible. Cancel this preview
              and select a corrected workbook. No database or master CSV changes
              have been made.
            </div>
          )}
          {hasImportableRows && invalidTotal > 0 && (
            <div className="notice">
              <Info size={17} /> {importNum(invalidTotal)} rows have validation
              problems and may be skipped. Review them before confirmation.
            </div>
          )}
          {!!preview.errors?.length && (
            <div style={{ maxHeight: 220, overflow: "auto" }}>
              {preview.errors.map((e, i) => (
                <p key={i} style={{ fontSize: 12 }}>
                  {e.sheet} row {e.row}: {e.reason}
                </p>
              ))}
            </div>
          )}

          {hasImportableRows && (
            <div className="fs-import-authorization">
              <div className="fs-authorization-heading">
                <div className="fs-authorization-icon">
                  <ShieldCheck size={25} />
                </div>

                <div>
                  <h3>Authorize permanent import</h3>
                  <p>
                    Review the workbook and confirm both requirements before
                    committing records.
                  </p>
                </div>
              </div>

              <div className="fs-import-file-summary">
                <FileSearch size={22} />

                <div>
                  <small>SELECTED WORKBOOK</small>
                  <strong>{job.filename}</strong>
                </div>

                <span>Validated preview</span>
              </div>

              <div className="fs-authorization-options">
                <label
                  className={
                    "fs-authorization-option " + (verified ? "is-checked" : "")
                  }
                >
                  <input
                    type="checkbox"
                    checked={verified}
                    onChange={(e) => setVerified(e.target.checked)}
                  />

                  <div>
                    <strong>Verify workbook</strong>
                    <small>
                      I have verified the filename and reviewed the preview
                      counts.
                    </small>
                  </div>
                </label>

                <label
                  className={
                    "fs-authorization-option " + (permanent ? "is-checked" : "")
                  }
                >
                  <input
                    type="checkbox"
                    checked={permanent}
                    onChange={(e) => setPermanent(e.target.checked)}
                  />

                  <div>
                    <strong>Accept permanent import</strong>
                    <small>
                      I understand that a completed import cannot be undone in
                      FraudShield.
                    </small>
                  </div>
                </label>
              </div>

              <div className="fs-authorization-warning">
                <AlertTriangle size={17} />
                <span>
                  Valid records will be permanently saved to the database and
                  master CSV. Recovery backups are not an Undo feature.
                </span>
              </div>

              <div className="fs-authorization-progress">
                <span>Authorization requirements</span>

                <strong>{Number(verified) + Number(permanent)} / 2</strong>
              </div>

              <div className="fs-authorization-track">
                <div
                  style={{
                    width: (Number(verified) + Number(permanent)) * 50 + "%",
                  }}
                />
              </div>
            </div>
          )}
          <div className="fs-import-actions">
            {hasImportableRows && (
              <button
                className="primary"
                disabled={busy || !verified || !permanent}
                onClick={() => perform("confirm")}
              >
                <CheckCircle2 size={16} /> Authorize and import
              </button>
            )}
            <button
              className="secondary"
              disabled={busy}
              onClick={() => perform("cancel")}
            >
              <X size={16} /> Cancel preview
            </button>
          </div>
        </section>
      )}
      {job?.status === "completed" && result && (
        <section id="fs-import-complete" className="panel">
          <div className="panel-head">
            <div>
              <h3>Import completed</h3>
              <p>{result.filename}</p>
            </div>
          </div>
          <div className="stats three">
            <ImportMetric
              label="Customers inserted"
              value={result.customers_inserted}
              detail="New profiles"
            />
            <ImportMetric
              label="Transactions inserted"
              value={result.inserted}
              detail="New transactions"
            />
            <ImportMetric
              label="Duplicates skipped"
              value={
                (result.duplicates_skipped || 0) +
                (result.customers_duplicates_skipped || 0)
              }
              detail="Across both sheets"
            />
          </div>
          <p style={{ color: "var(--fs-muted)", fontSize: 13 }}>
            {result.message}
          </p>
          <p style={{ fontSize: 12, color: "var(--fs-muted)" }}>
            Invalid customers: {importNum(result.customers_invalid_skipped)} ·
            Invalid transactions: {importNum(result.invalid_skipped)} · Unknown
            customers: {importNum(result.unknown_customers_skipped)}
          </p>
        </section>
      )}
      <section className="panel fs-import-history">
        <div className="panel-head">
          <div>
            <h3>Import history</h3>
            <p>Audit history only; completed imports cannot be undone.</p>
          </div>
        </div>
        <ImportErrorNotice message={historyError} />
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>File</th>
                <th>Imported at</th>
                <th>Status</th>
                <th>Inserted records</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {history.map((item) => {
                let r = {};
                try {
                  r = JSON.parse(item.result_json || "{}");
                } catch {}
                return (
                  <tr key={item.job_id}>
                    <td>
                      <strong>{item.filename}</strong>
                      <div className="mono" style={{ fontSize: 11 }}>
                        {item.job_id.slice(0, 12)}
                      </div>
                    </td>
                    <td>
                      {item.created_at
                        ? new Date(item.created_at).toLocaleString("en-IN")
                        : "—"}
                    </td>
                    <td>{item.status}</td>
                    <td>
                      {importNum(r.inserted)} transactions ·{" "}
                      {importNum(r.customers_inserted)} customers
                    </td>
                    <td>
                      {item.status === "completed"
                        ? "Permanent"
                        : item.status === "master_sync_pending"
                          ? "Master save pending"
                          : "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p style={{ fontSize: 12, color: "var(--fs-muted)" }}>
          Never repeat an import solely because the progress screen lost its
          connection. Verify history first.
        </p>
      </section>
    </>
  );
}

function BatchAnalysis({ openCustomer }) {
  const [status, setStatus] = useState(null),
    [summary, setSummary] = useState(null),
    [group, setGroup] = useState("flagged"),
    [page, setPage] = useState(1),
    [search, setSearch] = useState(""),
    [rows, setRows] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [statusUnavailable, setStatusUnavailable] = useState(true);
  const refreshing = useRef(false);
  const refresh = useCallback(async () => {
    if (refreshing.current) return;
    refreshing.current = true;
    try {
      const [a, b] = await Promise.all([
        request("/api/v1/predictions/batch/status"),
        request("/api/v1/predictions/customer-summary"),
      ]);
      setStatus(a);
      setSummary(b);
      setStatusUnavailable(false);
    } catch (e) {
      setStatusUnavailable(true);
      setError(e.message);
    } finally {
      refreshing.current = false;
    }
  }, []);
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 2500);
    const unsubscribe = subscribeChanges(refresh);
    return () => {
      clearInterval(timer);
      unsubscribe();
    };
  }, [refresh]);
  useEffect(() => {
    let cancelled = false;
    request(
      "/api/v1/predictions/customers?" +
        qs({ group, page, page_size: 20, search }),
    )
      .then((r) => {
        if (!cancelled) setRows(r);
      })
      .catch((e) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [
    group,
    page,
    search,
    summary?.scored_transactions,
    status?.model_version,
  ]);
  const action = async (path) => {
    if (path.endsWith("/start") && startDisabled) return;
    setBusy(true);
    setError("");
    try {
      await request(path, { method: "POST" });
      await refresh();
      if (path.endsWith("/start")) goSection("fs-batch-progress");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const total = Number(status?.total || 0),
    done = Number(status?.processed || 0),
    pct = total ? Math.min(100, (done / total) * 100) : 0;
  const automatic = Boolean(status?.automatic_running),
    complete = total > 0 && done >= total;
  const startDisabled =
    busy ||
    statusUnavailable ||
    !status ||
    automatic ||
    status.running ||
    Boolean(status.other_model_running) ||
    total === 0 ||
    complete;
  const stateLabel = statusUnavailable
    ? "Checking scoring status…"
    : status?.running
      ? "Manual batch processing…"
      : automatic
        ? status?.automatic_pausing
          ? "Pausing automatic scoring…"
          : "Automatic scoring in progress…"
        : status?.other_model_running
          ? "Another model batch running"
          : total === 0
            ? "No transactions"
            : complete
              ? "Completed"
              : "Idle / paused";
  return (
    <>
      <Heading
        tag="BATCH FRAUD DETECTION"
        title="Customer risk directory"
        description="Analyze stored transactions in the background, then review saved model predictions by customer."
      />
      <Panel
        title="Batch fraud analysis"
        subtitle="Resumable processing; previously scored transactions are skipped"
      >
        <div className="stats three">
          <Stat
            icon={Database}
            label="Transactions scored"
            value={num(summary?.scored_transactions ?? done)}
            detail={
              total
                ? `Of ${num(total)} stored transactions`
                : "Waiting for dataset total"
            }
          />
          <Stat
            icon={ShieldAlert}
            label="Customers with alerts"
            value={num(summary?.flagged_customers)}
            detail="At least one model alert"
            tone="amber"
          />
          <Stat
            icon={ShieldCheck}
            label="Customers without alerts"
            value={num(summary?.no_alert_customers)}
            detail="No recorded alerts; not verified legitimate"
            tone="green"
          />
        </div>
        <div
          id="fs-batch-progress"
          style={{
            marginTop: 18,
            marginBottom: 12,
            background: "var(--fs-surface-raised)",
            height: 12,
            borderRadius: 4,
            overflow: "hidden",
          }}
        >
          <div
            style={{
              width: pct + "%",
              height: "100%",
              background: "#9b9b9b",
              transition: "width .3s",
            }}
          />
        </div>
        <p style={{ color: "var(--fs-muted)", fontSize: 13 }}>
          {pct.toFixed(2)}% of transactions scored · {stateLabel} ·{" "}
          {num(summary?.scored_customers)} unique customers assessed
        </p>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <button
            className="primary"
            disabled={startDisabled}
            onClick={() => action("/api/v1/predictions/batch/start")}
          >
            <BrainCircuit size={16} />{" "}
            {automatic
              ? status?.automatic_pausing
                ? "Pausing…"
                : "Automatic scoring…"
              : complete
                ? "Batch completed"
                : done
                  ? "Start / resume batch"
                  : "Start batch analysis"}
          </button>
          <button
            className="secondary"
            disabled={
              busy ||
              statusUnavailable ||
              Boolean(status?.automatic_pausing) ||
              (!status?.running && !automatic)
            }
            onClick={() => action("/api/v1/predictions/batch/stop")}
          >
            {automatic
              ? "Stop after current transaction"
              : "Stop after current customer"}
          </button>
        </div>
        <ErrorBox message={error || status?.error} />
        <p style={{ fontSize: 12, color: "var(--fs-muted)", marginTop: 12 }}>
          Results are model predictions, not confirmed fraud or proof of
          legitimacy. Keep FastAPI running during processing; stopping the
          server pauses the job.
        </p>
      </Panel>
      <Panel
        title="Customer lists"
        subtitle="Search assessed customers and inspect their prediction history"
      >
        <div
          style={{
            display: "flex",
            gap: 10,
            flexWrap: "wrap",
            marginBottom: 14,
          }}
        >
          {[
            ["flagged", "Flagged"],
            ["no_alert", "No alerts"],
            ["all", "All assessed"],
          ].map(([key, label]) => (
            <button
              key={key}
              className={group === key ? "primary" : "secondary"}
              onClick={() => {
                setGroup(key);
                setPage(1);
              }}
            >
              {label}
            </button>
          ))}
          <input
            style={{ minWidth: 180, flex: 1 }}
            placeholder="Search customer ID"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </div>
        <Table
          headers={[
            "Customer ID",
            "Scored transactions",
            "Flagged transactions",
            "Highest fraud probability",
            "Model status",
            "Action",
          ]}
          rows={(rows?.data || []).map((c) => (
            <tr key={c.customer_id}>
              <td className="mono accent">{c.customer_id}</td>
              <td>{num(c.assessed_transactions)}</td>
              <td>{num(c.flagged_transactions)}</td>
              <td>{percent(c.highest_probability)}</td>
              <td>
                <Status value={c.has_alert ? "Model alert" : "No alert"} />
              </td>
              <td>
                <button
                  className="secondary"
                  onClick={() => openCustomer(c.customer_id)}
                >
                  View customer
                </button>
              </td>
            </tr>
          ))}
        />
        <div className="pager">
          <span>
            {num(rows?.pagination?.total_records)} customers · Page {page} of{" "}
            {num(rows?.pagination?.total_pages || 0)}
          </span>
          <div>
            <button disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              <ChevronLeft size={17} />
            </button>
            <button
              disabled={page >= (rows?.pagination?.total_pages || 1)}
              onClick={() => setPage((p) => p + 1)}
            >
              <ChevronRight size={17} />
            </button>
          </div>
        </div>
      </Panel>
    </>
  );
}

function FraudDetectionWorkspace({
  initialId,
  openInvestigation,
  openCustomer,
}) {
  const [tab, setTab] = useState("single");
  const [visitedTabs, setVisitedTabs] = useState(() => new Set(["single"]));
  useEffect(() => {
    setVisitedTabs((old) => (old.has(tab) ? old : new Set([...old, tab])));
  }, [tab]);
  useEffect(() => {
    if (initialId) setTab("single");
  }, [initialId]);
  return (
    <>
      <div
        style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 18 }}
        role="tablist"
        aria-label="Fraud detection mode"
      >
        <button
          type="button"
          role="tab"
          aria-selected={tab === "single"}
          className={tab === "single" ? "primary" : "secondary"}
          onClick={() => setTab("single")}
        >
          <ShieldAlert size={17} /> Single prediction
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "batch"}
          className={tab === "batch" ? "primary" : "secondary"}
          onClick={() => setTab("batch")}
        >
          <BrainCircuit size={17} /> Batch analysis
        </button>
      </div>
      {visitedTabs.has("single") && (
        <div style={{ display: tab === "single" ? "block" : "none" }}>
          <Predictions
            initialId={initialId}
            openInvestigation={openInvestigation}
          />
        </div>
      )}
      {visitedTabs.has("batch") && (
        <div style={{ display: tab === "batch" ? "block" : "none" }}>
          <BatchAnalysis openCustomer={openCustomer} />
        </div>
      )}
    </>
  );
}

const mg = {
  muted: { color: "var(--fs-muted)", fontSize: 13, lineHeight: 1.65 },
  row: { display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" },
};
function ModelManagement() {
  const [refresh, setRefresh] = useState(0),
    [busy, setBusy] = useState(""),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [pendingModel, setPendingModel] = useState("");
  const [activationReason, setActivationReason] = useState("");
  const [activationError, setActivationError] = useState("");

  const registry = useApi("/api/v1/models", [refresh]);
  useEffect(() => {
    const t = setInterval(() => setRefresh((v) => v + 1), 30000);
    return () => clearInterval(t);
  }, []);
  const [importTick, setImportTick] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setImportTick((v) => v + 1), 4000);
    return () => clearInterval(t);
  }, []);
  const importState = useApi("/api/v1/transactions/import/active", [
    importTick,
  ]);
  const importRunning = Boolean(importState.data?.active);
  const importLabel = String(importState.data?.status || "import").replaceAll(
    "_",
    " ",
  );
  const data = registry.data || {},
    models = data.models || [];
  const openActivation = (version) => {
    setPendingModel(version);
    setActivationReason("");
    setActivationError("");
  };

  const closeActivation = () => {
    if (busy) return;
    setPendingModel("");
    setActivationReason("");
    setActivationError("");
  };

  const activate = async () => {
    const version = pendingModel;
    const reason = activationReason.trim();

    if (!version || busy) return;

    if (importRunning) {
      setActivationError(
        "A transaction import is running. Wait for it to finish before changing the active model.",
      );
      return;
    }

    if (reason.length < 8) {
      setActivationError("Enter a reason of at least 8 characters.");
      return;
    }

    setActivationError("");
    setBusy(version);
    setError("");
    setNotice("");
    try {
      const r = await request(
        "/api/v1/models/" + encodeURIComponent(version) + "/activate",
        { method: "POST", body: { approved: true, reason: reason.trim() } },
      );
      setNotice(
        r.changed
          ? `Active model changed to ${professionalModelName(r.active_version)}. Existing predictions were preserved.`
          : "This model is already active.",
      );
      setPendingModel("");
      setActivationReason("");
      setRefresh((v) => v + 1);
    } catch (e) {
      setActivationError(e.message);
    } finally {
      setBusy("");
    }
  };
  return (
    <>
      {pendingModel && (
        <dialog
          className="fs-activation-dialog"
          aria-labelledby="fs-activation-title"
          ref={(node) => {
            if (node && !node.open) node.showModal();
          }}
          onCancel={(e) => {
            e.preventDefault();
            closeActivation();
          }}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              activate();
            }}
          >
            <div className="fs-activation-header">
              <div className="fs-activation-icon">
                <BrainCircuit size={24} />
              </div>
              <button
                type="button"
                className="fs-activation-close"
                aria-label="Close dialog"
                disabled={Boolean(busy)}
                onClick={closeActivation}
              >
                ?
              </button>
            </div>

            <h2 id="fs-activation-title">Activate model</h2>

            <p className="fs-activation-description">
              Change the model used for future fraud predictions.
            </p>

            <div className="fs-activation-models">
              <div>
                <small>Current active model</small>
                <strong>{professionalModelName(data.active_version)}</strong>
              </div>

              <div className="fs-activation-arrow">?</div>

              <div>
                <small>New active model</small>
                <strong>{professionalModelName(pendingModel)}</strong>
              </div>
            </div>

            <div className="fs-activation-info">
              <ShieldCheck size={21} />
              <div>
                <strong>Existing predictions will be preserved.</strong>
                <p>Only future predictions will use the new model.</p>
              </div>
            </div>

            <label htmlFor="fs-activation-reason">
              Reason for switching model
            </label>

            <textarea
              id="fs-activation-reason"
              rows={3}
              autoFocus
              required
              minLength={8}
              disabled={Boolean(busy)}
              value={activationReason}
              placeholder="Enter the reason for this model change..."
              onChange={(e) => {
                setActivationReason(e.target.value);
                setActivationError("");
              }}
            />

            <div className="fs-activation-counter">
              <span>Minimum 8 characters required</span>
              <span>{activationReason.trim().length} characters</span>
            </div>

            {activationError && (
              <div role="alert" className="fs-activation-error">
                {activationError}
              </div>
            )}

            <div className="fs-activation-actions">
              <button
                type="button"
                className="secondary"
                disabled={Boolean(busy)}
                onClick={closeActivation}
              >
                Cancel
              </button>

              <button
                type="submit"
                className="primary"
                disabled={
                  Boolean(busy) ||
                  activationReason.trim().length < 8 ||
                  importRunning
                }
              >
                {busy ? "Activating..." : "Activate model"}
              </button>
            </div>
          </form>
        </dialog>
      )}

      <Heading
        tag="MODEL GOVERNANCE"
        title="Model management"
        description="Review saved models and choose the active model. Use Model Comparisons to review independent dataset evaluations."
      />
      <ErrorBox message={registry.error || error} />
      {importRunning && (
        <div className="notice">
          <Info size={17} />A transaction import is running ({importLabel}).
          Model activation is disabled until it finishes.
        </div>
      )}
      {notice && (
        <div className="notice">
          <CheckCircle2 size={17} />
          {notice}
        </div>
      )}
      <div className="stats three">
        <Stat
          icon={BrainCircuit}
          label="Active model"
          textValue={true}
          value={professionalModelName(data.active_version)}
          detail="Used for future predictions"
          tone="purple"
        />
        <Stat
          icon={Database}
          label="Available models"
          value={registry.loading ? "…" : num(models.length)}
          detail="Models in the registry"
        />
        <Stat
          icon={ShieldCheck}
          label="Model switching"
          value="Manual"
          detail="Requires employee confirmation"
          tone="green"
        />
      </div>
      <Panel
        title="Model registry"
        subtitle="Select the model used for future predictions"
      >
        <style>{`
.fs-model-registry th:not(:first-child), .fs-model-registry td:not(:first-child), .fs-historical-drift th:not(:first-child), .fs-historical-drift td:not(:first-child) { text-align:center !important; vertical-align:middle; font-variant-numeric:tabular-nums; }
.fs-model-registry th:first-child, .fs-model-registry td:first-child, .fs-historical-drift th:first-child, .fs-historical-drift td:first-child { text-align:left !important; white-space:normal; overflow-wrap:anywhere; }
.fs-model-registry td .status, .fs-historical-drift td .status { display:inline-flex; align-items:center; justify-content:center; box-sizing:border-box; width:100px; min-height:26px; white-space:nowrap; }
.fs-model-registry td button.secondary { display:inline-flex; align-items:center; justify-content:center; box-sizing:border-box; width:100px; min-width:100px; height:36px; padding:0 8px; white-space:nowrap; }
`}</style>
        {registry.loading ? (
          <Loading />
        ) : (
          <Table
            layoutClass="fs-model-registry"
            columnWidths={["36%", "16%", "12%", "18%", "18%"]}
            headers={["Model", "Threshold", "Features", "Status", "Action"]}
            rows={models.map((m) => (
              <tr key={m.version}>
                <td>
                  <strong>{professionalModelName(m.version)}</strong>
                </td>
                <td>
                  {m.threshold === undefined
                    ? "—"
                    : Number(m.threshold).toFixed(5)}
                </td>
                <td>{num(m.feature_count)}</td>
                <td>
                  <Status
                    value={
                      m.active
                        ? "Active"
                        : m.available
                          ? "Available"
                          : "Unavailable"
                    }
                  />
                </td>
                <td>
                  <button
                    className="secondary"
                    type="button"
                    disabled={
                      !m.available || m.active || Boolean(busy) || importRunning
                    }
                    title={
                      importRunning
                        ? "Locked while a transaction import is running"
                        : undefined
                    }
                    onClick={() => openActivation(m.version)}
                  >
                    {busy === m.version
                      ? "Activating…"
                      : m.active
                        ? "Active"
                        : "Activate"}
                  </button>
                </td>
              </tr>
            ))}
          />
        )}
        <p style={{ ...mg.muted, marginBottom: 0 }}>
          Switching updates the active-model pointer without overwriting model
          files. Pause batch scoring before changing models. Only models with
          compatible input features can be activated.
        </p>
      </Panel>
      <div className="notice">
        <Info size={17} /> Dataset drift is separate from model management.
        Drift alone does not measure prediction accuracy. Use Model Comparisons
        to evaluate model performance on labeled data.
      </div>
    </>
  );
}

function professionalModelName(version) {
  const names = {
    original: "XGBoost",
    hist_gradient_boosting: "Histogram Gradient Boosting",
    logistic_regression: "Logistic Regression",
    random_forest: "Random Forest",
  };

  return (
    names[version] ||
    (version
      ? String(version)
          .replaceAll("_", " ")
          .replace(/\b\w/g, (c) => c.toUpperCase())
      : "Unavailable")
  );
}

function ModelComparisons({ openPrediction }) {
  const [refresh, setRefresh] = useState(0),
    [selected, setSelected] = useState(""),
    [chosen, setChosen] = useState([]),
    [sampleSize, setSampleSize] = useState(10000),
    [busy, setBusy] = useState(false),
    [stopping, setStopping] = useState(false),
    [error, setError] = useState(""),
    [focus, setFocus] = useState(""),
    [sortBy, setSortBy] = useState("alerts");
  const registry = useApi("/api/v1/models");
  const dataset = useApi("/api/v1/model-evaluations/dataset-size");
  const masterTotal = Math.max(
    0,
    Number(dataset.data?.total_transactions || 0),
  );
  const sampleMax = Math.max(1, masterTotal);
  const selectedSample =
    masterTotal > 0
      ? Math.min(sampleMax, Math.max(1, Math.round(Number(sampleSize) || 1)))
      : 0;
  const history = useApi("/api/v1/model-evaluations", [refresh]);
  const report = useApi(
    selected
      ? "/api/v1/model-evaluations/" + encodeURIComponent(selected)
      : null,
    [refresh],
  );
  const versions = (registry.data?.models || []).filter((m) => m.available);
  const runs = history.data?.runs || [];
  useEffect(() => {
    if (versions.length)
      setChosen((old) => (old.length ? old : versions.map((m) => m.version)));
  }, [registry.data]);
  useEffect(() => {
    if (!selected && runs.length) setSelected(runs[0].run_id);
  }, [history.data, selected]);
  useEffect(() => {
    const active = runs.some((r) =>
      ["queued", "running", "cancelling"].includes(r.status),
    );
    if (!active) return;
    const t = setInterval(() => setRefresh((n) => n + 1), 2500);
    return () => clearInterval(t);
  }, [runs.map((r) => r.run_id + ":" + r.status).join("|")]);
  const start = async () => {
    if (!chosen.length) {
      setError("Select at least one model.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const r = await request("/api/v1/model-evaluations", {
        method: "POST",
        body: { versions: chosen, sample_size: selectedSample },
      });
      setSelected(r.run_id);
      setRefresh((n) => n + 1);
      goSection("fs-eval-progress");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const stop = async (runId) => {
    if (!runId || stopping) return;
    setStopping(true);
    setError("");
    try {
      await request(
        "/api/v1/model-evaluations/" + encodeURIComponent(runId) + "/cancel",
        { method: "POST" },
      );
      setSelected(runId);
      setRefresh((n) => n + 1);
    } catch (e) {
      setError(e.message);
    } finally {
      setStopping(false);
    }
  };
  const models = report.data?.models || [],
    bands = report.data?.risk_distribution || [],
    disagreements = report.data?.disagreement_sample || [];
  const run = report.data?.run || {},
    total = Number(run.total || 0),
    processed = Number(run.processed || 0),
    status = run.status || "—",
    complete = status === "completed";
  const activeRun = runs.find((r) =>
    ["queued", "running", "cancelling"].includes(r.status),
  );
  const progress = total > 0 ? Math.min(100, (processed / total) * 100) : 0;
  const displayName = (v) =>
    ({
      original: "XGBoost",
      random_forest: "Random Forest",
      logistic_regression: "Logistic Regression",
      hist_gradient_boosting: "Histogram Gradient Boosting",
    })[v] ||
    String(v)
      .replaceAll("_", " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  const palette = {
    original: "#f5f5f5",
    random_forest: "#c9c9c9",
    logistic_regression: "#a0a0a0",
    hist_gradient_boosting: "#777777",
  };
  const color = (v) => palette[v] || "#a4a4a4";
  const fmt = (v) =>
    Number.isFinite(Number(v)) ? Number(v).toLocaleString("en-IN") : "—";
  const pct = (v) =>
    Number.isFinite(Number(v)) ? Number(v).toFixed(2) + "%" : "—";
  const safeModels = models.filter((m) => Number(m.evaluated) > 0);
  const comparable =
    safeModels.length > 1 &&
    safeModels.every(
      (m) => Number(m.evaluated) === Number(safeModels[0].evaluated),
    );
  const ordered = [...safeModels].sort((a, b) =>
    sortBy === "alerts"
      ? Number(b.alert_rate_pct) - Number(a.alert_rate_pct)
      : sortBy === "risk"
        ? Number(b.mean_probability) - Number(a.mean_probability)
        : Number(a.mean_inference_ms) - Number(b.mean_inference_ms),
  );
  const current = safeModels.find((m) => m.version === focus) || safeModels[0];
  const maxAlert = Math.max(
    1,
    ...safeModels.map((m) => Number(m.alert_rate_pct || 0)),
  );
  const maxRisk = Math.max(
    0.01,
    ...safeModels.map((m) => Number(m.mean_probability || 0)),
  );
  const bandLabels = ["0–20%", "20–40%", "40–60%", "60–80%", "80–100%"];
  const bandExplanations = [
    "Very low assigned score",
    "Low to moderate assigned score",
    "Moderate to elevated assigned score",
    "Elevated assigned score",
    "Very high assigned score",
  ];
  const riskRows = bandLabels.map((label, i) => ({
    label,
    description: bandExplanations[i],
    count: Number(
      bands.find(
        (b) =>
          b.version === current?.version &&
          String(b.risk_band ?? "")
            .match(/[0-9]+/g)
            ?.join("-") ===
            String(label)
              .match(/[0-9]+/g)
              ?.join("-"),
      )?.count || 0,
    ),
  }));
  const bandTotal = riskRows.reduce((n, r) => n + r.count, 0);
  const cardStyle = {
    background: "var(--fs-surface-raised)",
    border: "1px solid #3c3c3c",
    borderRadius: 4,
    padding: "17px 18px",
  };
  const labelStyle = {
    fontSize: 12,
    color: "var(--fs-muted)",
    lineHeight: 1.5,
  };
  const explanationStyle = {
    fontSize: 13,
    color: "var(--fs-muted)",
    lineHeight: 1.7,
    margin: "12px 0 0",
  };
  const legend = (v) => (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
      <span
        style={{
          width: 10,
          height: 10,
          flexShrink: 0,
          borderRadius: 3,
          background: color(v),
        }}
      />
      {displayName(v)}
    </span>
  );
  return (
    <>
      <Heading
        tag="MODEL EVALUATION"
        title="Model comparison"
        description="Understand how each model assesses the same transactions. These are risk signals for investigation, not confirmed fraud outcomes."
      />
      <ErrorBox
        message={error || registry.error || history.error || report.error}
      />
      <Panel
        title="Evaluation setup"
        subtitle="Select the models and how many master transactions they should analyze. No operational predictions will change."
      >
        <div className="fs-model-picker">
          {versions.map((m) => {
            const isSelected = chosen.includes(m.version);

            return (
              <button
                key={m.version}
                type="button"
                aria-pressed={isSelected}
                className={
                  "fs-model-option fs-professional-model " +
                  (isSelected ? "is-selected" : "")
                }
                onClick={() =>
                  setChosen((old) =>
                    old.includes(m.version)
                      ? old.filter((x) => x !== m.version)
                      : [...old, m.version],
                  )
                }
              >
                <span className="fs-model-option-copy">
                  <strong>{professionalModelName(m.version)}</strong>
                  <small>{m.active ? "Active model" : "Available model"}</small>
                </span>

                <span className="fs-selection-dot">
                  {isSelected ? "Selected" : "Select"}
                </span>
              </button>
            );
          })}
        </div>

        <div className="fs-sample-box fs-sample-redesign">
          <div className="fs-sample-heading">
            <div>
              <strong>Evaluation dataset</strong>
              <p>
                Choose a sample size. Every selected model receives the same
                transactions.
              </p>
            </div>
            <div className="fs-sample-number">
              <strong>{fmt(selectedSample)}</strong>
              <span>of {fmt(masterTotal)} available</span>
            </div>
          </div>
          <div className="fs-sample-controls">
            <label htmlFor="fs-sample-count">
              Transactions to evaluate
              <input
                id="fs-sample-count"
                type="number"
                min="1"
                max={sampleMax}
                step="1"
                value={
                  masterTotal ? (sampleSize === "" ? "" : selectedSample) : 0
                }
                disabled={!masterTotal}
                onChange={(e) =>
                  setSampleSize(
                    e.target.value === ""
                      ? ""
                      : Math.max(
                          1,
                          Math.min(
                            sampleMax,
                            Math.round(Number(e.target.value) || 1),
                          ),
                        ),
                  )
                }
              />
            </label>
            <div className="fs-sample-coverage">
              <span>Dataset coverage</span>
              <strong>
                {masterTotal
                  ? ((100 * selectedSample) / masterTotal).toFixed(2)
                  : "0.00"}
                %
              </strong>
              <div className="fs-coverage-track">
                <div
                  style={{
                    width: `${masterTotal ? (100 * selectedSample) / masterTotal : 0}%`,
                  }}
                />
              </div>
            </div>
          </div>
          <div className="fs-sample-presets">
            {[1000, 5000, 10000, 25000, 50000, 100000]
              .filter((n) => n <= masterTotal)
              .map((n) => (
                <button
                  key={n}
                  className={
                    selectedSample === n ? "fs-preset selected" : "fs-preset"
                  }
                  onClick={() => setSampleSize(n)}
                  type="button"
                >
                  {fmt(n)}
                </button>
              ))}
            {masterTotal > 0 && (
              <button
                className={
                  selectedSample === masterTotal
                    ? "fs-preset selected"
                    : "fs-preset"
                }
                onClick={() => setSampleSize(masterTotal)}
                type="button"
              >
                Entire dataset
              </button>
            )}
          </div>
          {!masterTotal && (
            <div className="notice">
              <Info size={16} />
              Import transactions to begin model evaluation.
            </div>
          )}
          <p className="fs-sample-hint">
            <Info size={15} /> A random sample is saved at the start of each
            evaluation. Larger samples may take considerable time; start with
            1,000 for a quick comparison.
          </p>
        </div>
        <div className="fs-eval-actions">
          <button
            className="primary"
            type="button"
            disabled={
              busy || !chosen.length || !masterTotal || Boolean(activeRun)
            }
            onClick={start}
          >
            {busy ? (
              <RefreshCw size={16} className="spin" />
            ) : (
              <BrainCircuit size={16} />
            )}{" "}
            {busy
              ? "Starting evaluation…"
              : !masterTotal
                ? "No transactions available"
                : `Evaluate ${fmt(selectedSample)} transactions`}
          </button>
          {activeRun && (
            <button
              className="fs-stop-button"
              type="button"
              disabled={stopping || activeRun.status === "cancelling"}
              onClick={() => stop(activeRun.run_id)}
            >
              <X size={16} />
              {stopping || activeRun.status === "cancelling"
                ? "Stopping…"
                : "Stop evaluation"}
            </button>
          )}
          <span>
            One evaluation at a time · {chosen.length} model
            {chosen.length === 1 ? "" : "s"} selected
          </span>
        </div>
      </Panel>
      <Panel
        title="Evaluation history"
        subtitle="Previous results are saved; you do not need to run the models again."
      >
        {history.loading && !runs.length ? (
          <Loading />
        ) : (
          <div style={{ display: "grid", gap: 8 }}>
            {runs.length === 0 ? (
              <Empty>No evaluations yet. Select models above to begin.</Empty>
            ) : (
              runs.map((r) => (
                <button
                  key={r.run_id}
                  onClick={() => {
                    setSelected(r.run_id);
                    goSection("fs-eval-progress");
                  }}
                  className={
                    "fs-run-item " + (selected === r.run_id ? "selected" : "")
                  }
                >
                  <span style={{ display: "grid", gap: 5 }}>
                    <strong style={{ fontSize: 13 }}>
                      {shortDate(r.created_at)}
                    </strong>
                    <small style={labelStyle}>
                      Run {r.run_id?.slice(0, 12)} · {fmt(r.total)} transactions
                    </small>
                  </span>
                  <span
                    style={{ display: "flex", alignItems: "center", gap: 12 }}
                  >
                    <Status value={r.status} />
                    <span style={{ fontSize: 12, color: "var(--fs-accent)" }}>
                      {selected === r.run_id ? "Viewing" : "View report"}
                    </span>
                  </span>
                </button>
              ))
            )}
          </div>
        )}
      </Panel>
      {selected && (
        <>
          <Panel
            sectionId="fs-eval-progress"
            title="Run progress"
            subtitle="All models are evaluated against the same stored transaction snapshot."
          >
            {report.loading && !report.data ? (
              <Loading />
            ) : (
              <>
                <div className="stats three" style={{ marginBottom: 16 }}>
                  <Stat
                    icon={Database}
                    label="Transactions in snapshot"
                    value={fmt(total)}
                    detail="Total records selected"
                  />
                  <Stat
                    icon={CheckCircle2}
                    label="Transactions processed"
                    value={fmt(processed)}
                    detail={`${pct(progress)} of snapshot`}
                    tone="green"
                  />
                  <Stat
                    icon={Activity}
                    label="Evaluation status"
                    value={status.replaceAll("_", " ")}
                    detail={
                      complete
                        ? "Results finalized"
                        : status === "cancelled"
                          ? "Stopped; partial results retained"
                          : status === "cancelling"
                            ? "Stopping after current transaction"
                            : "Partial results may change"
                    }
                    tone="purple"
                  />
                </div>
                <div
                  role="progressbar"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={progress}
                  style={{
                    height: 13,
                    background: "var(--fs-surface-raised)",
                    borderRadius: 4,
                    overflow: "hidden",
                  }}
                >
                  <div
                    style={{
                      width: `${progress}%`,
                      height: "100%",
                      background: "#9e9e9e",
                      borderRadius: 4,
                      transition: "width .35s",
                    }}
                  />
                </div>
                <p style={explanationStyle}>
                  {complete
                    ? "Evaluation complete. All charts below represent the finished run."
                    : status === "cancelled"
                      ? "Evaluation stopped. Completed transaction results remain available as a partial report."
                      : status === "cancelling"
                        ? "Stop requested. Waiting for the worker to finish its current transaction."
                        : `Evaluation is ${pct(progress)} complete. The results below reflect only processed transactions and are NOT final. Updates happen automatically while running.`}
                </p>
                {run.error && <ErrorBox message={run.error} />}
              </>
            )}
          </Panel>
          {safeModels.length > 0 && (
            <>
              <Panel
                title="Comparison summary"
                subtitle="All comparisons below describe model behavior, not proven fraud detection accuracy."
              >
                {!comparable && (
                  <div className="notice" style={{ marginBottom: 16 }}>
                    <Info size={17} /> Models have evaluated different numbers
                    of transactions so far. Compare alert percentages cautiously
                    until their evaluated counts match.
                  </div>
                )}
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit,minmax(190px,1fr))",
                    gap: 12,
                  }}
                >
                  <div style={cardStyle}>
                    <small style={labelStyle}>Highest alert rate</small>
                    <strong
                      style={{
                        display: "block",
                        fontSize: 19,
                        margin: "10px 0 5px",
                      }}
                    >
                      {displayName(
                        [...safeModels].sort(
                          (a, b) =>
                            Number(b.alert_rate_pct) - Number(a.alert_rate_pct),
                        )[0].version,
                      )}
                    </strong>
                    <span
                      style={{
                        fontSize: 24,
                        color: "var(--fs-text)",
                        fontWeight: 750,
                      }}
                    >
                      {pct(
                        Math.max(
                          ...safeModels.map((m) =>
                            Number(m.alert_rate_pct || 0),
                          ),
                        ),
                      )}
                    </span>
                    <p style={labelStyle}>
                      Flags the largest share for employee review; not
                      necessarily the most accurate.
                    </p>
                  </div>
                  <div style={cardStyle}>
                    <small style={labelStyle}>Lowest alert rate</small>
                    <strong
                      style={{
                        display: "block",
                        fontSize: 19,
                        margin: "10px 0 5px",
                      }}
                    >
                      {displayName(
                        [...safeModels].sort(
                          (a, b) =>
                            Number(a.alert_rate_pct) - Number(b.alert_rate_pct),
                        )[0].version,
                      )}
                    </strong>
                    <span
                      style={{
                        fontSize: 24,
                        color: "var(--fs-text)",
                        fontWeight: 750,
                      }}
                    >
                      {pct(
                        Math.min(
                          ...safeModels.map((m) =>
                            Number(m.alert_rate_pct || 0),
                          ),
                        ),
                      )}
                    </span>
                    <p style={labelStyle}>
                      Creates the smallest review workload; may also miss cases.
                    </p>
                  </div>
                  <div style={cardStyle}>
                    <small style={labelStyle}>Fastest average inference</small>
                    <strong
                      style={{
                        display: "block",
                        fontSize: 19,
                        margin: "10px 0 5px",
                      }}
                    >
                      {displayName(
                        [...safeModels].sort(
                          (a, b) =>
                            Number(a.mean_inference_ms) -
                            Number(b.mean_inference_ms),
                        )[0].version,
                      )}
                    </strong>
                    <span
                      style={{
                        fontSize: 24,
                        color: "var(--fs-text)",
                        fontWeight: 750,
                      }}
                    >
                      {Number(
                        Math.min(
                          ...safeModels.map((m) =>
                            Number(m.mean_inference_ms || 0),
                          ),
                        ),
                      ).toFixed(1)}{" "}
                      ms
                    </span>
                    <p style={labelStyle}>
                      Model prediction time only; excludes database and feature
                      preparation.
                    </p>
                  </div>
                </div>
                <p style={explanationStyle}>
                  <Info
                    size={15}
                    style={{
                      display: "inline",
                      verticalAlign: "middle",
                      marginRight: 7,
                    }}
                  />
                  An employee should choose a model based on acceptable
                  investigation workload, speed, and separately validated
                  detection quality—not alert counts alone.
                </p>
              </Panel>
              <Panel
                title="Alert rates"
                subtitle="How many of every 100 evaluated transactions would each model flag?"
                action={
                  <select
                    className="small-select"
                    value={sortBy}
                    onChange={(e) => setSortBy(e.target.value)}
                  >
                    <option value="alerts">Sort: Most alerts</option>
                    <option value="risk">Sort: Highest average score</option>
                    <option value="speed">Sort: Fastest inference</option>
                  </select>
                }
              >
                <div style={{ display: "grid", gap: 19, padding: "8px 0" }}>
                  {ordered.map((m) => (
                    <div key={m.version} style={{ display: "grid", gap: 7 }}>
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          gap: 12,
                          flexWrap: "wrap",
                        }}
                      >
                        <strong style={{ fontSize: 13 }}>
                          {legend(m.version)}
                        </strong>
                        <span style={{ fontWeight: 750, fontSize: 14 }}>
                          {pct(m.alert_rate_pct)}{" "}
                          <span
                            style={{
                              fontWeight: 400,
                              color: "var(--fs-muted)",
                              fontSize: 12,
                            }}
                          >
                            · {fmt(m.alerts)} of {fmt(m.evaluated)} flagged
                          </span>
                        </span>
                      </div>
                      <div
                        style={{
                          height: 19,
                          background: "var(--fs-surface-raised)",
                          borderRadius: 4,
                          overflow: "hidden",
                        }}
                      >
                        <div
                          style={{
                            width: `${Math.min(100, (Number(m.alert_rate_pct || 0) / maxAlert) * 100)}%`,
                            height: "100%",
                            background: color(m.version),
                            borderRadius: 4,
                          }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
                <p style={explanationStyle}>
                  <strong>How to read:</strong> Longer bars mean more alerts{" "}
                  <em>relative to the model with the most alerts</em>. Use the
                  percentages for direct comparison. A higher alert rate means
                  more transactions to investigate, not better fraud detection.
                </p>
              </Panel>
              <Panel
                title="Average risk score"
                subtitle="Average probability assigned by each model across its evaluated transactions."
              >
                <div style={{ display: "grid", gap: 18, padding: "8px 0" }}>
                  {ordered.map((m) => (
                    <div key={m.version} style={{ display: "grid", gap: 7 }}>
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          gap: 12,
                        }}
                      >
                        <strong style={{ fontSize: 13 }}>
                          {legend(m.version)}
                        </strong>
                        <strong>
                          {pct(Number(m.mean_probability || 0) * 100)}
                        </strong>
                      </div>
                      <div
                        style={{
                          height: 18,
                          background: "var(--fs-surface-raised)",
                          borderRadius: 4,
                          overflow: "hidden",
                        }}
                      >
                        <div
                          style={{
                            width: `${Math.min(100, (Number(m.mean_probability || 0) / maxRisk) * 100)}%`,
                            height: "100%",
                            background: color(m.version),
                            borderRadius: 4,
                          }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
                <p style={explanationStyle}>
                  <strong>Important:</strong> These are averages of
                  model-assigned probabilities, not observed fraud percentages.
                  Different models may have differently calibrated
                  probabilities, so a higher average does not prove greater
                  real-world risk.
                </p>
              </Panel>
              <Panel
                sectionId="fs-risk-distribution"
                title="Risk distribution"
                subtitle="Select a model to see where its transaction scores fall. This is easier to read than overlapping bars."
              >
                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    gap: 8,
                    marginBottom: 20,
                  }}
                >
                  {safeModels.map((m) => (
                    <button
                      key={m.version}
                      type="button"
                      className={
                        current?.version === m.version ? "primary" : "secondary"
                      }
                      onClick={() => setFocus(m.version)}
                    >
                      {displayName(m.version)}
                    </button>
                  ))}
                </div>
                {current && (
                  <>
                    <div style={{ display: "grid", gap: 14 }}>
                      {riskRows.map((r, i) => (
                        <div
                          key={r.label}
                          style={{
                            display: "grid",
                            gridTemplateColumns:
                              "minmax(92px,135px) minmax(0,1fr) minmax(95px,140px)",
                            alignItems: "center",
                            gap: 12,
                          }}
                        >
                          <div>
                            <strong style={{ fontSize: 13 }}>{r.label}</strong>
                            <div
                              style={{ fontSize: 11, color: "var(--fs-muted)" }}
                            >
                              {r.description}
                            </div>
                          </div>
                          <div
                            style={{
                              height: 21,
                              background: "var(--fs-surface-raised)",
                              borderRadius: 4,
                              overflow: "hidden",
                            }}
                          >
                            <div
                              key={current.version + r.label}
                              style={{
                                height: "100%",
                                width: `${bandTotal ? (100 * r.count) / bandTotal : 0}%`,
                                backgroundColor: color(current.version),
                                borderRadius: 999,
                                animation: "monoGrow .8s ease both",
                                transformOrigin: "left",
                              }}
                            />
                          </div>
                          <div style={{ textAlign: "right" }}>
                            <strong style={{ fontSize: 13 }}>
                              {fmt(r.count)}
                            </strong>
                            <div
                              style={{ fontSize: 11, color: "var(--fs-muted)" }}
                            >
                              {pct(bandTotal ? (100 * r.count) / bandTotal : 0)}{" "}
                              of evaluated
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                    <p style={explanationStyle}>
                      <strong>How to read:</strong> Each row shows the share of{" "}
                      {displayName(current.version)}'s evaluated transactions
                      assigned to that score range. The bars show percentage of
                      this model's evaluated transactions, not fraud prevalence.
                      An alert also depends on the model's saved threshold.
                    </p>
                  </>
                )}
              </Panel>
              <Panel
                title="Model metrics"
                subtitle="Exact numbers for employees and analysts. Select a row's model name to explore its score distribution."
              >
                <Table
                  headers={[
                    "Model",
                    "Transactions evaluated",
                    "Flagged for review",
                    "Alert rate",
                    "Average score",
                    "Average inference",
                  ]}
                  rows={ordered.map((m) => (
                    <tr key={m.version}>
                      <td>
                        <button
                          className="inline-link"
                          style={{ fontWeight: 700, textAlign: "left" }}
                          onClick={() => {
                            setFocus(m.version);
                            goSection("fs-risk-distribution");
                          }}
                        >
                          {displayName(m.version)}
                        </button>
                      </td>
                      <td>{fmt(m.evaluated)}</td>
                      <td>{fmt(m.alerts)}</td>
                      <td>
                        <strong>{pct(m.alert_rate_pct)}</strong>
                      </td>
                      <td>{pct(Number(m.mean_probability || 0) * 100)}</td>
                      <td>{Number(m.mean_inference_ms || 0).toFixed(1)} ms</td>
                    </tr>
                  ))}
                />
                <p style={explanationStyle}>
                  Inference time measures only the model's prediction call, not
                  the complete time needed to retrieve and prepare a
                  transaction. Do not use it as total throughput.
                </p>
              </Panel>
              <Panel
                title="Prediction disagreements"
                subtitle="Transactions where models made different alert decisions. The API returns up to 100 examples."
              >
                <Table
                  headers={[
                    "Transaction ID",
                    "Lowest assigned score",
                    "Highest assigned score",
                    "Next step",
                  ]}
                  rows={disagreements.map((d) => (
                    <tr key={d.transaction_id}>
                      <td className="mono accent">{d.transaction_id}</td>
                      <td>{percent(d.min_probability)}</td>
                      <td>{percent(d.max_probability)}</td>
                      <td>
                        <button
                          className="secondary"
                          onClick={() => openPrediction(d.transaction_id)}
                        >
                          <Search size={15} /> Inspect transaction
                        </button>
                      </td>
                    </tr>
                  ))}
                  empty={
                    complete
                      ? "No alert disagreements in the returned sample."
                      : "No disagreements returned yet; evaluation is still running."
                  }
                />
                <p style={explanationStyle}>
                  <strong>Why inspect?</strong> A disagreement is a useful
                  review candidate, not proof that either model is wrong.
                  “Inspect transaction” opens the operational fraud-detection
                  page, which uses the active model—not a side-by-side breakdown
                  for this transaction.
                </p>
              </Panel>
            </>
          )}
        </>
      )}
      <div className="notice">
        <Info size={17} /> No verified fraud labels are stored in the master
        transactions. This page cannot determine which model has the highest
        accuracy, precision, recall, or F1 score. Results from incomplete runs
        are provisional.
      </div>
    </>
  );
}

function ImmersiveControls() {
  const [light, setLight] = useState(false);

  const toggleTheme = () => {
    const next = !light;
    setLight(next);
    document.documentElement.dataset.inverted = next ? "true" : "false";
  };

  return (
    <div className="fs-immersive-controls">
      <button
        type="button"
        onClick={toggleTheme}
        title={light ? "Switch to dark mode" : "Switch to light mode"}
        aria-label={light ? "Switch to dark mode" : "Switch to light mode"}
      >
        {light ? <Moon size={18} /> : <Sun size={18} />}
      </button>
    </div>
  );
}

export default function App() {
  const [intro, setIntro] = useState(true);
  const [transition, setTransition] = useState(false);
  useEffect(() => {
    document.documentElement.dataset.theme = "dark";
  }, []);
  useEffect(() => {
    if (!transition) return;
    const t = setTimeout(() => setTransition(false), 320);
    return () => clearTimeout(t);
  }, [transition]);
  const [active, setActive] = useState("overview");
  const [visited, setVisited] = useState(() => new Set(["overview"]));
  useEffect(() => {
    setVisited((old) => (old.has(active) ? old : new Set([...old, active])));
  }, [active]);
  const [sidebar, setSidebar] = useState(false);
  const [compact, setCompact] = useState(false);
  const [initialTx, setInitialTx] = useState("");
  const [initialCustomer, setInitialCustomer] = useState("");
  const [initialCaseTx, setInitialCaseTx] = useState("");
  const health = useApi("/health");
  const navigate = (p) => {
    if (p !== active) {
      setTransition(true);
      setActive(p);
    }
    setSidebar(false);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const openPrediction = (id) => {
    setInitialTx(id);
    navigate("predictions");
  };
  const openCustomer = (id) => {
    setInitialCustomer(id);
    navigate("customers");
  };
  const openInvestigation = (id) => {
    setInitialCaseTx(id);
    navigate("cases");
  };
  const activeLabel = menu.find((m) => m[0] === active)?.[1];
  return (
    <MotionContext.Provider value={{ active, intro }}>
      <div
        className="mono-shell"
        data-startup-morph={intro ? "true" : undefined}
      >
        <aside className="mono-sidebar">
          <button className="mono-brand" onClick={() => navigate("overview")}>
            <ShieldLogo />
            <span>FraudShield</span>
          </button>
          <nav aria-label="Main navigation">
            {[
              [
                "Workspace",
                ["overview", "transactions", "import", "customers"],
              ],
              [
                "Intelligence",
                ["predictions", "analytics", "cases", "assistant"],
              ],
              ["Platform", ["monitoring", "models", "comparisons"]],
            ].map(([group, keys]) => (
              <div className="mono-group" key={group}>
                <small>{group}</small>
                {menu
                  .filter((m) => keys.includes(m[0]))
                  .map(([key, label, Icon]) => (
                    <button
                      key={key}
                      aria-current={active === key ? "page" : undefined}
                      className={active === key ? "selected" : ""}
                      onClick={() => navigate(key)}
                    >
                      <Icon size={18} />
                      <span>{label}</span>
                    </button>
                  ))}
              </div>
            ))}
          </nav>
          <div className="mono-health">
            <span className="dot" />
            {health.data?.status === "ok"
              ? "API connected"
              : health.loading
                ? "Connecting"
                : "API offline"}
          </div>
        </aside>
        <main className={"content mono-content page-" + active}>
          <div className="fs-immersive-header">
            <div className="mono-page-label">{activeLabel}</div>
            <ImmersiveControls />
          </div>
          {transition && (
            <div
              className="mono-page-loader"
              role="status"
              aria-label="Loading section"
            >
              <Loading />
            </div>
          )}
          {visited.has("overview") && (
            <div style={{ display: active === "overview" ? "block" : "none" }}>
              <Overview navigate={navigate} />
            </div>
          )}
          {visited.has("transactions") && (
            <div
              style={{ display: active === "transactions" ? "block" : "none" }}
            >
              <Transactions
                openPrediction={openPrediction}
                openCustomer={openCustomer}
              />
            </div>
          )}
          {visited.has("import") && (
            <div style={{ display: active === "import" ? "block" : "none" }}>
              <ImportTransactions />
            </div>
          )}
          {visited.has("predictions") && (
            <div
              style={{ display: active === "predictions" ? "block" : "none" }}
            >
              <FraudDetectionWorkspace
                initialId={initialTx}
                openInvestigation={openInvestigation}
                openCustomer={openCustomer}
              />
            </div>
          )}
          {visited.has("customers") && (
            <div style={{ display: active === "customers" ? "block" : "none" }}>
              <Customers initialId={initialCustomer} />
            </div>
          )}
          {visited.has("analytics") && (
            <div style={{ display: active === "analytics" ? "block" : "none" }}>
              <Analytics />
            </div>
          )}
          {visited.has("cases") && (
            <div style={{ display: active === "cases" ? "block" : "none" }}>
              <Cases initialTx={initialCaseTx} />
            </div>
          )}
          {visited.has("assistant") && (
            <div style={{ display: active === "assistant" ? "block" : "none" }}>
              <Assistant />
            </div>
          )}
          {visited.has("monitoring") && (
            <div
              style={{ display: active === "monitoring" ? "block" : "none" }}
            >
              <Monitoring />
            </div>
          )}
          {visited.has("models") && (
            <div style={{ display: active === "models" ? "block" : "none" }}>
              <ModelManagement />
            </div>
          )}
          {visited.has("comparisons") && (
            <div
              style={{ display: active === "comparisons" ? "block" : "none" }}
            >
              <ModelComparisons openPrediction={openPrediction} />
            </div>
          )}
        </main>
        {intro && <Startup onComplete={() => setIntro(false)} />}
      </div>
    </MotionContext.Provider>
  );
}

function ShieldLogo() {
  return (
    <svg viewBox="0 0 110 120" fill="none" aria-hidden="true">
      <path
        className="shield-outline"
        d="M55 9 C67 17 83 23 96 26 Q99 27 99 32 V55 C99 81 82 99 58 111 Q55 113 52 111 C28 99 11 81 11 55 V32 Q11 27 15 26 C29 23 43 17 55 9Z"
        stroke="currentColor"
        strokeWidth="9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        className="shield-check"
        d="M33 59 L48 74 L77 43"
        stroke="currentColor"
        strokeWidth="10"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
function Startup({ onComplete }) {
  const root = useRef(null),
    done = useRef(onComplete);
  done.current = onComplete;
  useEffect(() => {
    const overlay = root.current,
      shell = overlay?.closest(".mono-shell");
    if (!overlay || !shell) {
      done.current();
      return;
    }
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (reduced.matches) {
      done.current();
      return;
    }
    let animations = [],
      finished = false,
      finishTimer;
    const finish = () => {
      if (finished) return;
      finished = true;
      done.current();
    };
    const begin = () => {
      const shield = overlay.querySelector("svg"),
        word = overlay.querySelector(".mono-word");
      const targetShield = shell.querySelector(".mono-brand svg"),
        targetWord = shell.querySelector(".page-overview .v2-hero h1");
      const sidebar = shell.querySelector(".mono-sidebar"),
        main = shell.querySelector(".mono-content");
      const targets = [shield, word, targetShield, targetWord, sidebar, main];
      if (targets.some((el) => !el) || typeof overlay.animate !== "function") {
        finish();
        return;
      }
      const options = {
        duration: 1400,
        easing: "cubic-bezier(.65,0,.2,1)",
        fill: "forwards",
      };
      const move = (source, target) => {
        const s = source.getBoundingClientRect(),
          t = target.getBoundingClientRect();
        if (!s.width || !s.height || !t.width || !t.height) return;
        const scale = t.height / s.height;
        const dx = t.left - s.left,
          dy = t.top - s.top;
        animations.push(
          source.animate(
            [
              { transform: "translate(0,0) scale(1)" },
              { transform: `translate(${dx}px,${dy}px) scale(${scale})` },
            ],
            options,
          ),
        );
      };
      try {
        move(shield, targetShield);
        move(word, targetWord);
        animations.push(
          overlay.animate(
            [{ backgroundColor: "#000" }, { backgroundColor: "rgba(0,0,0,0)" }],
            options,
          ),
        );
        for (const el of [sidebar, main])
          animations.push(
            el.animate(
              [
                { opacity: 0, filter: "blur(12px)" },
                { opacity: 1, filter: "blur(0px)" },
              ],
              options,
            ),
          );
        const fade = { duration: 1400, fill: "forwards", easing: "linear" };
        for (const el of [shield, word])
          animations.push(
            el.animate(
              [
                { opacity: 1, offset: 0 },
                { opacity: 1, offset: 0.88 },
                { opacity: 0, offset: 1 },
              ],
              fade,
            ),
          );
        for (const el of [targetShield, targetWord])
          animations.push(
            el.animate(
              [
                { opacity: 0, offset: 0 },
                { opacity: 0, offset: 0.88 },
                { opacity: 1, offset: 1 },
              ],
              fade,
            ),
          );
        finishTimer = setTimeout(finish, 1400);
      } catch {
        finish();
      }
    };
    const timer = setTimeout(begin, 2550);
    const fallback = setTimeout(finish, 4300);
    return () => {
      clearTimeout(timer);
      clearTimeout(fallback);
      clearTimeout(finishTimer);
      animations.forEach((animation) => animation.cancel());
    };
  }, []);
  return (
    <div
      ref={root}
      className="mono-startup fs-startup-morph"
      role="status"
      aria-label="Starting FraudShield"
    >
      <ShieldLogo />
      <div className="mono-word">
        {[..."FraudShield"].map((c, i) => (
          <span key={i} style={{ animationDelay: `${1.25 + i * 0.065}s` }}>
            {c}
          </span>
        ))}
      </div>
    </div>
  );
}

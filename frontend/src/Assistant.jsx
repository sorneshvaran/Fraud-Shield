import React, { useEffect, useRef, useState } from "react";
import {
  Sparkles,
  Send,
  Copy,
  Check,
  Database,
  ShieldAlert,
  Trash2,
  Lock,
} from "lucide-react";
import { request } from "./api";
import Markdown from "./Markdown";

const SUGGESTIONS = [
  "Which merchant categories have the highest average transaction amount, and how many transactions does each have?",
  "How many transactions were flagged by the current model, and what are the top merchant categories among them?",
  "Which customers have the most flagged transactions? Show the top 10 with their alert rates.",
  "Compare average transaction amount and failure rate by payment status.",
];

const SESSION_KEY = "fraudshield_assistant_session";
const assistantSession = () => {
  try {
    let id = localStorage.getItem(SESSION_KEY);
    if (!id || !/^[A-Za-z0-9_-]{1,64}$/.test(id)) {
      id = (
        crypto.randomUUID?.() ||
        `${Date.now()}-${Math.random().toString(36).slice(2)}`
      )
        .replace(/[^A-Za-z0-9_-]/g, "")
        .slice(0, 64);
      localStorage.setItem(SESSION_KEY, id);
    }
    return id;
  } catch {
    return "default";
  }
};

const money = (value) => {
  const number = Number(value);
  return Number.isFinite(number)
    ? "₹" + number.toLocaleString("en-IN", { maximumFractionDigits: 0 })
    : "—";
};

const percent = (value) => {
  const number = Number(value);
  return Number.isFinite(number) ? (number * 100).toFixed(2) + "%" : "—";
};

const when = (value) => {
  const raw = String(value || "");
  const date = new Date(raw.includes("T") ? raw : raw.replace(" ", "T") + "Z");
  if (!Number.isFinite(date.getTime())) return raw || "—";
  return (
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "UTC",
      day: "2-digit",
      month: "short",
      year: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(date) + " UTC"
  );
};

function Message({ message }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {}
  };
  return (
    <div className={"fs-msg " + message.role}>
      <span className="fs-msg-avatar" aria-hidden="true">
        {message.role === "user" ? "You" : <Sparkles size={16} />}
      </span>
      <div className="fs-msg-body">
        <div className="fs-msg-role">
          {message.role === "user" ? "You" : "FraudShield assistant"}
          {message.role === "assistant" && (
            <button
              type="button"
              className="fs-msg-copy"
              onClick={copy}
              title={copied ? "Copied" : "Copy answer"}
              aria-label="Copy answer"
            >
              {copied ? <Check size={13} /> : <Copy size={13} />}
            </button>
          )}
        </div>
        {message.role === "user" ? (
          <p className="fs-msg-text">{message.content}</p>
        ) : (
          <Markdown text={message.content} />
        )}
      </div>
    </div>
  );
}

export default function Assistant() {
  const [status, setStatus] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [transactionId, setTransactionId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [flagged, setFlagged] = useState(null);
  const [flaggedError, setFlaggedError] = useState("");
  const threadRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    request("/api/v1/assistant/status")
      .then((data) => {
        if (!cancelled) setStatus(data);
      })
      .catch((exc) => {
        if (!cancelled) setError(exc.message);
      });
    request("/api/v1/assistant/flagged")
      .then((data) => {
        if (!cancelled) setFlagged(data);
      })
      .catch((exc) => {
        if (!cancelled) setFlaggedError(exc.message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const node = threadRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messages, busy]);

  const append = (role, content) => {
    setMessages((old) => [...old, { role, content }]);
  };

  const ask = async (text) => {
    const question = (text ?? input).trim();
    if (!question || busy) return;
    setBusy(true);
    setError("");
    setInput("");
    const history = messages
      .slice(-20)
      .map((message) => ({ role: message.role, content: message.content }));
    append("user", question);
    try {
      const data = await request("/api/v1/assistant/chat", {
        method: "POST",
        body: { message: question, history, session_id: assistantSession() },
      });
      append("assistant", data.answer);
    } catch (exc) {
      setError(exc.message);
      append(
        "assistant",
        `## Request failed\n\n${exc.message}\n\n_The assistant can only read data; nothing was changed._`,
      );
    } finally {
      setBusy(false);
    }
  };

  const explain = async (requestedId) => {
    const id = String(requestedId || transactionId).trim();
    if (!id || busy) return;
    setTransactionId(id);
    setBusy(true);
    setError("");
    append("user", `Explain why transaction \`${id}\` was flagged as fraud.`);
    document
      .querySelector(".fs-assistant-chat")
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
    try {
      const data = await request(
        "/api/v1/assistant/explain/" + encodeURIComponent(id),
      );
      append("assistant", data.markdown);
    } catch (exc) {
      setError(exc.message);
    } finally {
      setBusy(false);
    }
  };

  const clearThread = async () => {
    setMessages([]);
    setError("");
    try {
      await request(
        "/api/v1/assistant/memory/" + encodeURIComponent(assistantSession()),
        { method: "DELETE" },
      );
    } catch {}
  };

  const onKeyDown = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      ask();
    }
  };

  const configured = Boolean(status?.configured);

  return (
    <>
      <div className="intro">
        <div>
          <span className="eyebrow">READ-ONLY INTELLIGENCE</span>
          <h1>AI fraud assistant</h1>
          <p>
            Explain flagged transactions and ask questions about the stored
            transaction data.
          </p>
        </div>
      </div>

      <div className="fs-assistant-status">
        <span
          className={"fs-assistant-badge " + (configured ? "good" : "warn")}
        >
          <Sparkles size={13} />{" "}
          {configured ? `AI: ${status.model}` : "AI provider not configured"}
        </span>
        <span className="fs-assistant-badge info">
          <Lock size={13} /> Read-only database access
        </span>
        <span className="fs-assistant-badge">
          <Database size={13} /> {status?.provider_host || "local models"}
        </span>
        <span className="fs-assistant-hint">
          {configured
            ? "Questions are sent to the configured provider. Results are always model signals, not confirmed fraud."
            : "Transaction explanations work offline. Add GROQ_API_KEY to .env for free-form questions."}
        </span>
      </div>

      {error && (
        <div className="error" role="alert">
          <ShieldAlert size={17} />
          <span>{error}</span>
        </div>
      )}

      <section className="panel">
        <div className="panel-head">
          <div>
            <h3>Explain a transaction</h3>
            <p>
              Four saved models, SHAP drivers and customer context — no AI key
              required.
            </p>
          </div>
        </div>
        <form
          className="fs-assistant-explain"
          onSubmit={(event) => {
            event.preventDefault();
            explain();
          }}
        >
          <input
            value={transactionId}
            onChange={(event) => setTransactionId(event.target.value)}
            placeholder="Enter an exact transaction ID"
            aria-label="Transaction ID"
          />
          <button
            className="primary"
            type="submit"
            disabled={busy || !transactionId.trim()}
          >
            <ShieldAlert size={16} />{" "}
            {busy ? "Analyzing…" : "Explain transaction"}
          </button>
        </form>
      </section>

      <section className="panel fs-assistant-flagged">
        <div className="panel-head">
          <div>
            <h3>Flagged transactions</h3>
            <p>
              {flagged
                ? `${flagged.count} transaction${flagged.count === 1 ? "" : "s"} with a saved model alert${flagged.truncated ? ` of ${flagged.total}` : ""}, highest probability first. Select one to have the assistant explain why it was flagged.`
                : "Loading saved model alerts…"}
            </p>
          </div>
          {flagged && (
            <span className="pill">
              Active model:{" "}
              {String(flagged.active_model_version || "—").replace(/_/g, " ")}
            </span>
          )}
        </div>

        {flaggedError && (
          <div className="error" role="alert">
            <ShieldAlert size={17} />
            <span>{flaggedError}</span>
          </div>
        )}

        {flagged && flagged.count === 0 && (
          <div className="empty">
            <ShieldAlert size={18} />
            <p>
              No saved model alerts yet. Score a transaction in Fraud detection,
              or import a batch, to see flagged transactions here.
            </p>
          </div>
        )}

        {flagged && flagged.count > 0 && (
          <div className="fs-flagged-list">
            {flagged.transactions.map((tx) => (
              <button
                key={tx.transaction_id}
                type="button"
                className={
                  "fs-flagged-row" +
                  (tx.transaction_id === transactionId.trim()
                    ? " is-active"
                    : "")
                }
                onClick={() => explain(tx.transaction_id)}
                disabled={busy}
                aria-label={"Explain why " + tx.transaction_id + " was flagged"}
              >
                <span className="fs-flagged-main">
                  <strong className="mono">{tx.transaction_id}</strong>
                  <small>
                    {tx.customer_id || "—"} · {when(tx.timestamp)} ·{" "}
                    {tx.merchant_category || "—"}
                  </small>
                </span>
                <span className="fs-flagged-meta">
                  <span className="amount">{money(tx.amount)}</span>
                  <span className="fs-flagged-score">
                    <span className="fs-flagged-prob">
                      {percent(tx.max_probability)}
                    </span>
                    <small>
                      threshold {percent(tx.threshold)} · {tx.models_alerting}{" "}
                      model{tx.models_alerting === 1 ? "" : "s"}
                    </small>
                  </span>
                </span>
              </button>
            ))}
          </div>
        )}
      </section>

      <section className="panel fs-assistant-chat">
        <div className="panel-head">
          <div>
            <h3>Ask about the transactions</h3>
            <p>
              The assistant queries SQLite directly and answers in Markdown.
            </p>
          </div>
          {messages.length > 0 && (
            <button type="button" className="secondary" onClick={clearThread}>
              <Trash2 size={14} /> Clear
            </button>
          )}
        </div>

        <div className="fs-chat" ref={threadRef} aria-live="polite">
          {messages.length === 0 && (
            <div className="fs-chat-empty">
              <Sparkles size={26} />
              <strong>Ask anything about the transaction data</strong>
              <p>
                Every answer comes from read-only SQLite queries or the saved
                models.
                {configured
                  ? ""
                  : " Free-form questions need an API key in .env; transaction explanations do not."}
              </p>
              <div className="fs-chips">
                {SUGGESTIONS.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    className="fs-chip"
                    onClick={() => ask(suggestion)}
                    disabled={busy}
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((message, index) => (
            <Message key={index} message={message} />
          ))}
          {busy && (
            <div className="fs-msg assistant">
              <span className="fs-msg-avatar" aria-hidden="true">
                <Sparkles size={16} />
              </span>
              <div className="fs-msg-body">
                <div className="fs-msg-role">FraudShield assistant</div>
                <div className="fs-thinking">
                  <i />
                  <i />
                  <i />
                  <span>Reading data…</span>
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="fs-composer">
          <div className="fs-composer-row">
            <textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={onKeyDown}
              placeholder="e.g. Show the 10 customers with the highest fraud probability and the transactions behind it."
              rows={3}
              aria-label="Question for the assistant"
            />
            <button
              className="primary"
              type="button"
              onClick={() => ask()}
              disabled={busy || !input.trim()}
            >
              <Send size={16} /> Send
            </button>
          </div>
          <small className="fs-composer-hint">
            Enter to send · Shift+Enter for a new line. Memory keeps the last 20
            turns in SQLite; the assistant cannot modify, import or export data.
          </small>
        </div>
      </section>

      <div className="notice">
        <ShieldAlert size={17} />
        Model alerts and SHAP values describe model behaviour, not proven fraud.
        Answers may be incomplete or wrong; verify against the ledger and case
        records before acting.
      </div>
    </>
  );
}

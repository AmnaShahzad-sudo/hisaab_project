import React, { useEffect, useRef, useState } from "react";

export const SUGGESTIONS = [
  "What are my total sales?",
  "Which product sold the most?",
  "Which product made the most money?",
  "Which customer bought the most?",
  "What is the average price?",
  "When will my sales increase?",
];

// Messages + input box. Used inside the floating window and the full page.
function ChatPanel({ chat, autoFocus, large }) {
  const { messages, waiting, elapsed, ask } = chat;
  const [input, setInput] = useState("");
  const listRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, waiting]);

  useEffect(() => {
    if (autoFocus && inputRef.current) inputRef.current.focus();
  }, [autoFocus]);

  const send = (text) => {
    if (!text.trim() || waiting) return;
    ask(text);
    setInput("");
  };

  return (
    <div className={`chat-panel ${large ? "large" : ""}`}>
      <div className="chat-messages" ref={listRef}>
        {messages.length === 0 && (
          <div className="chat-empty">
            <div className="chat-empty-icon">
              <i className="ti ti-sparkles" aria-hidden="true" />
            </div>
            <p className="chat-empty-title">Ask about your sales</p>
            <p className="chat-empty-text">
              Answers come from your data and show how they were calculated.
            </p>
            <div className="chips">
              {SUGGESTIONS.map((s) => (
                <button key={s} className="chip" onClick={() => send(s)}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m, i) => (
          <Message key={i} message={m} />
        ))}

        {waiting && (
          <div className="bubble bot thinking">
            <span className="dots" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
            Thinking{elapsed > 0 ? ` · ${elapsed}s` : ""}
            {elapsed >= 4 && (
              <div className="hint">
                Writing and checking a database query. The local AI model takes
                about 10–30 seconds on a laptop.
              </div>
            )}
          </div>
        )}
      </div>

      <form
        className="chat-input"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <input
          ref={inputRef}
          type="text"
          placeholder="Which product made the most money?"
          aria-label="Your question"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={waiting}
        />
        <button
          type="submit"
          className="btn primary icon"
          disabled={waiting || !input.trim()}
          aria-label="Send"
        >
          <i className="ti ti-send" aria-hidden="true" />
        </button>
      </form>
    </div>
  );
}

const MONEY = /revenue|sales|amount|price|spent|spend|cost|earn|income|money/i;
const COUNT = /quantity|units|count|qty|orders|number|days/i;

function formatCell(value, column) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") {
    if (MONEY.test(column) && !COUNT.test(column)) {
      return "Rs. " + value.toLocaleString(undefined, { maximumFractionDigits: 0 });
    }
    return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  }
  return String(value);
}

function Message({ message }) {
  const [showHow, setShowHow] = useState(false);

  if (message.role === "user") {
    return <div className="bubble user">{message.text}</div>;
  }

  const showTable =
    message.rows && message.rows.length > 1 && message.columns;

  return (
    <div
      className={`bubble bot ${message.source === "error" ? "error" : ""} ${
        showTable ? "wide" : ""
      }`}
    >
      {/* with a table, the bullet list in the text would repeat it */}
      <div>{showTable ? message.text.split("\n")[0] : message.text}</div>

      {showTable && (
        <div className="result-table">
          <table>
            <thead>
              <tr>
                {message.columns.map((c) => (
                  <th key={c}>{c.replace(/_/g, " ")}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {message.rows.slice(0, 10).map((row, i) => (
                <tr key={i}>
                  {row.map((value, j) => (
                    <td key={j}>{formatCell(value, message.columns[j])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {message.rowCount > 10 && (
            <div className="result-more">
              Showing 10 of {message.rowCount} rows
            </div>
          )}
        </div>
      )}

      {message.source === "sql" && message.sql && (
        <span className="badge success">
          <i className="ti ti-database-search" aria-hidden="true" /> Calculated
          with a checked query on your data
        </span>
      )}

      {message.source === "forecast" && (
        <span className="badge success">
          <i className="ti ti-chart-line" aria-hidden="true" /> Forecast estimate
          from your data
        </span>
      )}

      {message.source === "llm" && (
        <span className="badge warning">
          <i className="ti ti-alert-triangle" aria-hidden="true" /> AI answer, not
          checked by a rule
        </span>
      )}

      {message.calculation && (
        <>
          <button className="how-toggle" onClick={() => setShowHow(!showHow)}>
            <i
              className={`ti ${showHow ? "ti-chevron-up" : "ti-calculator"}`}
              aria-hidden="true"
            />
            {showHow ? "Hide calculation" : "How was this calculated?"}
          </button>
          {showHow && (
            <div className="how">
              {message.calculation}
              {message.sql && <pre className="sql">{message.sql}</pre>}
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default ChatPanel;

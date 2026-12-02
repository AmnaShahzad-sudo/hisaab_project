import React, { useEffect, useRef, useState } from "react";

import { api } from "./api";

const SUGGESTIONS = [
  "What are my total sales?",
  "Which product sold the most?",
  "Which product made the most money?",
  "Which customer bought the most?",
  "What is the average price?",
];

// Floating "Ask Hisaab" chat: a round button bottom-right that opens a
// small chat window. Answers use the current dataset and dashboard filters.
function ChatWidget({ datasetId, datasetName, filterParams, filterText }) {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const listRef = useRef(null);
  const inputRef = useRef(null);

  // new dataset -> new conversation
  useEffect(() => {
    setMessages([]);
  }, [datasetId]);

  // keep the newest message in view
  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, waiting, open]);

  useEffect(() => {
    if (open && inputRef.current) inputRef.current.focus();
  }, [open]);

  // seconds counter while waiting (the local AI model can be slow)
  useEffect(() => {
    if (!waiting) return undefined;
    setElapsed(0);
    const timer = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [waiting]);

  const ask = async (question) => {
    const text = question.trim();
    if (!text || waiting) return;

    setMessages((m) => [...m, { role: "user", text }]);
    setInput("");
    setWaiting(true);
    try {
      const result = await api.post("/copilot", {
        question: text,
        dataset_id: datasetId,
        ...filterParams,
      });
      setMessages((m) => [
        ...m,
        {
          role: "bot",
          text: result.answer,
          calculation: result.calculation,
          source: result.source,
        },
      ]);
    } catch (error) {
      setMessages((m) => [
        ...m,
        { role: "bot", text: error.message, source: "error" },
      ]);
    } finally {
      setWaiting(false);
    }
  };

  if (!datasetId) return null;

  return (
    <>
      {open && (
        <div
          className="chat-window"
          role="dialog"
          aria-label="Ask Hisaab"
          onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        >
          <div className="chat-header">
            <div>
              <strong>Ask Hisaab</strong>
              <div className="chat-context">
                {datasetName}
                {filterText ? ` · ${filterText}` : " · all data"}
              </div>
            </div>
            <div className="chat-header-actions">
              {messages.length > 0 && (
                <button
                  className="icon-button"
                  title="Clear chat"
                  onClick={() => setMessages([])}
                >
                  Clear
                </button>
              )}
              <button
                className="icon-button"
                title="Close"
                aria-label="Close chat"
                onClick={() => setOpen(false)}
              >
                ✕
              </button>
            </div>
          </div>

          <div className="chat-messages" ref={listRef}>
            {messages.length === 0 && (
              <div className="chat-empty">
                <p>Ask anything about your sales. Try:</p>
                <div className="chips">
                  {SUGGESTIONS.map((s) => (
                    <button key={s} className="chip" onClick={() => ask(s)}>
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
                Thinking… {elapsed > 0 && `${elapsed}s`}
                {elapsed >= 5 && (
                  <div className="hint">
                    This question needs the AI model, which can take up to a
                    minute on a laptop.
                  </div>
                )}
              </div>
            )}
          </div>

          <form
            className="chat-input"
            onSubmit={(e) => {
              e.preventDefault();
              ask(input);
            }}
          >
            <input
              ref={inputRef}
              type="text"
              placeholder="Type a question…"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={waiting}
            />
            <button type="submit" disabled={waiting || !input.trim()}>
              Send
            </button>
          </form>
        </div>
      )}

      <button
        className={`chat-fab ${open ? "open" : ""}`}
        onClick={() => setOpen(!open)}
        aria-label={open ? "Close chat" : "Ask Hisaab"}
        title={open ? "Close chat" : "Ask Hisaab"}
      >
        {open ? "✕" : "💬"}
      </button>
    </>
  );
}

function Message({ message }) {
  const [showHow, setShowHow] = useState(false);

  if (message.role === "user") {
    return <div className="bubble user">{message.text}</div>;
  }

  return (
    <div className={`bubble bot ${message.source === "error" ? "error" : ""}`}>
      <div>{message.text}</div>

      {message.source === "llm" && (
        <span className="badge">AI answer, not checked by a rule</span>
      )}

      {message.calculation && (
        <>
          <button className="how-toggle" onClick={() => setShowHow(!showHow)}>
            {showHow ? "Hide calculation" : "How was this calculated?"}
          </button>
          {showHow && <div className="how">{message.calculation}</div>}
        </>
      )}
    </div>
  );
}

export default ChatWidget;

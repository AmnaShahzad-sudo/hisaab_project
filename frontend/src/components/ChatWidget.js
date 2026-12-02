import React, { useState } from "react";

import ChatPanel from "./ChatPanel";

// Floating chat bubble (bottom-right) that opens a small chat window.
function ChatWidget({ chat, datasetName, filterText, onOpenFullPage }) {
  const [open, setOpen] = useState(false);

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
            <div className="chat-header-title">
              <span className="chat-avatar">
                <i className="ti ti-sparkles" aria-hidden="true" />
              </span>
              <div>
                <strong>Ask Hisaab</strong>
                <div className="chat-context">
                  {datasetName}
                  {filterText ? ` · ${filterText}` : " · all data"}
                </div>
              </div>
            </div>
            <div className="chat-header-actions">
              {chat.messages.length > 0 && (
                <button className="icon-btn" title="Clear chat" aria-label="Clear chat" onClick={chat.clear}>
                  <i className="ti ti-trash" aria-hidden="true" />
                </button>
              )}
              <button
                className="icon-btn"
                title="Open full page"
                aria-label="Open full page"
                onClick={() => {
                  setOpen(false);
                  onOpenFullPage();
                }}
              >
                <i className="ti ti-arrows-maximize" aria-hidden="true" />
              </button>
              <button className="icon-btn" title="Close" aria-label="Close chat" onClick={() => setOpen(false)}>
                <i className="ti ti-x" aria-hidden="true" />
              </button>
            </div>
          </div>
          <ChatPanel chat={chat} autoFocus />
        </div>
      )}

      <button
        className={`chat-fab ${open ? "open" : ""}`}
        onClick={() => setOpen(!open)}
        aria-label={open ? "Close chat" : "Ask Hisaab"}
        title={open ? "Close chat" : "Ask Hisaab"}
      >
        <i className={`ti ${open ? "ti-x" : "ti-message-circle"}`} aria-hidden="true" />
      </button>
    </>
  );
}

export default ChatWidget;

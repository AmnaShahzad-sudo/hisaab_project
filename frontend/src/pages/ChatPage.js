import React from "react";

import ChatPanel from "../components/ChatPanel";
import PageHeader from "../components/PageHeader";

function ChatPage({
  datasets, datasetId, onSelectDataset, dataset, chat, filterText,
  onClearFilters, onNavigate,
}) {
  if (!dataset) {
    return (
      <>
        <PageHeader title="Ask Hisaab" datasets={datasets} datasetId={datasetId} onSelectDataset={onSelectDataset} />
        <div className="card empty-state">
          <div className="empty-icon">
            <i className="ti ti-message-circle" aria-hidden="true" />
          </div>
          <h2>Upload data to start asking</h2>
          <p>Ask Hisaab answers questions about your own sales data.</p>
          <button className="btn primary" onClick={() => onNavigate("data")}>
            <i className="ti ti-upload" aria-hidden="true" /> Upload data
          </button>
        </div>
      </>
    );
  }

  return (
    <div className="chat-page">
      <PageHeader
        title="Ask Hisaab"
        subtitle="Ask in plain English. Every answer shows how it was calculated."
        datasets={datasets}
        datasetId={datasetId}
        onSelectDataset={onSelectDataset}
      >
        {chat.messages.length > 0 && (
          <button className="btn ghost" onClick={chat.clear}>
            <i className="ti ti-trash" aria-hidden="true" /> Clear chat
          </button>
        )}
      </PageHeader>

      {filterText && (
        <div className="notice">
          <i className="ti ti-filter" aria-hidden="true" />
          <span>Answering only for {filterText} (from the Dashboard filter).</span>
          <button className="btn sm" onClick={onClearFilters}>Use all data</button>
        </div>
      )}

      <section className="card chat-card">
        <ChatPanel chat={chat} autoFocus large />
      </section>
    </div>
  );
}

export default ChatPage;

import { useCallback, useEffect, useState } from "react";

import { api } from "./api";

// One conversation shared by the floating chat and the Ask Hisaab page.
export default function useChat(datasetId, filterParams) {
  const [messages, setMessages] = useState([]);
  const [waiting, setWaiting] = useState(false);
  const [elapsed, setElapsed] = useState(0);

  // new dataset -> new conversation
  useEffect(() => {
    setMessages([]);
  }, [datasetId]);

  // seconds counter while waiting (the local AI model can be slow)
  useEffect(() => {
    if (!waiting) return undefined;
    setElapsed(0);
    const timer = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [waiting]);

  const paramsKey = JSON.stringify(filterParams);

  const ask = useCallback(
    async (question) => {
      const text = question.trim();
      if (!text || waiting || !datasetId) return;

      setMessages((m) => [...m, { role: "user", text }]);
      setWaiting(true);
      try {
        const result = await api.post("/copilot", {
          question: text,
          dataset_id: datasetId,
          ...JSON.parse(paramsKey),
        });
        setMessages((m) => [
          ...m,
          {
            role: "bot",
            text: result.answer,
            calculation: result.calculation,
            source: result.source,
            filter: result.filter,
            sql: result.sql,
            columns: result.columns,
            rows: result.rows,
            rowCount: result.row_count,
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
    },
    [datasetId, paramsKey, waiting]
  );

  const clear = useCallback(() => setMessages([]), []);

  return { messages, waiting, elapsed, ask, clear };
}

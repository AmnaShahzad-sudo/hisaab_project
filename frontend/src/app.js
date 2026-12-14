import React, { useCallback, useEffect, useRef, useState } from "react";

import { api } from "./api";
import "./charts"; // registers Chart.js and its default style
import ChatWidget from "./components/ChatWidget";
import { EMPTY_FILTERS } from "./components/FilterBar";
import Sidebar, { PAGES } from "./components/Sidebar";
import Toast from "./components/Toast";
import { toParams } from "./format";
import ChatPage from "./pages/ChatPage";
import DashboardPage from "./pages/DashboardPage";
import DataPage from "./pages/DataPage";
import ForecastPage from "./pages/ForecastPage";
import useChat from "./useChat";
import "./app.css";

// page in the URL (#/dashboard, #/data, #/chat) so refresh keeps your place
const pageFromHash = () => {
  const id = window.location.hash.replace("#/", "");
  return PAGES.some((p) => p.id === id) ? id : "dashboard";
};

function App() {
  const [page, setPage] = useState(pageFromHash);

  // datasets
  const [datasets, setDatasets] = useState([]);
  const [datasetId, setDatasetId] = useState(null);
  const [dataset, setDataset] = useState(null);
  const [roleOptions, setRoleOptions] = useState([]);
  const [loaded, setLoaded] = useState(false);

  // filters (dashboard + chat)
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [filterOptions, setFilterOptions] = useState(null);

  // data
  const [analytics, setAnalytics] = useState(null);
  const [charts, setCharts] = useState(null);
  const [preview, setPreview] = useState(null);
  const [dataQuality, setDataQuality] = useState(null);
  const [cleaningLog, setCleaningLog] = useState(null);

  // ui
  const [busy, setBusy] = useState(null); // "upload" | "clean" | null
  const [toast, setToast] = useState(null);
  const notify = useCallback((text, kind = "success") => setToast({ text, kind }), []);
  const closeToast = useCallback(() => setToast(null), []);

  const filterParams = toParams(filters);
  const chat = useChat(datasetId, filterParams);

  // ignore slow responses that arrive after a newer filter was chosen
  const analyticsRequest = useRef(0);

  useEffect(() => {
    const onHash = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const navigate = useCallback((id) => {
    window.location.hash = `#/${id}`;
    setPage(id);
    window.scrollTo(0, 0);
  }, []);

  const loadDatasets = useCallback(async (selectId) => {
    try {
      const list = await api.get("/datasets");
      setDatasets(list);
      setDatasetId((current) => {
        if (selectId !== undefined) return selectId;
        if (list.some((d) => d.id === current)) return current;
        return list.length ? list[0].id : null;
      });
    } catch (error) {
      notify("Can't reach the backend. Is it running on http://127.0.0.1:8000?", "error");
    } finally {
      setLoaded(true);
    }
  }, [notify]);

  // things that do not depend on filters
  const refreshDataset = useCallback(async (id) => {
    const params = { dataset_id: id };
    try {
      const [detail, previewData, qualityData, options] = await Promise.all([
        api.get(`/datasets/${id}`),
        api.get("/preview", { ...params, limit: 10 }),
        api.get("/data-quality", params),
        api.get("/filters", params),
      ]);
      setDataset(detail);
      setPreview(previewData);
      setDataQuality(qualityData);
      setFilterOptions(options);
      setCleaningLog(
        detail.is_cleaned
          ? await api.get(`/datasets/${id}/cleaning-log`, { limit: 50 })
          : null
      );
    } catch (error) {
      notify(error.message, "error");
    }
  }, [notify]);

  // cards and charts follow the filter bar
  const refreshAnalytics = useCallback(async (id, activeFilters) => {
    const request = ++analyticsRequest.current;
    const params = { dataset_id: id, ...toParams(activeFilters) };
    try {
      const [analyticsData, chartsData] = await Promise.all([
        api.get("/analytics", params),
        api.get("/charts", params),
      ]);
      if (request !== analyticsRequest.current) return; // outdated
      setAnalytics(analyticsData);
      setCharts(chartsData);
    } catch (error) {
      if (request === analyticsRequest.current) notify(error.message, "error");
    }
  }, [notify]);

  useEffect(() => {
    loadDatasets();
    api.get("/roles").then(setRoleOptions).catch(() => {});
  }, [loadDatasets]);

  useEffect(() => {
    setFilters(EMPTY_FILTERS);
    if (datasetId) {
      refreshDataset(datasetId);
    } else {
      setDataset(null);
      setAnalytics(null);
    }
  }, [datasetId, refreshDataset]);

  useEffect(() => {
    if (datasetId) refreshAnalytics(datasetId, filters);
  }, [datasetId, filters, refreshAnalytics]);

  const refreshAll = () =>
    Promise.all([
      refreshDataset(datasetId),
      refreshAnalytics(datasetId, filters),
      loadDatasets(datasetId),
    ]);

  // ------------------------------------------------------------ actions

  const handleUpload = async (file) => {
    setBusy("upload");
    try {
      const uploaded = await api.upload(file);
      const detected = uploaded.columns.filter((c) => c.role).length;
      notify(
        `Uploaded ${uploaded.name}. Understood ${detected} of ${uploaded.columns.length} columns. Check them below, then clean the data.`
      );
      await loadDatasets(uploaded.id);
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setBusy(null);
    }
  };

  const handleClean = async () => {
    setBusy("clean");
    try {
      const result = await api.post(`/datasets/${datasetId}/clean`);
      notify(`Data cleaned. ${result.changes} change${result.changes === 1 ? "" : "s"} recorded.`);
      await refreshAll();
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setBusy(null);
    }
  };

  const handleSaveRoles = async (roles) => {
    try {
      await api.put(`/datasets/${datasetId}/roles`, { roles });
      notify("Column mapping saved. Clean the data again to apply it.");
      setFilters(EMPTY_FILTERS); // the filterable columns may have changed
      await refreshAll();
    } catch (error) {
      notify(error.message, "error");
    }
  };

  const handleDelete = async () => {
    if (!dataset) return;
    if (!window.confirm(`Delete "${dataset.name}" and all its data? This can't be undone.`)) return;
    try {
      await api.del(`/datasets/${datasetId}`);
      notify(`Deleted ${dataset.name}.`);
      await loadDatasets(); // deleted id is gone, so the newest is selected
    } catch (error) {
      notify(error.message, "error");
    }
  };

  // ------------------------------------------------------------ render

  const shared = {
    datasets,
    datasetId,
    onSelectDataset: setDatasetId,
    dataset,
    onNavigate: navigate,
  };

  return (
    <div className="app">
      <Sidebar page={page} onNavigate={navigate} />

      <main className="main">
        {page === "dashboard" && (
          <DashboardPage
            {...shared}
            analytics={analytics}
            charts={charts}
            filterOptions={filterOptions}
            filters={filters}
            onFiltersChange={setFilters}
            loaded={loaded}
          />
        )}

        {page === "data" && (
          <DataPage
            {...shared}
            preview={preview}
            dataQuality={dataQuality}
            cleaningLog={cleaningLog}
            roleOptions={roleOptions}
            busy={busy}
            onUpload={handleUpload}
            onClean={handleClean}
            onSaveRoles={handleSaveRoles}
            onDelete={handleDelete}
          />
        )}

        {page === "chat" && (
          <ChatPage
            {...shared}
            chat={chat}
            filterText={analytics && analytics.filter}
            onClearFilters={() => setFilters(EMPTY_FILTERS)}
          />
        )}

        {page === "forecast" && (
          <ForecastPage
            {...shared}
            filterOptions={filterOptions}
            filters={filters}
            onFiltersChange={setFilters}
            loaded={loaded}
          />
        )}
      </main>

      {page === "dashboard" && dataset && (
        <ChatWidget
          chat={chat}
          datasetName={dataset.name}
          filterText={analytics && analytics.filter}
          onOpenFullPage={() => navigate("chat")}
        />
      )}

      <Toast toast={toast} onClose={closeToast} />
    </div>
  );
}

export default App;

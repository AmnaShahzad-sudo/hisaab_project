// One place for the backend address and request handling.
// To use another port while testing, run this in the browser console:
//   localStorage.setItem("hisaabApi", "http://127.0.0.1:8001")
export const API_BASE =
  window.localStorage.getItem("hisaabApi") || "http://127.0.0.1:8000";

function buildUrl(path, params) {
  const url = new URL(API_BASE + path);
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== null && value !== undefined) {
      url.searchParams.set(key, value);
    }
  });
  return url.toString();
}

async function request(method, path, { params, body, form } = {}) {
  const response = await fetch(buildUrl(path, params), {
    method,
    body: form || (body ? JSON.stringify(body) : undefined),
    headers: body ? { "Content-Type": "application/json" } : undefined,
  });

  let data = null;
  try {
    data = await response.json();
  } catch (error) {
    data = null;
  }

  if (!response.ok) {
    const detail = data && data.detail;
    const message =
      typeof detail === "string"
        ? detail
        : detail
        ? JSON.stringify(detail)
        : `Request failed (${response.status})`;
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  return data;
}

export const api = {
  url: buildUrl,
  get: (path, params) => request("GET", path, { params }),
  post: (path, params) => request("POST", path, { params }),
  put: (path, body) => request("PUT", path, { body }),
  del: (path) => request("DELETE", path),
  upload: (file) => {
    const form = new FormData();
    form.append("file", file);
    return request("POST", "/upload", { form });
  },
};

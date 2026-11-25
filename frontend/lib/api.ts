const testApiBase =
  typeof window !== "undefined" && window.location.port === "3010"
    ? "http://127.0.0.1:8010/api"
    : "";
export const API_BASE =
  testApiBase ||
  process.env.NEXT_PUBLIC_API_BASE ||
  "http://127.0.0.1:8000/api";
export const API_ORIGIN = API_BASE.replace(/\/api\/?$/, "");

export function toMediaUrl(path: string | null | undefined): string {
  if (!path) return "";
  if (/^https?:\/\//i.test(path)) return path;
  return `${API_ORIGIN}${path.startsWith("/") ? path : `/${path}`}`;
}

async function readError(response: Response): Promise<string> {
  const text = await response.text();
  try {
    const payload = JSON.parse(text);
    if (Array.isArray(payload.detail)) {
      return payload.detail
        .map((item: { msg?: string; loc?: unknown[] }) => {
          const location = item.loc?.slice(1).join(".") || "请求参数";
          return `${location}: ${item.msg || "格式错误"}`;
        })
        .join("；");
    }
    return payload.detail || text;
  } catch {
    return text;
  }
}

async function safeFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, {
      credentials: "include",
      ...init,
    });
  } catch {
    throw new Error(`无法连接后端，请确认 ${API_ORIGIN} 已启动`);
  }
}

export async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await safeFetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return response.json() as Promise<T>;
}

export async function getJson<T>(path: string): Promise<T> {
  const response = await safeFetch(`${API_BASE}${path}`, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return response.json() as Promise<T>;
}

export async function patchJson<T>(path: string, body: unknown): Promise<T> {
  const response = await safeFetch(`${API_BASE}${path}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return response.json() as Promise<T>;
}

export async function deleteJson<T>(path: string): Promise<T> {
  const response = await safeFetch(`${API_BASE}${path}`, { method: "DELETE" });
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return response.json() as Promise<T>;
}

export async function postForm<T>(path: string, formData: FormData): Promise<T> {
  const response = await safeFetch(`${API_BASE}${path}`, {
    method: "POST",
    body: formData,
  });
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return response.json() as Promise<T>;
}

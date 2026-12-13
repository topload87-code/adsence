export type ApiErrorPayload = {
  error?: {
    code?: string;
    message?: string;
    fields?: Record<string, unknown>;
    request_id?: string;
  };
};

export class ApiError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly fieldErrors?: Record<string, unknown>;
  readonly requestId?: string;

  constructor(
    message: string,
    status: number,
    payload?: ApiErrorPayload,
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = payload?.error?.code;
    this.fieldErrors = payload?.error?.fields;
    this.requestId = payload?.error?.request_id;
  }
}

const configuredApiBaseUrl = import.meta.env.VITE_API_BASE_URL;
const apiBaseUrl = (configuredApiBaseUrl ?? (import.meta.env.DEV ? 'http://localhost:8000' : '')).replace(/\/$/, '');
let csrfBootstrap: Promise<void> | null = null;

function httpErrorMessage(status: number): string {
  if (status === 400) return 'Some submitted information is invalid. Review it and try again.';
  if (status === 401) return 'Your session has expired. Sign in again.';
  if (status === 403) return 'This request was denied. Refresh the page and try again.';
  if (status === 404) return 'The requested API resource was not found.';
  if (status === 409) return 'The request conflicts with the current state. Refresh and try again.';
  if (status >= 500) return 'The server encountered an error. Please try again later.';
  return 'The request could not be completed.';
}

function firstFieldError(fields?: Record<string, unknown>): string | undefined {
  if (!fields) return undefined;
  for (const [field, value] of Object.entries(fields)) {
    const messages = Array.isArray(value) ? value : [value];
    for (const item of messages) {
      if (typeof item === 'string') return `${field}: ${item}`;
      if (item && typeof item === 'object' && 'message' in item && typeof item.message === 'string') {
        return `${field}: ${item.message}`;
      }
    }
  }
  return undefined;
}

function logApiFailure(
  kind: 'network' | 'http',
  url: string,
  method: string,
  details: Record<string, unknown>,
) {
  if (!import.meta.env.DEV) return;
  let pathname = url;
  try {
    pathname = new URL(url, window.location.origin).pathname;
  } catch {
    pathname = '<invalid-url>';
  }
  console.error(`[api] ${kind} failure`, { pathname, method, ...details });
}

function readCsrfCookie(): string | undefined {
  return document.cookie
    .split('; ')
    .find((cookie) => cookie.startsWith('csrftoken='))
    ?.split('=')[1];
}

async function ensureCsrfCookie(baseUrl: string): Promise<void> {
  if (readCsrfCookie()) return;
  csrfBootstrap ??= (async () => {
    let response: Response;
    try {
      response = await fetch(`${baseUrl}/api/v1/auth/csrf/`, { credentials: 'include' });
    } catch (error) {
      logApiFailure('network', `${baseUrl}/api/v1/auth/csrf/`, 'GET', { error });
      throw new ApiError('Could not reach the API. Check the backend connection.', 0);
    }
    if (!response.ok || !readCsrfCookie()) {
      const message = !response.ok
        ? httpErrorMessage(response.status)
        : 'Could not initialize a secure API session.';
      logApiFailure('http', `${baseUrl}/api/v1/auth/csrf/`, 'GET', { status: response.status });
      throw new ApiError(message, response.status);
    }
  })().finally(() => {
    csrfBootstrap = null;
  });
  await csrfBootstrap;
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  const method = (init.method ?? 'GET').toUpperCase();
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    await ensureCsrfCookie(apiBaseUrl);
  }
  const isFormData = typeof FormData !== 'undefined' && init.body instanceof FormData;
  if (init.body && !isFormData && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const csrfToken = readCsrfCookie();
  if (csrfToken && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    headers.set('X-CSRFToken', decodeURIComponent(csrfToken));
  }

  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}/api/v1${path}`, {
      ...init,
      headers,
      credentials: 'include',
    });
  } catch (error) {
    logApiFailure('network', `${apiBaseUrl}/api/v1${path}`, method, { error });
    throw new ApiError('Could not reach the API. Check the backend connection.', 0);
  }

  let body: unknown;
  const responseText = await response.text();
  if (responseText) {
    try {
      body = JSON.parse(responseText);
    } catch (error) {
      if (error instanceof SyntaxError && response.ok) {
        throw new ApiError('The API returned an invalid JSON response.', response.status);
      }
      if (!(error instanceof SyntaxError)) throw error;
    }
  }
  if (response.status === 204) return undefined as T;
  if (!response.ok) {
    const payload = body && typeof body === 'object' ? body as ApiErrorPayload : undefined;
    const fieldMessage = firstFieldError(payload?.error?.fields);
    const payloadMessage = payload?.error?.message;
    const message = payloadMessage && payloadMessage !== 'The request could not be completed.'
      ? payloadMessage
      : fieldMessage ?? httpErrorMessage(response.status);
    logApiFailure('http', `${apiBaseUrl}/api/v1${path}`, method, {
      status: response.status,
      code: payload?.error?.code,
      requestId: payload?.error?.request_id,
    });
    throw new ApiError(
      message,
      response.status,
      payload,
    );
  }
  if (body === undefined) {
    throw new ApiError('The API returned an empty response.', response.status);
  }
  return body as T;
}

export function getApiErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'An unexpected error occurred.';
}

export function getApiFieldError(error: unknown, field: string): string | undefined {
  if (!(error instanceof ApiError)) return undefined;
  const value = error.fieldErrors?.[field];
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) {
    const message = value.find((item): item is string => typeof item === 'string');
    if (message) return message;
  }
  if (value && typeof value === 'object' && 'message' in value) {
    const message = value.message;
    return typeof message === 'string' ? message : undefined;
  }
  return undefined;
}

export type ApiPage<T> = {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
};

export function withQuery(path: string, values: Record<string, string | number | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && String(value).trim() !== '') query.set(key, String(value));
  }
  const encoded = query.toString();
  return encoded ? `${path}?${encoded}` : path;
}

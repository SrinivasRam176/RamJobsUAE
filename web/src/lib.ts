export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...options, credentials: 'same-origin', cache: 'no-store', headers: {
      ...(typeof options.body === 'string' ? {'Content-Type': 'application/json'} : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const message = typeof body.detail === 'string' ? body.detail
      : response.status === 422 ? 'Check the required fields and try again.' : 'The workspace could not complete this request.';
    if (response.status === 401) window.dispatchEvent(new Event('ramjobs:expired'));
    throw new ApiError(response.status, message);
  }
  return await response.json() as T;
}

export function submit<T>(path: string, value: object, method = 'POST') {
  return api<T>(path, { method, body: JSON.stringify(value) });
}

export function upload<T>(path: string, file: File) {
  const body = new FormData();
  body.append('file', file);
  return api<T>(path, { method: 'POST', body });
}

export async function download(path: string, filename: string, payload?: object) {
  const response = await fetch(path, payload ? {
    method: 'POST', body: JSON.stringify(payload), headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin',
  } : {credentials: 'same-origin', cache: 'no-store'});
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === 'string' ? data.detail : 'The file is unavailable.');
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

export function labelInitials(name: string) {
  const words = name.trim().split(/\s+/).filter(Boolean);
  return (words.length >= 2 ? words.slice(0, 2).map(word => word[0]).join('') : words[0]?.slice(0, 2) || 'RJ').toUpperCase();
}

export function formatDate(value?: string) {
  if (!value) return 'No activity yet';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Date unavailable' :
    new Intl.DateTimeFormat('en', {month:'short', day:'numeric', timeZone:'UTC'}).format(date);
}

export function outcome(value?: string | null) {
  const labels: Record<string,string> = {
    accepted: 'Accepted by Microsoft', confirmed_manual: 'Employer receipt recorded',
    sending: 'Sending', unconfirmed: 'Unconfirmed', failed: 'Failed',
    draft: 'Draft', approved: 'Approved',
  };
  return labels[value || ''] || '';
}

export function safeLink(url?: string | null) {
  try {
    const value = new URL(url || '');
    return (value.protocol === 'https:' || value.protocol === 'http:') ? value.href : undefined;
  } catch { return undefined; }
}

export function downloadText(text: string, filename: string) {
  const url = URL.createObjectURL(new Blob([text], {type:'text/plain;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

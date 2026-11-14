import { HttpErrorResponse } from '@angular/common/http';

interface FieldError { field: string; message: string }
interface ProblemBody { title?: string; detail?: string; code?: string; errors?: FieldError[]; retry_after_seconds?: number }

function isProblem(x: unknown): x is ProblemBody {
  return typeof x === 'object' && x !== null && ('detail' in x || 'title' in x || 'code' in x);
}

/** Turns an HTTP error (RFC 9457 Problem Details or a network failure) into one sentence for the user. */
export function problemMessage(err: HttpErrorResponse): string {
  if (err.status === 0) {
    return 'Cannot reach the API. Check your connection and try again.';
  }
  const body: unknown = err.error;
  if (isProblem(body)) {
    if (err.status === 429) {
      const retry = body.retry_after_seconds ?? Number(err.headers?.get('Retry-After') ?? NaN);
      const wait = Number.isFinite(retry) ? ` Try again in ${retry} s.` : '';
      return `${body.detail ?? 'Too many requests.'}${wait}`;
    }
    if (body.errors?.length) {
      return `${body.detail ?? 'Invalid request'}: ${body.errors.map(e => `${e.field} ${e.message}`).join('; ')}`;
    }
    return body.detail ?? body.title ?? `Request failed (${err.status}).`;
  }
  return `Request failed (${err.status} ${err.statusText}).`;
}

import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { catchError, throwError } from 'rxjs';
import { ApiKeyStore } from './api-key.store';
import { problemMessage } from './problem';

/** Adds X-API-Key when the user saved one, and shows every API error to the user (snackbar), then rethrows. */
export const apiInterceptor: HttpInterceptorFn = (req, next) => {
  const key = inject(ApiKeyStore).key();
  const snack = inject(MatSnackBar);
  const outgoing = key && req.url.startsWith('/api/') ? req.clone({ setHeaders: { 'X-API-Key': key } }) : req;
  return next(outgoing).pipe(
    catchError((err: unknown) => {
      if (err instanceof HttpErrorResponse) {
        snack.open(problemMessage(err), 'Dismiss', { duration: 8000, politeness: 'assertive' });
      }
      return throwError(() => err);
    }),
  );
};

import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { catchError, map, of, throwError, timeout } from 'rxjs';

export interface Product {
  type: string;
  description: string;
}

export interface Submission {
  productType: string;
  requester: string;
  region: string;
  priority: number;
}

export interface Need extends Submission {
  id: string;
  submittedAt: string;
  status: 'TASKED' | 'UNFULFILLABLE' | 'FULFILLED';
  supplier: string | null;
}

@Injectable({ providedIn: 'root' })
export class PortalApi {
  private http = inject(HttpClient);

  products(q: string) {
    if (!q) return this.http.get<Product[]>('/api/products');
    return this.http.get<{ products: Product[] }>('/api/search', { params: { q, limit: 50 } })
      .pipe(map(result => result.products));
  }

  requests() {
    return this.http.get<Need[]>('/api/needs');
  }

  submit(body: Submission) {
    return this.http.post<Need>('/api/needs', body).pipe(
      // A 422 from the orchestrator can be a persisted assignment decision.
      catchError((response: HttpErrorResponse) => {
        const need = response.error;
        if (response.status === 422 && need?.id && need.status === 'UNFULFILLABLE') {
          return of(need as Need);
        }
        return throwError(() => response);
      })
    );
  }

  ready(service: string) {
    return this.http.get<{ status: string }>('/ready/' + service).pipe(
      timeout(5000),
      map(result => result.status === 'UP'),
      catchError(() => of(false))
    );
  }
}

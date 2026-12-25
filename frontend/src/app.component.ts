import { DatePipe, TitleCasePipe } from '@angular/common';
import { Component, ElementRef, HostListener, ViewChild, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import {
  Activity, ArrowRight, CheckCircle2, ChevronRight, CircleAlert, ClipboardList, Grid2X2,
  LucideAngularModule, RefreshCw, Search, X
} from 'lucide-angular';
import { Subject, catchError, forkJoin, of, startWith, switchMap, timeout, timer } from 'rxjs';
import { Need, PortalApi, Product } from './api';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [DatePipe, TitleCasePipe, FormsModule, LucideAngularModule],
  templateUrl: './app.component.html'
})
export class AppComponent {
  private api = inject(PortalApi);
  private queries = new Subject<string>();
  private refresh = new Subject<void>();
  readonly icons = { Activity, ArrowRight, CheckCircle2, ChevronRight, CircleAlert, ClipboardList,
    Grid2X2, RefreshCw, Search, X };
  readonly services = ['catalog', 'search', 'orchestrator'];
  readonly illustrations: Record<string, string> = {
    imagery: 'imagery.svg', report: 'report.svg', map: 'map.svg'
  };

  @ViewChild('dialog') dialog!: ElementRef<HTMLDialogElement>;
  requestsPage = location.hash === '#requests';
  query = '';
  products: Product[] | null = null;
  loading = true;
  needs: Need[] = [];
  refreshing = false;
  historyError = false;
  filter = '';
  selected?: Product;
  detail?: Need;
  requester = '';
  priority = 2;
  region = 'east';
  sending = false;
  submissionError = false;
  readiness: boolean[] = [];

  constructor() {
    this.queries.pipe(
      startWith(''),
      switchMap(q => timer(q ? 250 : 0).pipe(
        switchMap(() => this.api.products(q)),
        timeout(12000),
        catchError(() => of(null))
      )),
      takeUntilDestroyed()
    ).subscribe(products => {
      this.products = products;
      this.loading = false;
    });

    this.refresh.pipe(
      startWith(undefined),
      switchMap(() => {
        this.refreshing = true;
        return this.api.requests().pipe(timeout(10000), catchError(() => of(null)));
      }),
      takeUntilDestroyed()
    ).subscribe(needs => {
      this.refreshing = false;
      this.historyError = needs === null;
      if (needs) this.needs = needs;
    });
  }

  @HostListener('window:hashchange')
  onPageChange() {
    this.requestsPage = location.hash === '#requests';
    this.filter = '';
    this.reload();
  }

  get rows() {
    if (!this.requestsPage) return this.needs.slice(0, 5);
    return this.needs.filter(need => !this.filter || need.status === this.filter);
  }

  search(value: string) {
    this.query = value;
    this.loading = true;
    this.queries.next(value.trim());
  }

  reload() {
    this.refresh.next();
  }

  open(product?: Product, need?: Need) {
    this.selected = product;
    this.detail = need;
    this.region = 'east';
    this.priority = 2;
    this.submissionError = false;
    if (!product && !need) this.checkServices();
    this.dialog.nativeElement.showModal();
  }

  checkServices() {
    this.readiness = [];
    forkJoin(this.services.map(service => this.api.ready(service)))
      .subscribe(results => this.readiness = results);
  }

  submit() {
    if (!this.selected || this.sending || !this.requester.trim()) return;
    this.sending = true;
    this.submissionError = false;
    this.api.submit({
      productType: this.selected.type, requester: this.requester.trim(),
      region: this.region, priority: this.priority
    }).pipe(timeout(15000)).subscribe({
      next: need => {
        this.detail = need;
        this.sending = false;
        this.reload();
      },
      error: () => {
        this.sending = false;
        this.submissionError = true;
      }
    });
  }
}

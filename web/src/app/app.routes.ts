import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', title: 'SEC Financials', loadComponent: () => import('./features/search/search.page').then(m => m.SearchPage) },
  { path: 'company/:ticker', title: 'Company', loadComponent: () => import('./features/company/company.page').then(m => m.CompanyPage) },
  { path: 'compare', title: 'Compare', loadComponent: () => import('./features/compare/compare.page').then(m => m.ComparePage) },
  { path: 'screener', title: 'Screener', loadComponent: () => import('./features/screener/screener.page').then(m => m.ScreenerPage) },
  { path: 'status', title: 'Pipeline status', loadComponent: () => import('./features/status/status.page').then(m => m.StatusPage) },
  { path: 'developers', title: 'API', loadComponent: () => import('./features/api-keys/api-keys.page').then(m => m.ApiKeysPage) },
  { path: '**', redirectTo: '' },
];

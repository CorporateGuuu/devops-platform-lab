import http from 'k6/http';
import { check, sleep } from 'k6';

// A small, paced local workload. Every response must contain the expected product.
export const options = {
  vus: 3,
  duration: '5s',
  thresholds: {
    http_reqs: ['count>=30'],
    http_req_failed: ['rate==0'],
    checks: ['rate==1'],
    http_req_duration: ['p(95)<1000'],
  },
};

export default function () {
  const response = http.get('http://127.0.0.1:18082/api/search?q=overhead', { timeout: '3s' });
  let result;
  try {
    result = response.json();
  } catch {
    // A malformed 200 must fail the content check and its threshold.
    result = null;
  }
  check(response, {
    'search returns HTTP 200': r => r.status === 200,
    'exactly one imagery result': () =>
      result?.total === 1 && result.products?.length === 1 && result.products[0]?.type === 'imagery',
  });
  sleep(0.2);
}

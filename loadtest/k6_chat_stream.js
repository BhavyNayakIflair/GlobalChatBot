// k6 load test for widget config, SSE chat streaming, and rate-limit verification.
// Usage: k6 run -e BASE_URL=https://chat.yourdomain.com -e BOT_KEY=cb_xxx loadtest/k6_chat_stream.js

import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 20 },
    { duration: '1m', target: 50 },
    { duration: '30s', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<2500'],
    checks: ['rate>0.95'],
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const BOT_KEY = __ENV.BOT_KEY || 'cb_demo';

export default function () {
  const cfgRes = http.get(`${BASE_URL}/api/public/chatbots/${BOT_KEY}/config`, {
    headers: { Origin: __ENV.WIDGET_ORIGIN || 'https://example.com' },
  });
  check(cfgRes, {
    'config 200': (r) => r.status === 200,
    'has widget_token': (r) => Boolean(r.json('widget_token')),
  });
  if (cfgRes.status !== 200) {
    sleep(1);
    return;
  }

  const token = cfgRes.json('widget_token');
  const visitorId = `k6-${__VU}-${__ITER}`;
  const chatRes = http.post(
    `${BASE_URL}/api/public/chatbots/${BOT_KEY}/chat/stream`,
    JSON.stringify({
      message: 'What are your opening hours?',
      visitor_id: visitorId,
    }),
    {
      headers: {
        'Content-Type': 'application/json',
        'X-Widget-Token': token,
        Origin: __ENV.WIDGET_ORIGIN || 'https://example.com',
      },
    },
  );
  check(chatRes, {
    'stream 200 or polite 429': (r) => r.status === 200 || r.status === 429,
    'sse done event present on 200': (r) => r.status !== 200 || r.body.includes('"type": "done"') || r.body.includes('"type":"done"'),
  });
  sleep(1);
}

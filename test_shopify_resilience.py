"""A throttled Shopify fetch must never read as 'this store had no orders'.

On 9 Dec 2026 the dashboard showed 0 orders against 73,449 of spend. Shopify
was answering 429 ("Exceeded 2 calls per second"), the body carried no
'orders' key, and the fetch loop read that as an empty store. These checks
pin the three defences: fail over to another app, check the status code, and
deduplicate concurrent passes so the bucket is not blown in the first place.
"""
import sys
import threading
import time

import data_fetch
import app

FAILS = []


def ok(label, got, want):
    good = got == want
    print(f"  {'ok  ' if good else 'FAIL'} {label:<50} {got!r} vs {want!r}")
    if not good:
        FAILS.append(label)


class Resp:
    def __init__(self, status, body, headers=None):
        self.status_code, self._body = status, body
        self.headers = headers or {}
        self.text = str(body)

    def json(self):
        return self._body


THROTTLED = {'errors': 'Exceeded 2 calls per second for api client.'}
_real_get, _real_sleep = data_fetch.requests.get, data_fetch.time.sleep
data_fetch.time.sleep = lambda *_: None  # keep the test quick


print("a throttled fetch raises instead of returning an empty list")
seen = []
data_fetch.requests.get = lambda *a, **k: (seen.append(1), Resp(429, THROTTLED))[1]
try:
    data_fetch._shopify_get('u', {}, 'Jaadu Diet', ['tok'])
    ok("raised rather than returning []", False, True)
except data_fetch.ShopifyFetchError as e:
    ok("raised rather than returning []", True, True)
    ok("retried before giving up", len(seen), data_fetch._MAX_ATTEMPTS)
    ok("names the store", 'Jaadu Diet' in str(e), True)

print("\na second app takes over the moment the first is throttled")
used = []
def per_token(url, headers=None, params=None, timeout=None):
    tok = headers['X-Shopify-Access-Token']
    used.append(tok)
    if tok == 'app1':
        return Resp(429, THROTTLED)
    return Resp(200, {'orders': [{'name': '#55443'}]},
                {'X-Shopify-Shop-Api-Call-Limit': '3/40'})
data_fetch.requests.get = per_token
data_fetch._rr.clear()
body, _ = data_fetch._shopify_get('u', {}, 'Jaadu Diet', ['app1', 'app2'])
ok("got the orders", len(body['orders']), 1)
ok("failed over without a retry round", used, ['app1', 'app2'])

print("\nload spreads across apps rather than always hitting the first")
data_fetch.requests.get = lambda *a, **k: Resp(
    200, {'orders': []}, {'X-Shopify-Shop-Api-Call-Limit': '1/40'})
data_fetch._rr.clear()
starts = []
for _ in range(4):
    data_fetch._rr_lock  # noqa
    starts.append(data_fetch._next_token('Jaadu Diet', 2))
ok("round-robins across two apps", starts, [0, 1, 0, 1])

print("\nan auth failure stops at once instead of burning retries")
seen = []
data_fetch.requests.get = lambda *a, **k: (
    seen.append(1), Resp(401, {'errors': '[API] Invalid API key or access token'}))[1]
try:
    data_fetch._shopify_get('u', {}, 'Jaadu Diet', ['tok'])
    ok("raised on 401", False, True)
except data_fetch.ShopifyFetchError:
    ok("raised on 401", True, True)
    ok("did not retry an auth error", len(seen), 1)

print("\nif no store can be reached at all, that is an error, not zero orders")
data_fetch.requests.get = lambda *a, **k: Resp(429, THROTTLED)
try:
    got = data_fetch.fetch_shopify_orders('2026-12-09')
    ok("raised rather than reporting 0", f'returned {len(got)}', 'raised')
except (data_fetch.ShopifyFetchError, data_fetch.ShopifyNotConfigured):
    ok("raised rather than reporting 0", 'raised', 'raised')

print("\neight concurrent callers cause one fetch, not eight")
app._orders.clear()
hits = []
def slow(date_str):
    hits.append(date_str)
    _real_sleep(1.5)   # the real one: data_fetch.time is the global time module
    return [{'Name': '#1'}]
app.fetch_shopify_orders = slow
threads = [threading.Thread(target=lambda: app._get_orders('2026-12-09'))
           for _ in range(8)]
[t.start() for t in threads]
[t.join() for t in threads]
ok("one underlying fetch for eight callers", len(hits), 1)

# This used to assert that NOTHING was cached -- every request refetched.
# That was right while one person read the dashboard and wrong once five
# to ten do: ten page loads meant ten full fetches of the same figures,
# each holding its own copy, which ran the container out of memory. The
# figures are now cached for CACHE_TTL and a background warmer keeps them
# current, so readers are served from memory instead of queueing behind
# Meta. The contract that still has to hold is that the cache EXPIRES.
print("\na second reader inside the TTL is served from memory")
hits.clear()
app._orders.clear()          # start cold, or both calls hit the warm entry
app._get_orders('2026-12-09')
app._get_orders('2026-12-09')
ok("one fetch serves both", len(hits), 1)

print("\nbut the cache expires: it is a cache, not a snapshot")
hits.clear()
_saved_ttl = app.CACHE_TTL
try:
    app.CACHE_TTL = 0          # as if the entry had aged out
    app._orders.clear()
    app._get_orders('2026-12-09')
    app._get_orders('2026-12-09')
    ok("an aged-out entry is fetched again", len(hits), 2)
finally:
    app.CACHE_TTL = _saved_ttl

# AT and MT are deliberately live. They were only half live: the Meta
# spend was refetched on every load while the Shopify orders beside it
# came from a cache up to CACHE_TTL old, so an order placed two minutes
# ago was missing from the units and from the CPT built on them.
print("\nforce skips the orders cache, so AT and MT see new orders")
hits.clear()
app._orders.clear()
app._get_orders('2026-12-09')
app._get_orders('2026-12-09')                 # warm: served from memory
app._get_orders('2026-12-09', force=True)     # live: must fetch again
ok("force refetches inside the TTL", len(hits), 2)

print("\nand the AT / MT path is what passes force down to the orders")
_saved = (app._get_orders, app.fetch_meta_spend, app.process_orders)
forced = []
try:
    app._get_orders = lambda d, force=False: forced.append(force) or []
    app.fetch_meta_spend = lambda d: []
    app.process_orders = lambda *a, **k: None
    app._shared.clear()
    app._get_shared_data('2026-12-09', force=True)
    ok("AT / MT force the orders too", forced, [True])
    forced.clear()
    app._shared.clear()
    app._get_shared_data('2026-12-09')
    ok("the other tabs still take them cached", forced, [False])
finally:
    app._get_orders, app.fetch_meta_spend, app.process_orders = _saved
    app._shared.clear()

print("\nthe warmer is not started by importing the app")
# gunicorn --preload forks AFTER import, so a thread started at import
# time would live in the master and no worker would ever have it.
ok("no thread at import", app._warm_started, False)
ok("a request starts it", callable(app._start_warmer), True)

data_fetch.requests.get, data_fetch.time.sleep = _real_get, _real_sleep
print("\nall checks passed" if not FAILS else f"\n{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)

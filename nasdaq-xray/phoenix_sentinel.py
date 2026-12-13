#!/usr/bin/env python3
"""NASDAQ PHOENIX SENTINEL V2: read-only incident reducer and existing audit adapter.
Never dispatches, trades, repairs production, writes external state or promotes alpha.
All acceptance is scoped; missing provenance remains HOLD. Local output only.
"""
import argparse
import base64
import urllib.request
from urllib.parse import urlencode
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT = 'NASDAQ_GODZILLA_OMEGA'
REPO = 'gokaydonmez39-jpg/kripto-radar'
SCHEMA = 'NASDAQ_PHOENIX_SENTINEL_V2'
NY = ZoneInfo('America/New_York')
UTC = timezone.utc
SHA = re.compile(r'[a-f0-9]{40}')
# Fixed actions are recommendations, never executable permissions.
ROUTES = {
    'SNAPSHOT': 'RETRY_READ_NEXT_EXISTING_SLOT',
    'GLOBAL_PRICE': 'REQUIRE_C417_AUTHORIZED_EXACT_ASOF_SOURCE',
    'MASTER': 'REQUIRE_EXACT_ASOF_IDENTITY_EVIDENCE',
    'CHAIN': 'USE_EXISTING_CHAIN_CLASSIFIER_NO_DISPATCH',
    'EOD': 'INSPECT_NATURAL_EOD_RECEIPT_AND_FIRST_FAILED_STAGE',
    'READER': 'REQUIRE_PROVIDER_NATURAL_RUN_RECEIPT',
    'NEON': 'REQUIRE_INDEPENDENT_PROVIDER_READBACK',
    'DEVICE': 'REQUIRE_INDEPENDENT_DEVICE_ACK',
    'R7': 'REQUIRE_SCOPED_TRANSPORT_AND_CROSS_STORE_ACCEPTANCE',
}

def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')

def sha(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()

def day(v):
    return type(v) is str and date.fromisoformat(v).isoformat() == v

def strict_count(v):
    return type(v) is int and v >= 0

def classify(observation):
    """Reduce observations from a trusted adapter; never authenticates user-supplied JSON.
    PASS is scoped to independently read provider facts, not full release.
    """
    session = observation['session_et']
    asof = observation['prior_completed_asof_et']
    if not day(session) or not day(asof) or asof >= session:
        raise ValueError('INVALID_SESSION_BINDING')
    snapshot = observation.get('chain')
    head = observation.get('main_sha')
    stable = (observation.get('main_stable') is True and isinstance(head, str)
              and SHA.fullmatch(head) is not None and isinstance(snapshot, dict))
    incidents = []
    gates = {}
    def gate(domain, state, code, facts=None):
        gates[domain] = {'state': state, 'code': code, 'facts': facts or {}}
        if state != 'PASS':
            incidents.append({'incident_id': sha([PROJECT, session, domain, code]),
                              'domain': domain, 'state': state, 'code': code,
                              'scope_session_et': session, 'evidence_asof_et': asof,
                              'recommended_next_action': ROUTES[domain],
                              'authority': 'READ_ONLY', 'auto_repair_executed': False})
    gate('SNAPSHOT', 'PASS' if stable else 'HOLD', 'EXACT_MAIN_PIN' if stable else 'SNAPSHOT_UNVERIFIED')
    if stable:
        bound = (snapshot.get('root_asof_et') == asof and snapshot.get('master_asof_et') == asof
                 and snapshot.get('price_resolver_exact_current') is True
                 and observation.get('price_asof_et') == asof
                 and observation.get('resolver_asof_et') == asof
                 and observation.get('price_consistent') is True)
        unknown = snapshot.get('price_symbol_local_unknown_count')
        blocked = snapshot.get('price_symbol_local_blocked_count')
        # Even zero unknown only proves coverage, never C4.17 or execution entitlement.
        clean = bound and strict_count(unknown) and strict_count(blocked) and unknown == blocked == 0
        gate('GLOBAL_PRICE', 'PASS' if clean else 'HOLD', 'COVERAGE_ONLY' if clean else
             ('PRICE_UNRESOLVED' if bound and strict_count(unknown) and strict_count(blocked) else 'PRICE_BINDING_UNVERIFIED'),
             {'unknown': unknown if strict_count(unknown) else None,
              'blocked': blocked if strict_count(blocked) else None, 'same_asof': bound})
        mc = snapshot.get('master_unknown_count')
        master_ok = snapshot.get('master_asof_et') == asof and strict_count(mc) and mc == 0
        gate('MASTER', 'PASS' if master_ok else 'HOLD', 'IDENTITY_COVERAGE_ONLY' if master_ok else 'MASTER_IDENTITY_UNVERIFIED',
             {'unknown': mc if strict_count(mc) else None})
        issues = snapshot.get('issues')
        safe = (isinstance(issues, list) and all(type(x) is str for x in issues)
                and snapshot.get('status') == 'AUDIT_EXACT_NO_ALPHA_PROMOTION' and not issues
                and snapshot.get('execution') == 'NONE' and snapshot.get('real_money') == 'NO-GO'
                and snapshot.get('unknown_never_pass') is True and bound
                and snapshot.get('canonical_terminal_asof_et') == asof)
        gate('CHAIN', 'PASS' if safe else 'HOLD', 'CHAIN_AUDIT_ONLY' if safe else 'CHAIN_INCIDENTS_OR_STALE',
             {'issues': sorted(set(issues)) if isinstance(issues, list) and all(type(x) is str for x in issues) else []})
    else:
        for domain in ('GLOBAL_PRICE', 'MASTER', 'CHAIN'):
            gate(domain, 'HOLD', 'UPSTREAM_SNAPSHOT_UNVERIFIED')
    eod = observation.get('eod') or {}
    eod_ok = (eod.get('status') == 'PRIMARY_EOD_SIX_JOB_PROVEN_GH_ONLY'
              and eod.get('asof_et') == asof and type(eod.get('run_id')) is int and eod['run_id'] > 0
              and eod.get('source_event') == 'schedule' and eod.get('orders') is False
              and eod.get('ab_release_authorized') is False and eod.get('device_ack') == 'UNKNOWN')
    gate('EOD', 'PASS' if eod_ok else 'HOLD', 'SIX_JOB_GITHUB_ONLY' if eod_ok else 'NATURAL_EOD_UNPROVEN',
         {'run_id': eod.get('run_id') if eod_ok else None, 'scope': 'GH_ONLY',
          'diagnostic': eod.get('diagnostic', 'NONE')})
    # These receipts need independent authenticated adapters that are not yet available.
    for domain, code in [('READER','READER_RECEIPT_UNAVAILABLE'), ('NEON','NEON_READBACK_UNAVAILABLE'),
                         ('DEVICE','DEVICE_ACK_UNAVAILABLE'), ('R7','R7_NATURAL_ACCEPTANCE_UNPROVEN')]:
        gate(domain, 'HOLD', code)
    return {'schema': SCHEMA, 'project': PROJECT, 'session_et': session,
            'prior_completed_asof_et': asof, 'observed_at_utc': observation.get('observed_at_utc'),
            'main_sha': head if stable else None, 'observation_sha256': sha(observation),
            'gates': gates, 'incidents': incidents, 'open_incident_count': len(incidents),
            'full_final': 'HOLD', 'production_release': 'NO-GO', 'execution': 'NONE',
            'real_money': 'NO-GO', 'unknown_never_pass': True, 'external_mutations': 0,
            'auto_repair_executed': False, 'source_provenance': observation.get('provenance', 'UNVERIFIED')}

def session_context(now, calendar):
    """XNAS calendar determines actual market sessions, including holidays and DST."""
    today = now.astimezone(NY).date().isoformat()
    if not calendar.is_session(today):
        return None
    opened = calendar.session_open(today).to_pydatetime().astimezone(UTC)
    if not opened - timedelta(minutes=90) <= now <= opened + timedelta(minutes=45):
        return None
    previous = calendar.previous_session(today).date().isoformat()
    return today, previous

def phase_for_bounds(now, opened, closed):
    """Calendar-relative windows, never fixed Turkish/UTC wall-clock hours."""
    if any(t.tzinfo is None or t.utcoffset() is None for t in (now, opened, closed)):
        raise ValueError('TIMEZONE_REQUIRED')
    now, opened, closed = (t.astimezone(UTC) for t in (now, opened, closed))
    if closed <= opened or closed - opened <= timedelta(minutes=60):
        raise ValueError('SESSION_BOUNDS_INVALID')
    if now < opened - timedelta(minutes=90) or now > closed + timedelta(minutes=150):
        return None
    if now <= opened + timedelta(minutes=45):
        return 'OPENING'
    if now < closed - timedelta(minutes=15):
        return 'INTRADAY'
    if now <= closed + timedelta(minutes=30):
        return 'CLOSING'
    if now < closed + timedelta(minutes=90):
        return 'EOD_WAIT'
    return 'EOD'


def phase_context(now, calendar):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('TIMEZONE_REQUIRED')
    session = now.astimezone(NY).date().isoformat()
    if not calendar.is_session(session):
        return None
    phase = phase_for_bounds(now, calendar.session_open(session).to_pydatetime(),
                             calendar.session_close(session).to_pydatetime())
    if phase is None:
        return None
    return session, calendar.previous_session(session).date().isoformat(), phase


def phase_receipt(session, prior, phase, now):
    return {'schema': SCHEMA, 'project': PROJECT, 'session_et': session,
            'prior_completed_asof_et': prior, 'phase': phase,
            'observed_at_utc': now.astimezone(UTC).isoformat(),
            'full_final': 'HOLD', 'production_release': 'NO-GO',
            'execution': 'NONE', 'real_money': 'NO-GO', 'unknown_never_pass': True,
            'external_mutations': 0, 'auto_repair_executed': False}


def observe_intraday(reader, session, prior, now, expected_head):
    """Light metadata observation, NOT a live market-data or signal receipt."""
    result = phase_receipt(session, prior, 'INTRADAY', now)
    result.update(scope='PRIOR_SESSION_PUBLICATION_METADATA_ONLY',
                  status='INTRADAY_METADATA_HOLD', live_feed_verified=False)
    try:
        stable, _, files, head = reader.snapshot({
            'orchestrator': 'orchestrator_state.json',
            'terminal': 'canonical_current_terminal.json'})
        bound = stable is True and head == expected_head and SHA.fullmatch(head) is not None
        root, terminal = files['orchestrator'], files['terminal']
        result.update(main_sha=head if bound else None, snapshot_bound=bound,
                      root_prior_asof_exact=root.get('asof_et') == prior,
                      terminal_prior_asof_exact=terminal.get('asof_et') == prior,
                      terminal_no_trade=terminal.get('execution') == 'NONE' and terminal.get('real_money') == 'NO-GO')
        if all(result.get(k) is True for k in ('snapshot_bound', 'root_prior_asof_exact',
                                               'terminal_prior_asof_exact', 'terminal_no_trade')):
            result['status'] = 'INTRADAY_METADATA_SCOPED_OK'
    except Exception:
        result['status'] = 'INTRADAY_METADATA_HOLD'
    return result


def observe_current_eod(reader, session, prior, phase, now, calendar, receipt, expected_head):
    """Observe current-session EOD provisionally; never close the original uniqueness gate early."""
    result = phase_receipt(session, prior, phase, now)
    result.update(scope='CURRENT_SESSION_EOD_GITHUB_ONLY', eod_asof_et=session,
                  status='CURRENT_EOD_PENDING_OR_HOLD', eod_window_complete=False,
                  eod_receipt_observed=False, private_sheet_verified=False, device_ack='UNKNOWN')
    try:
        if reader.head() != expected_head:
            result['diagnostic'] = 'SNAPSHOT_UNVERIFIED'
            return result
        witness = audit_prior_eod(session, now, calendar, reader.get, receipt, provisional=True)
        bound = (reader.head() == expected_head and witness.get('asof_et') == session
                 and witness.get('status') == 'PRIMARY_EOD_SIX_JOB_PROVEN_GH_ONLY'
                 and type(witness.get('run_id')) is int and witness['run_id'] > 0
                 and witness.get('source_event') == 'schedule' and witness.get('orders') is False
                 and witness.get('ab_release_authorized') is False and witness.get('device_ack') == 'UNKNOWN')
        if bound:
            result.update(status='CURRENT_EOD_SIX_JOBS_OBSERVED_PROVISIONAL',
                          eod_receipt_observed=True, eod_run_id=witness['run_id'], main_sha=expected_head)
        else:
            result['diagnostic'] = 'EOD_READ_OR_VALIDATION_UNAVAILABLE'
    except Exception as exc:
        allowed = PRIOR_EOD_ERRORS | getattr(receipt, 'PUBLIC_ERRORS', frozenset())
        result['diagnostic'] = str(exc) if str(exc) in allowed else 'EOD_READ_OR_VALIDATION_UNAVAILABLE'
    return result


def unique_json(raw):
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError('DUPLICATE_JSON_KEY')
            out[key] = value
        return out
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda v: (_ for _ in ()).throw(ValueError('NONFINITE_JSON')))

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class GitHubReadOnly:
    """Fixed repository, GET-only, bounded response, no redirected credentials."""
    BASE = 'https://api.github.com/repos/' + REPO
    MAX_BYTES = 8 * 1024 * 1024
    def __init__(self, token):
        self.token = token
        self.opener = urllib.request.build_opener(NoRedirect())
    def get(self, path):
        if not re.fullmatch(r'/(?:branches/main|git/trees/[0-9a-f]{40}\?recursive=1|git/blobs/[0-9a-f]{40}|actions/runs/[1-9][0-9]*(?:/jobs\?per_page=100)?|actions/workflows/xray-personal-477-eod\.yml/runs\?per_page=100&created=[0-9TZ%:A.-]+)', path):
            raise ValueError('UNAUTHORIZED_READ_PATH')
        request = urllib.request.Request(self.BASE + path, method='GET', headers={
            'Authorization': 'Bearer ' + self.token, 'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'NASDAQ-Phoenix-Sentinel'})
        with self.opener.open(request, timeout=12) as response:
            raw = response.read(self.MAX_BYTES + 1)
            if response.status != 200 or len(raw) > self.MAX_BYTES:
                raise RuntimeError('BOUNDED_READ_FAILED')
        return unique_json(raw)
    def head(self):
        ref = self.get('/branches/main')['commit']['sha']
        if not isinstance(ref, str) or SHA.fullmatch(ref) is None:
            raise ValueError('MAIN_SHA_INVALID')
        return ref
    def blob(self, ref):
        body = self.get('/git/blobs/' + ref)
        if body.get('sha') != ref or body.get('encoding') != 'base64':
            raise ValueError('BLOB_IDENTITY_INVALID')
        raw = base64.b64decode(''.join(body['content'].split()), validate=True)
        actual = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        if actual != ref or body.get('size') != len(raw):
            raise ValueError('BLOB_BYTES_MISMATCH')
        return unique_json(raw)
    def snapshot(self, mapping):
        head = self.head()
        tree = self.get('/git/trees/' + head + '?recursive=1')
        if tree.get('truncated') is not False or not isinstance(tree.get('tree'), list):
            raise RuntimeError('TREE_COVERAGE_UNVERIFIED')
        blobs = {r['path']: r['sha'] for r in tree['tree'] if r.get('type') == 'blob'}
        files = {k: self.blob(blobs['nasdaq-xray/' + name]) for k, name in mapping.items()}
        return self.head() == head, blobs, files, head

def price_binding(price, resolver, master, blobs):
    from collections import Counter
    try:
        rows = price['results']
        counts = dict(Counter(r['status'] for r in rows.values()))
        unknowns = sorted(s for s, r in rows.items() if r['status'] == 'UNKNOWN')
        blocked = sorted(s for s, r in rows.items() if r['status'] in ('BLOCK_CURRENT_RUN', 'BLOCK_POST_ASOF_LISTING'))
        return bool(
            price['asof_et'] == resolver['asof_et'] == master['asof_et'] and
            price['source_master_queue_hash'] == resolver['queue_hash'] == master['queue_hash'] and
            price['source_master_count'] == len(rows) == master['queue_total'] and
            set(rows) == set(master['pass_symbols']) and
            counts == price['counts'] == resolver['source_price_counts'] and
            price['unknown_count'] == resolver['price_unknown_count'] == len(unknowns) and
            price['blocked_count'] == resolver['price_blocked_count'] == len(blocked) and
            sorted(price['unknown_symbols']) == sorted(resolver['price_unknown_symbols']) == unknowns and
            sorted(price['blocked_symbols']) == sorted(resolver['price_blocked_symbols']) == blocked and
            resolver['source_price_blob_sha'] == blobs['nasdaq-xray/canonical_current_price_dv30.json'] and
            all(x.get('execution') == 'NONE' and x.get('real_money') == 'NO-GO' and
                x.get('unknown_never_pass') is True for x in (price, resolver, master)))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False

def audit_prior_eod(prior, now, calendar, get, receipt, *, provisional=False):
    """Query the prior XNAS epoch, not a rolling 10-hour preopen lookback.

    The existing canonical six-job validator remains the acceptance authority.
    Reject incomplete collections and all ambiguous natural producers.
    """
    if not day(prior) or not calendar.is_session(prior):
        raise ValueError('PRIOR_EOD_SESSION_INVALID')
    start = calendar.session_close(prior).to_pydatetime().astimezone(UTC) + timedelta(minutes=45)
    end = start + timedelta(hours=10)
    if now < start or (now < end and not provisional):
        raise ValueError('PRIOR_EOD_WINDOW_NOT_COMPLETE')
    utc = lambda t: t.strftime('%Y-%m-%dT%H:%M:%SZ')
    # Provisional current-epoch observations cannot prove future uniqueness.
    query_end = min(now, end) if provisional else end
    query = urlencode({'per_page': 100, 'created': utc(start)+'..'+utc(query_end)})
    runs = get('/actions/workflows/xray-personal-477-eod.yml/runs?'+query)
    if (type(runs) is not dict or type(runs.get('total_count')) is not int
            or type(runs.get('workflow_runs')) is not list
            or runs['total_count'] != len(runs['workflow_runs']) or runs['total_count'] >= 100
            or not all(type(r) is dict for r in runs['workflow_runs'])):
        raise ValueError('PRIOR_EOD_COLLECTION_UNVERIFIED')
    natural = [r for r in runs['workflow_runs'] if r.get('event') == 'schedule' and r.get('head_branch') == 'main']
    if len(natural) != 1:
        raise ValueError('PRIOR_EOD_NATURAL_RUN_NOT_UNIQUE')
    listed = natural[0]
    rid = listed.get('id')
    if type(rid) is not int or rid <= 0:
        raise ValueError('PRIOR_EOD_RUN_ID_INVALID')
    original = get('/actions/runs/'+str(rid))
    if not receipt._same_run_identity(listed, original):
        raise ValueError('PRIOR_EOD_LIST_DETAIL_DRIFT')
    jobs = get('/actions/runs/'+str(rid)+'/jobs?per_page=100')
    return receipt.validate(original, jobs, prior, now)

PRIOR_EOD_ERRORS = frozenset(('PRIOR_EOD_SESSION_INVALID','PRIOR_EOD_WINDOW_NOT_COMPLETE',
    'PRIOR_EOD_COLLECTION_UNVERIFIED','PRIOR_EOD_NATURAL_RUN_NOT_UNIQUE',
    'PRIOR_EOD_RUN_ID_INVALID','PRIOR_EOD_LIST_DETAIL_DRIFT'))

def collect(now):
    """Use only existing repo validators and read-only GitHub calls, no source-provider queries."""
    if (os.getenv('GITHUB_REPOSITORY') != REPO or os.getenv('GITHUB_REF') != 'refs/heads/main'
            or os.getenv('GITHUB_EVENT_NAME') != 'schedule' or os.getenv('GITHUB_RUN_ATTEMPT') != '1'):
        raise RuntimeError('NATURAL_SCHEDULE_CONTEXT_REQUIRED')
    import exchange_calendars as ec
    calendar = ec.get_calendar('XNAS')
    context = phase_context(now, calendar)
    if context is None:
        return {'schema': SCHEMA, 'project': PROJECT, 'status': 'OUTSIDE_SESSION_OBSERVE_ONLY',
                'full_final': 'HOLD', 'execution': 'NONE', 'real_money': 'NO-GO', 'external_mutations': 0}
    session, prior, phase = context
    token = os.getenv('GITHUB_TOKEN', '')
    if not token:
        raise RuntimeError('READ_TOKEN_UNAVAILABLE')
    if not SHA.fullmatch(os.getenv('GITHUB_SHA', '')) or not re.fullmatch(r'[1-9][0-9]*',os.getenv('GITHUB_RUN_ID','')):
        raise RuntimeError('RUN_METADATA_MISSING')
    expected_head = os.environ['GITHUB_SHA']
    def bind_observer(result):
        result['observer_run_id'] = int(os.environ['GITHUB_RUN_ID'])
        result['observer_checkout_sha'] = expected_head
        result['observer_event'] = 'schedule'
        return result
    reader = GitHubReadOnly(token)
    if phase == 'INTRADAY':
        return bind_observer(observe_intraday(reader, session, prior, now, expected_head))
    if phase in ('EOD_WAIT', 'EOD'):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'personal-swing'))
        import fallback_job_receipt as eod
        return bind_observer(observe_current_eod(reader, session, prior, phase, now, calendar, eod, expected_head))
    import github_native_chain_health as health
    # Existing stable snapshot pins all source blobs to one main commit.
    obs = {'session_et': session, 'prior_completed_asof_et': prior,
           'observed_at_utc': now.isoformat(), 'main_stable': False,
           'provenance': 'EXISTING_GITHUB_READONLY_VALIDATORS'}
    try:
        mapping = dict(health.FILES, price='canonical_current_price_dv30.json')
        stable, blobs, objects, head = reader.snapshot(mapping)
        if stable and head == os.getenv('GITHUB_SHA'):
            price = objects['price']
            obs.update(main_stable=True, main_sha=head,
                       chain=health.classify(now, blobs, objects, True),
                       price_asof_et=price.get('asof_et'),
                       resolver_asof_et=objects['resolver'].get('asof_et'),
                       price_consistent=price_binding(price, objects['resolver'], objects['master'], blobs))
    except Exception:
        obs['main_stable'] = False
    # Existing six-job validator: no need to duplicate acceptance logic.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'personal-swing'))
    try:
        import fallback_job_receipt as eod
        obs['eod'] = audit_prior_eod(prior, now, calendar, reader.get, eod)
    except Exception as exc:
        # Fixed reviewed reason codes only; never disclose exception strings.
        allowed = PRIOR_EOD_ERRORS | getattr(locals().get('eod'), 'PUBLIC_ERRORS', frozenset())
        reason = str(exc) if str(exc) in allowed else 'EOD_READ_OR_VALIDATION_UNAVAILABLE'
        obs['eod'] = {'diagnostic': reason}
    # Fence after independent EOD reads, not before only.
    try:
        obs['main_stable'] = obs['main_stable'] and reader.head() == obs.get('main_sha')
    except Exception:
        obs['main_stable'] = False
    result = classify(obs)
    result['phase'] = phase
    result['scope'] = 'PRIOR_COMPLETED_SESSION_FULL_DIAGNOSTIC'
    return bind_observer(result)

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--out', required=True)
    args = p.parse_args()
    try:
        result = collect(datetime.now(UTC))
    except Exception:
        result = {'schema': SCHEMA, 'project': PROJECT, 'status': 'COLLECTOR_HOLD',
                  'full_final': 'HOLD', 'execution': 'NONE', 'real_money': 'NO-GO', 'external_mutations': 0}
    # Local artifact only; no public log containing private data or secret.
    Path(args.out).write_bytes(canonical(result) + b'\n')
    print('PHOENIX_SENTINEL=' + result.get('status', result['full_final']))
    # Canonical public operational counts, fixed reason codes only; no source rows.
    # Keep logs as existing workflow receipts instead of paid artifact/cache storage.
    print('PHOENIX_RECEIPT_SHA256='+sha(result))
    print('PHOENIX_RECEIPT_JSON='+canonical(result).decode('utf-8'))

if __name__ == '__main__':
    main()

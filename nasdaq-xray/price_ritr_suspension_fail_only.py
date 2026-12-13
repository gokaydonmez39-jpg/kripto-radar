#!/usr/bin/env python3
"""Review candidate: exact-ASOF RITR Nasdaq suspension, negative-only.

SEC-filed issuer notice (Dec 7 2026) confirms Nasdaq suspension from
Sep 17 opening through Dec 8 opening. Independent interactive SIP observation
for Dec 11 returned only Dec 8-11. No vendor OHLCV is persisted here.
No network, no new PASS, no order authority, no cross-ASOF replay.
"""
from copy import deepcopy

ASOF = '2026-12-11'
QUEUE_HASH = 'e0f0f4f1d417cc50e7efeaf58f3828b16b188f3284cd39e311c442f9e08abde1'
REQUEST_BLOB = '43dd717550b2fd9d611952e8106150ce52f5ab65'
EXPECTED = tuple('2026-10-30 2026-11-02 2026-11-03 2026-11-04 2026-11-05 2026-11-06 2026-11-09 2026-11-10 2026-11-11 2026-11-12 2026-11-13 2026-11-16 2026-11-17 2026-11-18 2026-11-19 2026-11-20 2026-11-23 2026-11-24 2026-11-25 2026-11-27 2026-11-30 2026-12-01 2026-12-02 2026-12-03 2026-12-04 2026-12-07 2026-12-08 2026-12-09 2026-12-10 2026-12-11'.split())
SUSPENDED_FROM = '2026-09-17'
RESUMED = '2026-12-08'
OBSERVED = ('2026-12-08','2026-12-09','2026-12-10','2026-12-11')
SEC_SOURCE = 'https://www.sec.gov/Archives/edgar/data/1951229/000121390026127057/ea0314665-6k_reitar.htm'
SEC_PRIOR = 'https://www.sec.gov/Archives/edgar/data/1951229/000121390026100503/ea0305520-6k_reitar.htm'
NASDAQ_SOURCE = 'https://www.nasdaqtrader.com/Trader.aspx?from=05%2F21%2F2024&id=nasdaq-security-status-updates&page=325'

def evaluate(row, asof, dates, queue_hash):
    if asof != ASOF or queue_hash != QUEUE_HASH or not isinstance(dates, (list,tuple)) or tuple(dates) != EXPECTED:
        return None
    if not isinstance(row, dict) or row.get('status') not in {'UNKNOWN','BLOCK_CURRENT_RUN'}:
        return None
    missing = tuple(d for d in EXPECTED if SUSPENDED_FROM <= d < RESUMED)
    possible = tuple(d for d in EXPECTED if d not in missing)
    if len(missing) != 26 or possible != OBSERVED:
        return None
    info = row.get('info') or {}
    if not isinstance(info,dict): return None
    # Contradictory provider observations must remain unresolved.
    if 'missing_sessions' in info and info['missing_sessions'] != list(missing): return None
    if 'observed_usable_sessions' in info and info['observed_usable_sessions'] != len(OBSERVED): return None
    if 'known_session_count' in info and info['known_session_count'] != len(OBSERVED): return None
    if 'no_synthetic_bar' in info and info['no_synthetic_bar'] is not True: return None
    # An active halt is not asserted after resumption. Preserve unrelated blocks.
    if row['status']=='BLOCK_CURRENT_RUN' and info.get('missing_sessions')!=list(missing): return None
    if row['status']=='UNKNOWN' and info.get('reason')!='AUTHENTICATED_SIP_RESOLVER_BRIDGE_REQUIRED': return None
    return {'schema':'XRAY_PRICE_RITR_20261211_SUSPENSION_FAIL_ONLY_V1',
            'reason':'OFFICIAL_NASDAQ_SUSPENSION_EXACT30_INSUFFICIENT_SESSIONS',
            'proof':'SEC_FILED_NASDAQ_SUSPENSION_INTERVAL_PLUS_SAME_ASOF_SIP_SESSION_DATES',
            'source':'SEC_PRIMARY','source_url':SEC_SOURCE,'prior_source_url':SEC_PRIOR,
            'nasdaq_reference_url':NASDAQ_SOURCE,'asof_et':ASOF,'symbol':'RITR',
            'source_request_git_blob_sha':REQUEST_BLOB,'source_queue_hash':QUEUE_HASH,
            'suspension_start_inclusive':SUSPENDED_FROM,'resumption_date':RESUMED,
            'expected_session_count':30,'max_possible_completed_sessions':4,
            'observed_usable_sessions':4,'observed_sessions':list(OBSERVED),'missing_sessions':list(missing),
            'sip_observation_scope':'INTERACTIVE_CONNECTOR_DATE_COVERAGE_ONLY',
            'no_synthetic_bar':True,'decision_direction':'FAIL_ONLY_NEVER_PASS',
            'execution':'NONE','real_money':'NO-GO','alpha_authority':False,'unknown_never_pass':True}

def apply_to_results(results, asof, dates, queue_hash):
    if not isinstance(results,dict): return []
    proof=evaluate(results.get('RITR'),asof,dates,queue_hash)
    if proof is None: return []
    results['RITR']={'status':'FAIL_DV30_INSUFFICIENT_SESSIONS','info':proof,
                     'provenance':'EXACT_20261211_OFFICIAL_RITR_SUSPENSION_FAIL_ONLY'}
    return ['RITR']

def selftest():
    row={'status':'UNKNOWN','info':{'reason':'AUTHENTICATED_SIP_RESOLVER_BRIDGE_REQUIRED'}}
    other={'status':'PASS_PRICE_DV30'}
    def require(ok,name):
        if not ok: raise RuntimeError(name)
    proof=evaluate(row,ASOF,EXPECTED,QUEUE_HASH)
    require(proof and len(proof['missing_sessions'])==26 and proof['observed_usable_sessions']==4,'VALID_SCOPE')
    require(evaluate(row,'2026-12-14',EXPECTED,QUEUE_HASH) is None,'ASOF_DRIFT')
    require(evaluate(row,ASOF,EXPECTED,'0'*64) is None,'QUEUE_DRIFT')
    require(evaluate(row,ASOF,EXPECTED[:-1],QUEUE_HASH) is None,'DATE_SCOPE')
    for st in ('PASS_PRICE_DV30','FAIL_PRICE','FAIL_DV30','FAIL_DV30_INSUFFICIENT_SESSIONS'):
        require(evaluate({'status':st},ASOF,EXPECTED,QUEUE_HASH) is None,'TERMINAL_OVERWRITE_'+st)
    require(evaluate({'status':'UNKNOWN','info':{'reason':'AUTHENTICATED_SIP_RESOLVER_BRIDGE_REQUIRED','known_session_count':30}},ASOF,EXPECTED,QUEUE_HASH) is None,'CONTRADICTORY_DATA')
    require(evaluate({'status':'BLOCK_CURRENT_RUN','info':{'missing_sessions':[]}},ASOF,EXPECTED,QUEUE_HASH) is None,'UNRELATED_BLOCK')
    require(evaluate({'status':'BLOCK_CURRENT_RUN','info':{'missing_sessions':proof['missing_sessions'],'observed_usable_sessions':4,'no_synthetic_bar':True}},ASOF,EXPECTED,QUEUE_HASH) is not None,'CORROBORATED_BLOCK')
    results={'RITR':deepcopy(row),'AAPL':deepcopy(other)}
    require(apply_to_results(results,ASOF,EXPECTED,QUEUE_HASH)==['RITR'] and results['AAPL']==other and results['RITR']['status']=='FAIL_DV30_INSUFFICIENT_SESSIONS','APPLY_ISOLATION')
    require(apply_to_results(results,ASOF,EXPECTED,QUEUE_HASH)==[],'IDEMPOTENCE')
    print('RITR_TARGETED_LOCAL_13_OF_13_PASS | PRODUCTION_NOT_RUN')

if __name__=='__main__':
    import sys
    if sys.argv[1:] != ['--selftest']: raise SystemExit('Review-only: --selftest')
    selftest()

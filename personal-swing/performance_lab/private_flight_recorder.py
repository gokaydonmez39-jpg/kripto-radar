"""XRAY A21 private flight recorder: READ-ONLY Sheet→outbox reliability proof.

No signal decisions, broker calls, Sheet changes, mobile notifications or device
ACK inference. Real operational status is based on exact private row readback.
Public GitHub logs expose aggregate counters only, never identities or prices.
"""
from __future__ import annotations
from decimal import Decimal, InvalidOperation
import json
import os
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from private_sheet_writer import (CANDIDATE_HEADER, SCAN_HEADER,
                                  canonical_natural_scan_source, VERIFIED_RUN_URL)
from private_lifecycle import ALERT_HEADER, EVENT_PENDING
from alert_ledger_contract import TYPES as REVIEWED_EVENT_CODES, QUARANTINED, SUPPRESSED
from performance_lab.private_performance_adapter import PrivateSheetReadOnly, _fingerprints
import daily_job
import runner

CANDIDATE_KEY = re.compile(r'^([0-9]{4}-[0-9]{2}-[0-9]{2})\|([A-Z][A-Z0-9.]{0,15})$')
PENDING = frozenset((EVENT_PENDING, 'ALERT_REQUESTED_NOT_DEVICE_ACK'))
UNKNOWN = 'DELIVERY_UNKNOWN_REVIEW_REQUIRED'
USER_ATTESTED = 'DEVICE_ACK_USER_ATTESTED'
EVENT_CODES = REVIEWED_EVENT_CODES
# Warning codes must not be promoted to terminal outcomes.
TERMINAL_CODES = frozenset((
    'STOP_TOUCHED', 'TARGET_TOUCHED',
    'BOTH_TOUCHED_STOP_FIRST_AMBIGUOUS', 'TIME_EXIT_AT_CLOSE',
    'GAP_BELOW_STOP',
    # Non-price issuer termination. No realized P&L or IEX close is implied.
    'CORPORATE_ACTION_REVIEW'
))
MAX_ROWS = 1000
# Explicitly reviewed, immutable PIT handoff receipts. The official Nasdaq
# INDV→SUPN change takes effect 2026-11-03; no data, prior AL levels or
# historical row is modified. Do not grant generic permission for new SHA
# changes: they require a separate reviewed migration.
PIT_CUTOVER = '2026-11-03'
PIT_PRE_CUTOVER_SHA = (
    '420025dd5b83b59fedd3d9af4332471fee731aedfaacb616ce80ca473bef6745',
    'd7d119c2125d75981f86850c2283973b2a70b5a2aa6aa638600a60f5039969c8',
)
PIT_POST_CUTOVER_SHA = (
    '4045849b129e74a600982db512f2e5ad5343a960544476721ca552544f328a20',
    'c8fc8877aa0a9e55a8e1b9707886c17210e3859fc91f896af90a26b4a98c134e',
)
# Independently verified 2026-11-05 22:17Z code-only corporate action fix
# (engine.py Alpaca IEX bars REST asof=asof), and its exact SHA-256
# over engine.py + runner.py + requirements.txt + immutable feed policy.
# Historical 3-5 Nov signals keep the older hash; no sheet rewrite allowed.
PIT_ASOF_PIN_CUTOVER = '2026-11-06'
PIT_ASOF_PIN_SHA = (
    '4045849b129e74a600982db512f2e5ad5343a960544476721ca552544f328a20',
    'c13c5a7ad14c1753d044f2392f37c6fdf7cd5e11f6c2edd3954902aa0716056b',
)

# Owner-reviewed FORWARD ONLY independent issuer replacement:
# ROKU last trade 6 Nov, no ROKU 9 Nov bar, static history preserved.
# No 9 Nov EOD backfill, no ROKU→GNTX price-history concatenation.
# Public checksums from PR CI 42779376842 (52/52 IEX rows GNTX verified).
PIT_ROKU_REPLACEMENT_CUTOVER = '2026-11-10'
PIT_ROKU_REPLACEMENT_SHA = (
    '3d1d226e2ef511570b2abd57e59c74d2c2156e6eed9baf4a08b8d3df82223060',
    '0c137ecbdaf0eb68dbab3a642cfd501e4af61641b52367607fe616713af32523',
)

# Reviewed security-only IEX UTC-session normalization. Forward-only from the
# first eligible natural XNAS EOD after PR #494; immutable prior receipts.
PIT_IEX_UTC_CODE_CUTOVER = '2026-11-23'
PIT_IEX_UTC_CODE_SHA = (
    '3d1d226e2ef511570b2abd57e59c74d2c2156e6eed9baf4a08b8d3df82223060',
    'cac4dd7b729e23cd4f6e4c181f569ef286858c1473217e46358202f595f7723c',
)

# Owner-reviewed checkpoint identity fix (PR #648). First eligible new
# natural session is 7 Dec 2026. Prior receipts retain their exact hashes.
# A later, unreviewed policy hash is never accepted automatically.
PIT_CHECKPOINT_IDENTITY_CUTOVER = '2026-12-07'
PIT_CHECKPOINT_IDENTITY_SHA = (
    '3d1d226e2ef511570b2abd57e59c74d2c2156e6eed9baf4a08b8d3df82223060',
    '1d7bace2fca8f60bf74656c5818fe10a27e35c10bf2b261d1f090e046e355ff4',
)


# P0-B candidate: forward-only epoch. Date is provisional until the actual
# first eligible natural session is reviewed at release; never backdate.
PIT_P0B_CUTOVER = '2026-12-14'
PIT_P0B_SHA = (PIT_CHECKPOINT_IDENTITY_SHA[0],
              'df438deefba671da0c116a8c5fa62c258bde76e00c2a04c41694b2ceea1e0415')


# Owner-approved forward-only delisting; P0B historic constants retained.
PIT_TECH_CUTOVER='2026-12-14'
PIT_TECH_SHA=('ea92c3221c1451e30d07ca091503883d10e6926bb308d627820dcaf2273d105f','2eee31d06e4852e4386cfde399766de0558c5b000417957ebbe36e1993b8ed26')

class FlightRecorderBlocked(ValueError):
    pass


def need(ok, reason):
    if not ok:
        raise FlightRecorderBlocked(reason)


def rows(values, header):
    need(type(values) is list and 1 <= len(values) <= MAX_ROWS,
         'FLIGHT_TABLE_MISSING_OR_TOO_LARGE')
    need(tuple(values[0]) == header, 'FLIGHT_HEADER_DRIFT')
    return [list(row) for row in values[1:]
            if row and any(str(cell).strip() for cell in row)]


def value(row, idx):
    return str(row[idx]).strip() if len(row) > idx else ''


def price(text):
    need(bool(re.fullmatch(r'[0-9]+(?:[,.][0-9]+)?', text)),
         'FLIGHT_LEVEL_NOT_VALID')
    try:
        v = Decimal(text.replace(',', '.'))
    except InvalidOperation:
        raise FlightRecorderBlocked('FLIGHT_LEVEL_NOT_VALID') from None
    need(v.is_finite() and v > 0, 'FLIGHT_LEVEL_NOT_VALID')
    return v



def _is_reviewed_closed_gild_non_emitting(row, owner, start, symbol,
                                         event_day, cutoff, terminal):
    """Exact historic GILD 30 Oct non-emitting warning; NEVER an alert release.

    Independent pinned IEX 52-session checks verified 29 Oct first breakout
    close 165.58 > prior52 high 160.83. The 30 Oct higher high was a
    continuation of the SAME open episode, not a new first-breakout alert.
    This exception applies ONLY to a fully closed episode and to an
    unchanged, explicitly non-emitted original Sheet quarantine. Missing
    or modified evidence stays unresolved HOLD. No Sheets mutation.
    """
    if (cutoff < '2026-11-23' or
            owner != '2026-10-29|GILD' or
            start != '2026-10-29' or symbol != 'GILD' or
            event_day != '2026-10-30' or
            value(row,0) !=
                '2026-10-29|GILD|2026-10-30|NEW_52_SESSION_HIGH|1' or
            value(row,5) != 'NEW_52_SESSION_HIGH' or
            value(row,6) != 'ÖNEMLİ' or
            value(row,17) != QUARANTINED or
            value(row,18) != '2026-10-31 00:00:11 TRT' or
            value(row,16) != '' or
            terminal !=
                '2026-10-29|GILD|2026-11-19|TIME_EXIT_AT_CLOSE|1'):
        return False
    if (value(row,7) != '170.95' or
            value(row,8) != '157.447' or
            value(row,9) != '181.846'):
        return False
    note=value(row,19)
    return (
        '29 Ekim AL barında GILD close 165.58 > önceki52 tepe 160.83' in note and
        '30 Ekim de eşik üzerinde devam ediyor' in note and
        'İlk eşik geçişi değil' in note and
        'NEW_52_SESSION_HIGH kullanıcı alarmı FAIL_CLOSED' in note and
        'DATA_DISPUTE_REVIEW_REQUIRED. Mesaj oluşturulmadı.' in note
    )


def inspect(candidate_table, scan_table, event_table, panel_table, *, expected_asof=None):
    """No writes. Delivery ACK is NEVER accepted from a Sheet status."""
    candidates = rows(candidate_table, CANDIDATE_HEADER)
    scans = rows(scan_table, SCAN_HEADER)
    alerts = rows(event_table, ALERT_HEADER)
    need(scans, 'FLIGHT_NO_SCAN')
    days = [value(s,0) for s in scans]
    need(days == sorted(set(days)), 'FLIGHT_SCAN_DATE_ORDER_OR_DUPLICATE')
    last = scans[-1]
    n=str(runner.scope_size(days[-1]))
    # Scan log's 477/477/477/0 final is the only known production witness.
    need(all(value(last, i) == n for i,n in
             ((2,n),(3,n),(4,n),(5,'0'))) and
         value(last, 6).upper() == 'TRUE', 'FLIGHT_SCAN_NOT_FULL_FINAL')
    cutoff = days[-1]
    if expected_asof is not None:
        need(cutoff == expected_asof, 'FLIGHT_EXPECTED_COMPLETED_EOD_MISSING')
    # Only source- and algorithm-fingerprint-matched production days must
    # receive complete AL outbox rows. SHA-free pre-handoff historical
    # observations remain explicitly unproven, not silently invented.
    issuance_fingerprints = {value(scan,0): _fingerprints(value(scan,9))
                             for scan in scans}
    latest_fp = issuance_fingerprints[cutoff]
    need(latest_fp is not None, 'FLIGHT_CURRENT_SCAN_SHA_MISSING')
    # The 9 Nov ROKU delisting scan failed (476/477); it is never a
    # successful receipt. Corporate-action event day 9 Nov is still valid.
    need('2026-11-09' not in days, 'FLIGHT_FAILED_EPOCH_REPLAY')
    # Date chooses the reviewed cohort; a stale or uniformly forged SHA
    # cannot choose a legacy branch and self-authorize after the cutover.
    if cutoff < PIT_CHECKPOINT_IDENTITY_CUTOVER:
        need(latest_fp != PIT_CHECKPOINT_IDENTITY_SHA,
             'FLIGHT_HISTORICAL_ISSUANCE_SHA_DRIFT')
    if cutoff >= PIT_TECH_CUTOVER:
        need(latest_fp == PIT_TECH_SHA,
             'FLIGHT_HISTORICAL_ISSUANCE_SHA_DRIFT')
    elif cutoff >= PIT_P0B_CUTOVER:
        need(latest_fp == PIT_P0B_SHA,
             'FLIGHT_HISTORICAL_ISSUANCE_SHA_DRIFT')
    elif cutoff >= PIT_CHECKPOINT_IDENTITY_CUTOVER:
        need(latest_fp == PIT_CHECKPOINT_IDENTITY_SHA,
             'FLIGHT_HISTORICAL_ISSUANCE_SHA_DRIFT')
    elif cutoff >= PIT_IEX_UTC_CODE_CUTOVER:
        need(latest_fp == PIT_IEX_UTC_CODE_SHA,
             'FLIGHT_HISTORICAL_ISSUANCE_SHA_DRIFT')
    elif cutoff >= PIT_ROKU_REPLACEMENT_CUTOVER:
        need(latest_fp == PIT_ROKU_REPLACEMENT_SHA,
             'FLIGHT_HISTORICAL_ISSUANCE_SHA_DRIFT')
    else:
        need(latest_fp != PIT_ROKU_REPLACEMENT_SHA and
             latest_fp != PIT_IEX_UTC_CODE_SHA,
             'FLIGHT_HISTORICAL_ISSUANCE_SHA_DRIFT')
    verified_days = set()
    for scan in scans:
        day = value(scan,0)
        note = value(scan,9)
        fp = issuance_fingerprints[day]
        if day < PIT_P0B_CUTOVER and fp is not None:
            need(fp[1] not in (PIT_P0B_SHA[1],PIT_TECH_SHA[1]),
                 'FLIGHT_HISTORICAL_ISSUANCE_SHA_DRIFT')
        if day >= PIT_CHECKPOINT_IDENTITY_CUTOVER:
            epoch_fp = (PIT_TECH_SHA if day >= PIT_TECH_CUTOVER else
                        PIT_P0B_SHA if day >= PIT_P0B_CUTOVER else PIT_CHECKPOINT_IDENTITY_SHA)
            need(fp == epoch_fp,
                 'FLIGHT_HISTORICAL_ISSUANCE_SHA_DRIFT')
            need(canonical_natural_scan_source(scan) and
                 VERIFIED_RUN_URL.fullmatch(value(scan,8)) is not None,
                 'FLIGHT_CHECKPOINT_EPOCH_NON_NATURAL_SOURCE')
            need(all(value(scan,i)==n for i,n in
                     ((2,str(runner.scope_size(day))),(3,str(runner.scope_size(day))),(4,str(runner.scope_size(day))),(5,'0'))) and
                 value(scan,6).upper()=='TRUE',
                 'FLIGHT_CHECKPOINT_EPOCH_NOT_FULL_FINAL')
        if fp is None:
            need('scopeSHA=' not in note and 'algorithmSHA=' not in note,
                 'FLIGHT_PARTIAL_SHA_PROVENANCE')
            continue
        # Before the reviewed Nasdaq PIT cutover, provenance must match
        # the exact pre-cutover receipt; afterwards it must match the
        # currently verified post-cutover receipt. No arbitrary historical
        # SHA drift is permitted, even after a new code deployment.
        # The latest date and fingerprint MUST attest to the chosen cohort.
        if cutoff >= PIT_CHECKPOINT_IDENTITY_CUTOVER:
            if day < PIT_CUTOVER:
                permitted_fp = PIT_PRE_CUTOVER_SHA
            elif day < PIT_ASOF_PIN_CUTOVER:
                permitted_fp = PIT_POST_CUTOVER_SHA
            elif day < PIT_ROKU_REPLACEMENT_CUTOVER:
                permitted_fp = PIT_ASOF_PIN_SHA
            elif day < PIT_IEX_UTC_CODE_CUTOVER:
                permitted_fp = PIT_ROKU_REPLACEMENT_SHA
            elif day < PIT_CHECKPOINT_IDENTITY_CUTOVER:
                permitted_fp = PIT_IEX_UTC_CODE_SHA
            elif day < PIT_P0B_CUTOVER:
                permitted_fp = PIT_CHECKPOINT_IDENTITY_SHA
            else:
                permitted_fp = PIT_TECH_SHA if day >= PIT_TECH_CUTOVER else PIT_P0B_SHA
        elif (cutoff >= PIT_IEX_UTC_CODE_CUTOVER and
                latest_fp == PIT_IEX_UTC_CODE_SHA):
            if day < PIT_CUTOVER:
                permitted_fp = PIT_PRE_CUTOVER_SHA
            elif day < PIT_ASOF_PIN_CUTOVER:
                permitted_fp = PIT_POST_CUTOVER_SHA
            elif day < PIT_ROKU_REPLACEMENT_CUTOVER:
                permitted_fp = PIT_ASOF_PIN_SHA
            elif day < PIT_IEX_UTC_CODE_CUTOVER:
                permitted_fp = PIT_ROKU_REPLACEMENT_SHA
            else:
                permitted_fp = PIT_IEX_UTC_CODE_SHA
        elif (cutoff >= PIT_ROKU_REPLACEMENT_CUTOVER and
                latest_fp == PIT_ROKU_REPLACEMENT_SHA):
            if day < PIT_CUTOVER:
                permitted_fp = PIT_PRE_CUTOVER_SHA
            elif day < PIT_ASOF_PIN_CUTOVER:
                permitted_fp = PIT_POST_CUTOVER_SHA
            elif day < PIT_ROKU_REPLACEMENT_CUTOVER:
                permitted_fp = PIT_ASOF_PIN_SHA
            else:
                permitted_fp = PIT_ROKU_REPLACEMENT_SHA
        elif cutoff >= PIT_ASOF_PIN_CUTOVER and latest_fp == PIT_ASOF_PIN_SHA:
            if day < PIT_CUTOVER:
                permitted_fp = PIT_PRE_CUTOVER_SHA
            elif day < PIT_ASOF_PIN_CUTOVER:
                permitted_fp = PIT_POST_CUTOVER_SHA
            else:
                permitted_fp = PIT_ASOF_PIN_SHA
        elif cutoff >= PIT_CUTOVER and latest_fp == PIT_POST_CUTOVER_SHA:
            permitted_fp = (
                PIT_PRE_CUTOVER_SHA if day < PIT_CUTOVER
                else PIT_POST_CUTOVER_SHA
            )
        else:
            # Unknown, backdated or unreviewed cutover is never autoaccepted.
            permitted_fp = latest_fp
        need(fp == permitted_fp, 'FLIGHT_HISTORICAL_ISSUANCE_SHA_DRIFT')
        verified_days.add(day)
    verified_episode_keys = {day: [] for day in verified_days}
    terminal_expected = set()
    closed_terminal_by_owner = {}
    suppressed_terminal_by_owner = set()
    keys = set()
    episodes = {}
    # Historical (start, end): a prior episode may be closed NOW but must
    # have been active when a later AL was suppressed. None=end still open.
    episode_windows = {}
    open_n = closed_n = 0
    for row in candidates:
        key = value(row,0)
        match = CANDIDATE_KEY.fullmatch(key)
        need(match is not None and key not in keys, 'FLIGHT_BAD_OR_DUPLICATE_EPISODE')
        start, symbol = match.groups()
        need(start == value(row,1) and symbol == value(row,2) and
             start <= cutoff and start in days, 'FLIGHT_EPISODE_NOT_LINKED_TO_SCAN')
        need(len(row) >= 13, 'FLIGHT_EPISODE_INCOMPLETE')
        close, stop, target = (price(value(row,i)) for i in (4,5,6))
        need(stop < close < target, 'FLIGHT_EPISODE_LEVEL_GEOMETRY')
        status = value(row,7)
        if status.startswith('AÇIK • '):
            need(re.fullmatch(r'AÇIK • (?:[0-9]|1[0-5])/15 SEANS',status)
                 is not None, 'FLIGHT_BAD_OPEN_STATUS')
            open_n += 1
        elif status.startswith('KAPALI • '):
            need(value(row,8) != '' and value(row,9) != '',
                 'FLIGHT_CLOSED_MISSING_EVIDENCE')
            closed_n += 1
            terminal_day, terminal_kind = value(row,8), value(row,9)
            need(start <= terminal_day <= cutoff and terminal_kind in TERMINAL_CODES,
                 'FLIGHT_TERMINAL_EVENT_INVALID')
            if terminal_kind == 'CORPORATE_ACTION_REVIEW':
                need(symbol == 'ROKU' and start <= '2026-11-06' and
                     terminal_day == '2026-11-09' and cutoff >= '2026-11-10' and
                     value(row,10) == '' and
                     re.fullmatch(r'KAPALI • CORPORATE_ACTION_REVIEW • (?:[0-9]|1[0-4])/15 SEANS',
                                  status) is not None,
                     'FLIGHT_CORPORATE_ACTION_EPISODE_INVALID')
            terminal_id=f'{key}|{terminal_day}|{terminal_kind}|1'
            terminal_expected.add(terminal_id)
            closed_terminal_by_owner[key] = terminal_id
        else:
            raise FlightRecorderBlocked('FLIGHT_UNKNOWN_EPISODE_STATUS')
        keys.add(key)
        episodes[key] = (start,symbol,stop,target)
        episode_windows.setdefault(symbol, []).append(
            (start, terminal_day if key in closed_terminal_by_owner else None))
        if start in verified_days:
            verified_episode_keys[start].append(key)
    event_keys = set()
    gap_event_owner_days = []
    pending = 0
    unknown_delivery = 0
    user_attested_status_rows = 0
    explicit_unknown_status_rows = 0
    quarantined_events = 0
    reviewed_historical_non_emitting_events = 0
    suppressed_active_al = 0
    for row in alerts:
        need(len(row) >= 18, 'FLIGHT_EVENT_INCOMPLETE')
        eventkey = value(row,0)
        need(eventkey and eventkey not in event_keys, 'FLIGHT_DUPLICATE_EVENT')
        owner = value(row,1)
        need(owner in episodes, 'FLIGHT_ORPHAN_EVENT')
        start,symbol,stop,target = episodes[owner]
        event_day, code = value(row,4), value(row,5)
        need(value(row,2)==start and value(row,3)==symbol and
             start <= event_day <= cutoff and code in EVENT_CODES,
             'FLIGHT_EVENT_WRONG_EPISODE_OR_DAY')
        need(eventkey == f'{owner}|{event_day}|{code}|1',
             'FLIGHT_EVENT_DEDUP_KEY_INVALID')
        need(price(value(row,8)) == stop and price(value(row,9)) == target,
             'FLIGHT_ORIGINAL_LEVELS_CHANGED')
        if code == 'CORPORATE_ACTION_REVIEW':
            need(symbol == 'ROKU' and start <= '2026-11-06' and
                 event_day == '2026-11-09' and cutoff >= '2026-11-10' and
                 closed_terminal_by_owner.get(owner) == eventkey and
                 value(row,6) == 'KURUMSAL_ISLEM' and value(row,7) == '' and
                 'https://www.nasdaqtrader.com/TraderNews.aspx?id=eca2026-806'
                 in value(row,19),
                 'FLIGHT_CORPORATE_ACTION_EVENT_INVALID')
        status = value(row,17)
        # A reviewed immutable quarantine must never be transformed into
        # an ordinary PENDING/REQUESTED delivery status by a Sheet edit.
        if (eventkey ==
                '2026-10-29|GILD|2026-10-30|NEW_52_SESSION_HIGH|1' and
                status != QUARANTINED):
            raise FlightRecorderBlocked('FLIGHT_REVIEWED_GILD_STATUS_DRIFT')
        if status in PENDING:
            pending += 1
        elif status == USER_ATTESTED:
            # A Sheet user-attested label is not independent platform/device ACK.
            user_attested_status_rows += 1
            pending += 1
        elif status == UNKNOWN:
            explicit_unknown_status_rows += 1
            pending += 1
        elif status == QUARANTINED and code == 'NEW_52_SESSION_HIGH':
            # ALL original quarantines remain recorded as quarantines.
            # One exact independently reviewed closed historical GILD
            # continuation is non-emitting but no longer blocks all FUTURE
            # genuine EODs. Nothing changes the original private Sheet row.
            quarantined_events += 1
            if _is_reviewed_closed_gild_non_emitting(
                    row,owner,start,symbol,event_day,cutoff,
                    closed_terminal_by_owner.get(owner)):
                reviewed_historical_non_emitting_events += 1
        elif status == SUPPRESSED and code == 'AL_NEW_EPISODE':
            # An older episode can have closed AFTER this AL, yet still was
            # live at the decision date. Do not demand a second STOP alert
            # for an AL suppressed on that historical overlapping episode.
            # Production evaluates AL before lifecycle closes the session.
            # A same-session closure proves overlap only with a valid prior
            # episode and its exact terminal event, independently validated
            # below. Never treat a closed-before-start episode as active.
            same_session_witness = False
            for prior in candidates:
                if value(prior,2) != symbol or value(prior,1) >= start:
                    continue
                if value(prior,8) != start:
                    continue
                kind = value(prior,9)
                match = re.fullmatch(
                    r'KAPALI • ([A-Z_]+) • ([0-9]|1[0-5])/15 SEANS',
                    value(prior,7))
                if (match is None or match.group(1) != kind
                        or not 1 <= int(match.group(2)) <= 15
                        or kind not in TERMINAL_CODES
                        or kind in ('GAP_BELOW_STOP', 'CORPORATE_ACTION_REVIEW')
                        or (kind == 'TIME_EXIT_AT_CLOSE' and int(match.group(2)) != 15)):
                    continue
                terminal_key = closed_terminal_by_owner.get(value(prior,0))
                if terminal_key and any(
                        value(w,0) == terminal_key and value(w,1) == value(prior,0)
                        and value(w,4) == start and value(w,5) == kind
                        and value(w,17) in PENDING | {UNKNOWN, USER_ATTESTED}
                        for w in alerts):
                    same_session_witness = True
                    break
            need(event_day == start and (same_session_witness or any(
                old_start < start and (end is None or end > start)
                for old_start,end in episode_windows.get(symbol, []))),
                'FLIGHT_SUPPRESSION_WITHOUT_PRIOR_ACTIVE_EPISODE')
            suppressed_active_al += 1
            if owner in closed_terminal_by_owner:
                suppressed_terminal_by_owner.add(closed_terminal_by_owner[owner])
        else:
            # Arbitrary DELIVERY claims and unrecognized states are forbidden.
            unknown_delivery += 1
        event_keys.add(eventkey)
        if code == 'GAP_BELOW_STOP':
            gap_event_owner_days.append((owner,event_day))
    # GAP_BELOW_STOP is an annotation on a genuine stop touch, not a
    # standalone terminal. A lone gap event must never become a valid exit.
    for owner,event_day in gap_event_owner_days:
        need(f'{owner}|{event_day}|STOP_TOUCHED|1' in event_keys,
             'FLIGHT_UNPAIRED_GAP_STOP_EVENT')
    need(unknown_delivery == 0, 'FLIGHT_UNATTESTED_DELIVERY_STATE')
    for scan in scans:
        day = value(scan,0)
        if day not in verified_days:
            continue
        new_count = value(scan,7)
        need(re.fullmatch(r'(?:0|[1-9][0-9]*)', new_count) is not None,
             'FLIGHT_NEW_AL_COUNT_NONINTEGER')
        need(len(verified_episode_keys[day]) == int(new_count),
             'FLIGHT_SCAN_AL_CANDIDATE_COUNT_MISMATCH')
    required_terminal = terminal_expected - suppressed_terminal_by_owner
    need(required_terminal <= event_keys, 'FLIGHT_MISSING_TERMINAL_EVENT')
    missing_current = 0
    missing_prior = 0
    confirmed_al = 0
    for day, candidate_keys in verified_episode_keys.items():
        for key in candidate_keys:
            event_key = f'{key}|{day}|AL_NEW_EPISODE|1'
            if event_key in event_keys:
                confirmed_al += 1
            elif day == cutoff:
                # Expected while the existing hourly notification task has
                # not yet visited the freshly completed production EOD.
                missing_current += 1
            else:
                missing_prior += 1
    need(missing_prior == 0, 'FLIGHT_SILENT_MISSING_PRIOR_AL_EVENT')
    panel_last = ''
    if isinstance(panel_table,list):
        for row in panel_table:
            if value(row,0) == 'Son doğrulanmış tarama seansı':
                panel_last = value(row,1)
                break
    panel_stale = bool(panel_last) and panel_last != cutoff
    unresolved_quarantined = (
        quarantined_events - reviewed_historical_non_emitting_events)
    need(unresolved_quarantined >= 0,'FLIGHT_QUARANTINE_COUNTER_CONFLICT')
    return {
        'schema':'XRAY_PRIVATE_A22_ZERO_LOSS_SENTINEL_V1',
        'state':('PENDING_CURRENT_EOD_OUTBOX_RESERVATION' if missing_current
                 else 'HOLD_DISPUTED_EVENT_NON_EMITTING' if unresolved_quarantined
                 else 'PASS_PENDING_DEVICE_ACK' if pending
                 else 'PASS_NO_PENDING_EVENTS'),
        'latest_verified_scan_asof':cutoff,
        'candidate_count':len(candidates),
        'open_count':open_n,
        'closed_count':closed_n,
        'event_count':len(alerts),
        'source_verified_issuance_days':len(verified_days),
        'source_unproven_issuance_days':len(days)-len(verified_days),
        'matched_new_al_outbox':confirmed_al,
        'unreserved_current_eod_al':missing_current,
        'unreserved_prior_eod_al':missing_prior,
        'matched_terminal_outbox':len(required_terminal),
        'suppressed_terminal_not_duplicated':len(suppressed_terminal_by_owner),
        'paired_gap_below_stop_annotations':len(gap_event_owner_days),
        'pending_device_ack':pending,
        'quarantined_events':quarantined_events,
        'reviewed_historical_non_emitting_events':
            reviewed_historical_non_emitting_events,
        'unresolved_quarantined_events':unresolved_quarantined,
        'suppressed_active_al':suppressed_active_al,
        'user_attested_status_rows':user_attested_status_rows,
        'explicit_unknown_status_rows':explicit_unknown_status_rows,
        'device_receipts_verified':0,
        'panel_non_authoritative_stale':panel_stale,
        'panel_missing_asof':not bool(panel_last),
        'duplicate_or_orphan_events':False,
        'private_data_published':False,
        'research_only':True,
        'orders':False,
        'writes':False,
        'automatic_rule_change':False,
    }


def live_entrypoint():
    try:
        credential = os.getenv('XRAY_PRIVATE_SHEET_SERVICE_ACCOUNT_JSON','')
        spreadsheet_id = os.getenv('XRAY_PRIVATE_SPREADSHEET_ID','')
        need(bool(credential) and bool(spreadsheet_id),
             'FLIGHT_PRIVATE_CREDENTIALS_MISSING')
        api=PrivateSheetReadOnly(credential,spreadsheet_id)
        api.verify_metadata()
        first=[api.read('ADAY_GECMISI','M'),api.read('TARAMA_KAYITLARI','J'),
               api.read('UYARI_OLAYLARI','T'),api.read('PANEL','B')]
        eligible = daily_job.current_completed_session()
        status=inspect(*first, expected_asof=eligible)
        # Double-read prevents a torn candidate/outbox snapshot from
        # becoming a false health certificate during concurrent Sheet writes.
        second=[api.read('ADAY_GECMISI','M'),api.read('TARAMA_KAYITLARI','J'),
                api.read('UYARI_OLAYLARI','T'),api.read('PANEL','B')]
        need(first == second, 'FLIGHT_TORN_PRIVATE_READ')
        print(json.dumps(status,sort_keys=True))
        return 0
    except Exception:
        print('XRAY_A21_FLIGHT_RECORDER=BLOCKED_NO_DATA_PUBLISHED_NO_WRITES')
        return 3


if __name__=='__main__':
    raise SystemExit(live_entrypoint())

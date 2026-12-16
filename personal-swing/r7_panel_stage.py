"""Isolated R6 PANEL -> R7 staging seam. No Google or GitHub writes.

The actual R6 synchronize() calls this adapter at its POST boundary. A staged
operation always terminates that call before the ordinary Google success path.
The historical offline fixture is explicitly synthetic; never natural authority.
"""
import copy
import hashlib
import json
from dataclasses import dataclass

import panel_reconciler as panel
from test_panel_reconciler import FakeApi, DAY, URL
from private_sheet_writer import HandoffBlocked

COMMIT = 'a237de14ac05a0afbe66e34e05ba3d45a2603001'
BOOK = 'PUBLIC_CI_SYNTHETIC_WORKBOOK_ONLY'
SHEET = 900001
KIND = 'SYNTHETIC_ACTUAL_R6_CALL'
OPERATION = 'PUBLIC_CI_R6_PANEL_ONLY'


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def sha(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


class StageCaptured(Exception):
    def __init__(self, envelope):
        self.envelope = envelope
        super().__init__('R7_STAGE_CAPTURED_NO_GOOGLE_POST')


class R7PanelStageApi:
    """Only the pinned, offline fixture is admitted in this isolated candidate."""
    def __init__(self):
        self.__reader = FakeApi()
        self.sheet_ids = dict(self.__reader.sheet_ids)
        self._authenticated_production_client = False
        self.capture_count = 0

    def check_metadata(self):
        return self.__reader.check_metadata()

    def read(self, title, last):
        if (title, last) not in {('PANEL','C'), ('ADAY_GECMISI','M'),
                                 ('TARAMA_KAYITLARI','J')}:
            raise HandoffBlocked('R7_STAGE_READ_SCOPE')
        return self.__reader.read(title,last)

    def request(self, path, method='GET', body=None):
        if (path == '?fields=properties(timeZone),sheets.properties(sheetId,title)'
                and method == 'GET' and body is None):
            # Virtual test metadata ONLY. Never claims this tab is a real PANEL.
            return {'properties': {'timeZone': 'Europe/Istanbul'},
                    'sheets': [{'properties': {'title': 'PANEL','sheetId': SHEET}}]}
        if path != ':batchUpdate' or method != 'POST' or self.capture_count:
            raise HandoffBlocked('R7_STAGE_REQUEST_SCOPE')
        if type(body) is not dict or set(body) != {'requests'}:
            raise HandoffBlocked('R7_STAGE_BODY')
        requests = body['requests']
        if type(requests) is not list or not requests:
            raise HandoffBlocked('R7_STAGE_BODY')
        snapshot = {'panel': self.read('PANEL','C'),
                    'candidates': self.read('ADAY_GECMISI','M'),
                    'scans': self.read('TARAMA_KAYITLARI','J')}
        expected = panel.plan(snapshot['panel'], snapshot['candidates'], snapshot['scans'])
        exact = []
        for idx, vals in sorted(expected['changes'].items()):
            exact.append({'updateCells': {'range': {'sheetId': SHEET,
                'startRowIndex': idx,'endRowIndex': idx+1,
                'startColumnIndex': 1,'endColumnIndex': 3},
                'rows': [{'values': [{'userEnteredValue': {'stringValue': v}}
                                    for v in vals]}], 'fields': 'userEnteredValue'}})
        if body != {'requests': exact} or expected['asof_et'] != DAY:
            raise HandoffBlocked('R7_STAGE_BODY_OR_SOURCE_DRIFT')
        scan = snapshot['scans'][-1]
        proof = panel.scan_source_proof(scan[9])
        if scan[8] != URL:
            raise HandoffBlocked('R7_STAGE_FIXTURE_RUN_DRIFT')
        body_text = canonical(body)
        envelope = {'operation_key': OPERATION, 'source_kind': KIND,
                    'source_commit': COMMIT,'source_asof': DAY,
                    'fixture_run_id': int(URL.rsplit('/',1)[-1]),
                    'scope_sha': proof['scopeSHA'],'policy_sha': proof['algorithmSHA'],
                    'source_snapshot_sha': sha(canonical(snapshot)),
                    'spreadsheet_id': BOOK,'virtual_sheet_id': SHEET,
                    'body_sha': sha(body_text), 'body': copy.deepcopy(body),
                    'production_authority': False, 'google_write_authority': False}
        self.capture_count += 1
        # Never delegate POST to the original API. Never return normal success.
        raise StageCaptured(envelope)

    @property
    def google_posts(self):
        return self.__reader.writes


def capture_actual_call():
    api = R7PanelStageApi()
    try:
        panel.synchronize(api, expected_asof=DAY)
    except StageCaptured as staged:
        if api.capture_count != 1 or api.google_posts != 0:
            raise HandoffBlocked('R7_STAGE_TRANSPORT_VIOLATION')
        envelope_text = canonical(staged.envelope)
        return {'status': 'R7_STAGE_CAPTURED_NO_GOOGLE_POST',
                'envelope_sha': sha(envelope_text), 'envelope': staged.envelope,
                'google_posts': 0, 'capture_count': 1}
    raise HandoffBlocked('R7_STAGE_NOT_CAPTURED')


if __name__ == '__main__':
    print(canonical(capture_actual_call()))

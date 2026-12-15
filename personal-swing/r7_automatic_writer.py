"""R6 PANEL -> isolated R7 provider only. Never calls Sheets or releases orders.
The already committed, fixed synthetic operation is reconciled, not resent.
No production runner imports this module. Writer activation is explicitly opt-in.
"""
from datetime import datetime, timezone
import hashlib

KEY='PUBLIC_CI_R6_PANEL_ONLY'
COMMIT='a237de14ac05a0afbe66e34e05ba3d45a2603001'
BODY='1b92e324cf3c665d8cf8224baf63c980c23c693e72cb8b43561c1b5b759d0f0a'
ENV='52e48a617cf1849e8e2f6e564672d7e955f0f884944b1837ea6a0c22c1915c4b'
DEADLINE=datetime.fromisoformat('2026-12-12T22:14:56.102535+00:00')
DB='public_ci_fixture'
HOST='public-ci.invalid'
OBSERVER='public_ci_observer'
WRITER='public_ci_writer'

class Hold(RuntimeError): pass

def require(ok, code):
    if not ok: raise Hold(code)

def utc(value):
    require(isinstance(value,datetime) and value.tzinfo is not None and value.utcoffset() is not None,'CLOCK')
    return value.astimezone(timezone.utc)

def capture():
    from r7_panel_stage import capture_actual_call, canonical, sha
    stage=capture_actual_call(); e=stage['envelope']; raw=canonical(e)
    require(stage['capture_count']==1 and stage['google_posts']==0 and
            e['operation_key']==KEY and e['source_commit']==COMMIT and
            e['source_kind']=='SYNTHETIC_ACTUAL_R6_CALL' and
            e['production_authority'] is False and e['google_write_authority'] is False and
            sha(canonical(e['body']))==e['body_sha']==BODY and sha(raw)==stage['envelope_sha']==ENV,
            'SEALED_STAGE_DRIFT')
    return raw

def check_receipt(row):
    require(type(row) is dict,'RECEIPT_TYPE')
    expected={'operation_key':KEY,'source_kind':'SYNTHETIC_ACTUAL_R6_CALL','source_commit':COMMIT,
              'fixture_run_id':999001,'source_asof':'2026-10-27','body_sha':BODY,'envelope_sha':ENV,
              'production_authority':False,'google_write_authority':False}
    require(all(type(row.get(k)) is type(v) and row[k]==v for k,v in expected.items()),'RECEIPT_BINDING')
    require(type(row.get('version')) is int,'RECEIPT_VERSION')
    if row['verdict']=='EXACT_ACTUAL_R6_CALL_SYNTHETIC_RECEIPT' and row['version']==1:
        require(utc(row.get('accepted_at'))<DEADLINE,'LOGICAL_DEADLINE')
        return 'COMMITTED'
    if row['verdict']=='HOLD_EFFECT' and row['version']==0 and row.get('accepted_at') is None:
        return 'PENDING'
    raise Hold('RECEIPT_NOT_ADMISSIBLE')

class Provider:
    """Factories must open fresh TLS-verified connections with dict_row.
    The writer factory is optional; absent means no write authority.
    Connection creation is outside this module; do not pass secrets to logs.
    """
    def __init__(self, observer_factory, writer_factory=None):
        self.observer_factory=observer_factory; self.writer_factory=writer_factory
        self.attempts=0
    def _identity(self, conn, role, readonly):
        require(conn.info.host==HOST and conn.info.dbname==DB and conn.info.user==role,'CONNECTION_TARGET')
        params=conn.info.get_parameters()
        require(params.get('sslmode')=='verify-full' and params.get('channel_binding')=='require' and not params.get('hostaddr') and conn.pgconn.ssl_in_use,'TLS_POLICY')
        rows=conn.execute("""SELECT current_database() AS db,session_user::text AS login,current_user::text AS role,
          current_setting('transaction_read_only') AS ro,clock_timestamp() AS observed_at""").fetchall()
        require(len(rows)==1,'IDENTITY_CARDINALITY'); r=rows[0]
        require((r['db'],r['login'],r['role'],r['ro'])==(DB,role,role,'on' if readonly else 'off'),'PROVIDER_IDENTITY')
        return utc(r['observed_at'])
    def observe(self):
        with self.observer_factory() as c:
            with c.transaction():
                c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                before=self._identity(c,OBSERVER,True)
                rows=c.execute('SELECT * FROM r7_fixture.observe_actual_r6_panel(%s,%s)',(KEY,ENV)).fetchall()
                require(len(rows)==1,'RECEIPT_CARDINALITY')
                # Same fresh read-only snapshot; sample the provider clock only
                # AFTER the receipt has been materialized by the observer.
                clock=c.execute('SELECT clock_timestamp() AS observed_at').fetchall()
                require(len(clock)==1,'OBSERVATION_CLOCK_CARDINALITY')
                now=utc(clock[0].get('observed_at'))
                require(before<=now,'OBSERVATION_CLOCK_REGRESSION')
                return now,rows[0]
    def apply_once(self,raw):
        require(self.writer_factory is not None and self.attempts==0,'WRITER_NOT_AUTHORIZED_OR_ALREADY_ATTEMPTED')
        require(type(raw) is str and hashlib.sha256(raw.encode('utf-8')).hexdigest()==ENV,'SEALED_ENVELOPE_DRIFT')
        self.attempts+=1
        with self.writer_factory() as c:
            with c.transaction():
                c.execute('SET TRANSACTION READ WRITE')
                require(self._identity(c,WRITER,False)<DEADLINE,'AUTHORITY_EXPIRED')
                rows=c.execute('SELECT r7_fixture.apply_actual_r6_panel(%s,%s,%s,%s) AS verdict',(KEY,raw,1,0)).fetchall()
                require(len(rows)==1 and rows[0]['verdict'] in ('RECEIPT_PENDING_COMMIT','READBACK_REQUIRED'),'PROVIDER_REJECTED')
        # No final status based on the writer response alone.

def timely_visibility(row, observed_at):
    # This is a conservative visibility witness, NOT a physical commit timestamp.
    require(check_receipt(row)=='COMMITTED','COMMIT_UNCONFIRMED_NO_RETRY')
    observed=utc(observed_at)
    require(utc(row['accepted_at'])<=observed,'RECEIPT_AFTER_OBSERVATION')
    return observed<DEADLINE


def run(provider, *, allow_apply=False):
    raw=capture()
    now,row=provider.observe(); now=utc(now); state=check_receipt(row)
    if state=='COMMITTED':
        return {'status':'ALREADY_COMMITTED_READBACK_ONLY','writer_attempts':0,'google_posts':0,'production_authority':False,'full_final':'HOLD',
                'timely_visibility_proven':timely_visibility(row,now)}
    require(allow_apply is True and now<DEADLINE,'PENDING_NOT_AUTHORIZED_OR_EXPIRED')
    try:
        provider.apply_once(raw)
    except Exception:
        # Ambiguous response: only independent readback, never another apply.
        pass
    observed,row=provider.observe(); observed=utc(observed)
    require(now<=observed,'OBSERVATION_CLOCK_REGRESSION')
    require(timely_visibility(row,observed),'TIMELY_COMMIT_VISIBILITY_UNPROVEN_NO_RETRY')
    return {'status':'EXACT_SYNTHETIC_COMMIT_READBACK','writer_attempts':1,'google_posts':0,'production_authority':False,'full_final':'HOLD',
            'timely_visibility_proven':True}


# Public review is intentionally offline. Keep real connection settings in
# the private, separately approved fixture. No live CLI or credentials.
if __name__ == "__main__":
    raise SystemExit("HOLD | PUBLIC_CI_OFFLINE_ONLY")

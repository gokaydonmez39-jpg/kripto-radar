#!/usr/bin/env python3
"""Read-only audit of EVERY GitHub workflow's automatic schedule & Issue privilege.

This is static trigger/security topology evidence, not runtime provider/alpha GO.
Manual-only or push workflows remain in the inventory, not silently ignored.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path
import yaml

ROOT=Path(__file__).resolve().parent.parent
WF=ROOT/".github"/"workflows"
SCHEMA="XRAY_ALL_GITHUB_WORKFLOW_SCHEDULE_PRIVILEGE_AUDIT_V1"

# Reviewed automatic schedules, exact enumerated set; no silent new provider cron.
# Root, preopen, delivery, E2E, G9 and other active safety services are included.
EXPECTED={
 "nasdaq-xray-daily.yml":("30 * * * *",),
 "nasdaq-xray-delivery.yml":("*/15 * * * 1-5","7 * * * 0,6"),
 "xray-alpaca-free-sip-shadow-proof.yml":("10 22 * * 1-5",),
 "xray-alpaca-delayed-sip-research.yml":("55 13 * * 1-5",),
 "xray-candidate-local-alpaca-sip-recovery.yml":("10 23 * * 1-5",),
 "xray-personal-full-universe-sip-coverage.yml":("10 22 * * 1-5",),
 # Existing fail-closed personal research scheduled fallbacks, reviewed v35.
 "xray-personal-eod-research-digest.yml":("51 5-23 * * 1-5","51 0-3 * * 2-6"),
 "xray-personal-free-iex-eod-signals.yml":("55 12 * * 1-5",),
 "xray-personal-477-eod.yml":("16 22 * * 1,2,3,4,5",),
 "xray-nasdaq-a34-preopen.yml":("17 3 * * 1-5",),
 # Exact already deployed personal EOD failover, never a second signal producer.
 "xray-personal-477-schedule-fallback.yml":("26 0 * * 2-6",),
 "xray-personal-full-cohort-early-watch.yml":("42 22 * * 1-5",),
 "xray-canonical-current-final.yml":("53 5-23 * * 1-5","53 0-3 * * 2-6"),
 "xray-canonical-current-post-mc.yml":("50 5-23 * * 1-5","50 0-3 * * 2-6"),
 "xray-canonical-current-pre-mc.yml":("35 5-23 * * 1-5","35 0-3 * * 2-6"),
 "xray-final-gate-overlay-v2.yml":("55 * * * 1-5",),
 "xray-final-gate-overlay.yml":("15 * * * *",),
 "xray-github-native-root-watchdog.yml":("*/15 * * * 1-5",),
 "xray-live-truth-attestation.yml":("13 * * * 1-5",),
 "xray-manual-decision-research-shadow.yml":("17 21 * * 1-5","15 13 * * 1-5"),
 "xray-massive-grouped-history-resume.yml":("17 */3 * * *",),
 "xray-multi-provider-research-shadow.yml":("07 21 * * 1-5",),
 "xray-preopen-source-audit.yml":("5 12 * * 1-5","25 12 * * 1-5",
                                    "5 13 * * 1-5","15 13 * * 1-5",
                                    "15 14 * * 1-5"),
 "xray-research-source-lab.yml":("41 5 * * *",),
 "xray-research-watch-radar.yml":("0 13 * * 1-5","17 15,20,23 * * 1-5"),
 "xray-resilience-observability.yml":("47 * * * 1-5","47 */3 * * 0,6"),
 "xray-sec-mirror-cik-shadow.yml":("37 13 * * 1-5",),
 "xray-sec-transport-matrix-probe.yml":("23 12 * * 1-5",),
 "xray-strict-g9-gate.yml":("32 * * * 1-5",),
 "xray-twelve-history-resume.yml":("53 * * * *",),
 "xray-zero-cost-four-stage-verification.yml":("17 13 * * 1-5",),
 "xray-watch-delivery-microaudit.yml":("5 13 * * 1-5","35 22 * * 1-5"),
 "xray406_close_window_shadow.yml":('15 13 * * 1-5', '15 16 * * 1-5'),
}
READONLY_PROVIDER_SCHEDULED={
 "xray-alpaca-free-sip-shadow-proof.yml",
 "xray-alpaca-delayed-sip-research.yml",
 "xray-candidate-local-alpaca-sip-recovery.yml",
 "xray-personal-full-universe-sip-coverage.yml",
 "xray-personal-free-iex-eod-signals.yml",
 "xray-personal-477-eod.yml",
 "xray-nasdaq-a34-preopen.yml",
  "xray-personal-full-cohort-early-watch.yml",
 "xray-research-source-lab.yml",
 "xray-massive-grouped-history-resume.yml",
 "xray-multi-provider-research-shadow.yml",
 "xray-sec-mirror-cik-shadow.yml",
 "xray-sec-transport-matrix-probe.yml",
 "xray-twelve-history-resume.yml",
 "xray-zero-cost-four-stage-verification.yml",
}
# User preference 2026-10-12: GitHub stores audit evidence only;
# new Issues, issue-write permissions and issue-triggered alerts are forbidden.
ISSUE_WRITERS=set()
# Exact reviewed EOD workflow; this is NOT live tag or delivery authority.
# V167 draft: exact proposed workflow bytes; production review/merge remains separate.
REVIEWED_EOD_TAG_WORKFLOW_BLOB="1c27adc88b7ec23c597b5bc715213aca13ae0fa6"
EOD_WRITER_GUARD="github.event_name == 'schedule' && needs.offline-guard.outputs.natural_eod_eligible == 'true'"

def git_blob_sha(source):
    raw=source.encode("utf-8")
    return hashlib.sha1(("blob "+str(len(raw))+"\0").encode("ascii")+raw).hexdigest()

PROVIDER_RIGHTS={
 "xray-massive-grouped-history-resume.yml":(
    'XRAY_MASSIVE_NONDISPLAY_LICENSE_OK', 'XRAY_MASSIVE_PRIVATE_CACHE_RIGHTS_OK',
    'XRAY_MASSIVE_LICENSE_EVIDENCE_SHA256', 'BLOCKED_RIGHTS_OR_KEY'),
 "xray-twelve-history-resume.yml":(
    'XRAY_TWELVE_NONDISPLAY_LICENSE_OK', 'XRAY_TWELVE_PRIVATE_CACHE_RIGHTS_OK',
    'XRAY_TWELVE_LICENSE_EVIDENCE_SHA256', 'BLOCKED_SOURCE_LICENSE_OR_KEY'),
}

def crons(source):
    return tuple(re.findall(r"""^\s*- cron: ["']([^"']+)["'](?:\s*\#[^\n]*)?$""",source,re.M))

def inventory(files):
    errors=[]
    names=set(files)
    scheduled={}
    writer_names=[]
    for name,source in files.items():
        if not isinstance(source,str) or not source.strip():
            errors.append("WORKFLOW_UNREADABLE:"+name)
            continue
        if name == "xray406_close_window_shadow.yml":
            # Exact revision of the approved no-publisher source shadow. A file change needs
            # another review, even when the textual cron values stay the same.
            if hashlib.sha256(source.encode("utf-8")).hexdigest() != "5ac419a8f1ede40e24411ea78f3d05fb3ed9505d17a86a98452d518daf449922":
                errors.append("XRAY406_SHADOW_REVIEWED_BYTES_DRIFT:"+name)
            try:
                shadow=yaml.load(source,Loader=yaml.BaseLoader)
                on=shadow.get("on",{})
                slots=on.get("schedule",[])
                jobs=shadow.get("jobs",{})
                expected=[{"cron": cron, "timezone": "America/New_York"} for cron in EXPECTED[name]]
                if (set(on)!={"schedule"} or slots!=expected
                        or shadow.get("permissions")!={}
                        or set(jobs)!={"close-window-shadow"}
                        or jobs["close-window-shadow"].get("permissions")!={"contents": "read"}):
                    errors.append("XRAY406_SHADOW_SCHEDULE_OR_PRIVILEGE_DRIFT:"+name)
            except (KeyError,AttributeError,TypeError,ValueError,yaml.YAMLError):
                errors.append("XRAY406_SHADOW_SCHEDULE_OR_PRIVILEGE_DRIFT:"+name)
        found=crons(source)
        if found:
            scheduled[name]=list(found)
        if re.search(r'^\s+issues:\s*write\s*$',source,re.M):
            writer_names.append(name)
        if name in READONLY_PROVIDER_SCHEDULED:
            # Scheduled source jobs are read-only. Only the dedicated
            # snapshot publisher and exact reviewed EOD tag-canary job may
            # retain their existing job-scoped contents:write grants.
            # Inspect effective scopes rather than searching for any "write".
            try:
                document=yaml.load(source,Loader=yaml.BaseLoader)
                top=document.get("permissions") if isinstance(document,dict) else None
                jobs=document.get("jobs") if isinstance(document,dict) else None
                if not isinstance(top,dict) or top.get("contents")!="read":
                    errors.append("SCHEDULED_SHADOW_CONTENTS_NOT_READ_ONLY:"+name)
                if not isinstance(jobs,dict) or not jobs:
                    errors.append("SCHEDULED_SHADOW_JOB_SCOPE_INVALID:"+name)
                    continue
                publisher="personal-eod-verified-snapshot"
                is_snapshot=name=="xray-candidate-local-alpaca-sip-recovery.yml"
                is_tag_eod=name=="xray-personal-477-eod.yml"
                # Any workflow byte change needs explicit review and re-pin.
                tag_job=jobs.get("daily-private-scan")
                tag_scope_ok=(is_tag_eod and isinstance(tag_job,dict)
                    and git_blob_sha(source)==REVIEWED_EOD_TAG_WORKFLOW_BLOB
                    and top=={"contents":"read","actions":"read"}
                    and tag_job.get("permissions")=={"contents":"write","actions":"read"}
                    and tag_job.get("if")==EOD_WRITER_GUARD
                    and tag_job.get("needs")=="offline-guard")
                if is_tag_eod and not tag_scope_ok:
                    errors.append("EOD_TAG_CANARY_REVIEWED_SCOPE_DRIFT:"+name)
                for job_id,job in jobs.items():
                    if not isinstance(job,dict):
                        errors.append("SCHEDULED_SHADOW_JOB_SCOPE_INVALID:"+name+":"+str(job_id))
                        continue
                    permission=job.get("permissions",{})
                    if not isinstance(permission,dict):
                        errors.append("SCHEDULED_SHADOW_JOB_SCOPE_INVALID:"+name+":"+str(job_id))
                        continue
                    level=permission.get("contents")
                    if level not in (None,"read","write"):
                        errors.append("SCHEDULED_SHADOW_JOB_SCOPE_INVALID:"+name+":"+str(job_id))
                    if level=="write" and not ((is_snapshot and job_id==publisher)
                            or (tag_scope_ok and job_id=="daily-private-scan")):
                        errors.append("SCHEDULED_SHADOW_WRITE_PRIVILEGE:"+name+":"+str(job_id))
                if is_snapshot:
                    publish=jobs.get(publisher)
                    if (not isinstance(publish,dict) or
                        not isinstance(publish.get("permissions"),dict) or
                        publish["permissions"].get("contents")!="write"):
                        errors.append("SCHEDULED_SHADOW_PUBLISHER_SCOPE_DRIFT:"+name)
                    elif (publish.get("needs")!=["source-recovery","personal-price-current-exact30"] or
                          "needs.source-recovery.result == 'success'" not in publish.get("if","") or
                          "needs.personal-price-current-exact30.result == 'success'" not in publish.get("if","")):
                        errors.append("SCHEDULED_SHADOW_PUBLISHER_DEPENDENCIES_DRIFT:"+name)
            except (yaml.YAMLError,AttributeError,TypeError,ValueError):
                errors.append("SCHEDULED_SHADOW_YAML_SCOPE_INVALID:"+name)
    # Scheduled SIP HTTP must never precede the quota-free ROOT/HEAD check.
    # This is topology evidence only, not authorization to promote SIP bars.
    shadow_name="xray-alpaca-free-sip-shadow-proof.yml"
    if shadow_name in files:
        try:
            shadow_doc=yaml.load(files[shadow_name],Loader=yaml.BaseLoader)
            shadow_steps=shadow_doc["jobs"]["proof"]["steps"]
            shadow_named={step.get("name"):(i,step)
                          for i,step in enumerate(shadow_steps)
                          if isinstance(step,dict) and step.get("name")}
            pre_index,pre_step=shadow_named["Quota-free scheduled root ASOF and latest-main preflight"]
            push_index,push_step=shadow_named["Quota-free exact-main one-shot SIP source preflight"]
            vendor_index,vendor_step=shadow_named["Bounded free historical SIP query only when PRIVATE keys available"]
            enforce_index,enforce_step=shadow_named["Enforce actual delayed SIP HTTP measurement before success"]
            if not (pre_index < vendor_index < enforce_index and
                    pre_step.get("id")=="scheduled_root" and
                    pre_step.get("if")=="${{ github.event_name == 'schedule' }}"):
                errors.append("ALPACA_SCHEDULED_PREFLIGHT_ORDER_DRIFT")
            push_run=push_step.get("run","")
            if not (push_index < vendor_index < enforce_index
                    and push_step.get("id")=="push_price"
                    and push_step.get("if")==(
                      "${{ github.event_name == 'push' && "
                      "contains(github.event.head_commit.message, '[sip-probe-once]') }}")
                    and 'one_shot_price_probe_allowed(now,p,m,remote,os.environ["GITHUB_SHA"])' in push_run
                    and "git" in push_run and "ls-remote" in push_run
                    and "validate(p.get(" in push_run):
                errors.append("ALPACA_ONE_SHOT_SOURCE_PREFLIGHT_DRIFT")
            vendor_run=vendor_step.get("run","")
            if not ('if [[ "$GITHUB_EVENT_NAME" == "schedule" ]]' in vendor_run
                    and "args+=(--rotate-unknown)" in vendor_run
                    and 'alpaca_strict_daily_shadow_v2.py "${args[@]}"' in vendor_run):
                errors.append("ALPACA_SCHEDULED_PRICE_ROTATION_MISSING")
            expected_guard=("${{ github.event_name == 'workflow_dispatch' || "
                            "(github.event_name == 'schedule' && "
                            "steps.scheduled_root.outputs.ready == 'true') || "
                            "(github.event_name == 'push' && "
                            "steps.push_price.outputs.ready == 'true') }}")
            for guard_step in (vendor_step,enforce_step):
                if guard_step.get("if")!=expected_guard:
                    errors.append("ALPACA_SCHEDULED_VENDOR_GUARD_DRIFT")
        except (KeyError,IndexError,AttributeError,TypeError,ValueError,yaml.YAMLError):
            errors.append("ALPACA_SCHEDULED_PREFLIGHT_ORDER_DRIFT")
    personal="xray-personal-full-universe-sip-coverage.yml"
    if personal in files:
        doc=files[personal]
        try:
            parsed=yaml.load(doc,Loader=yaml.BaseLoader)
            jobs=parsed["jobs"]
            gate=jobs["session-gate"]
            source_step=next(s for s in gate["steps"] if s.get("id")=="source")
            if ("personal_sip_head_preflight.py --emit" not in source_step.get("run","")
                or "steps.source.outputs.ready == 'true'" not in gate["outputs"]["allow"]):
                errors.append("PERSONAL_SIP_ZERO_QUOTA_PREFLIGHT_DRIFT")
            for jid,step_name,command in (
                ("coverage","Measure all current Nasdaq root symbols without storing prices",
                 "alpaca_full_universe_asof_sip_availability.py"),
                ("history260","Measure exact 260 official sessions for every Nasdaq symbol",
                 "alpaca_full_universe_260_52_sip_shadow.py"),
                ("joint-rth30-shadow","Measure official 30-minute RTH completed-session lower bound on exact joint cohort",
                 "alpaca_personal_joint_260_d30_rth_shadow.py")):
                steps=jobs[jid]["steps"]
                # Select the actual network step; prior offline selftests call
                # the same command with --selftest and must not be misclassified.
                vendor_step=next(s for s in steps if s.get("name")==step_name)
                script=vendor_step["run"]
                if (script.find("personal_sip_head_preflight.py --check")<0
                    or script.index("personal_sip_head_preflight.py --check")>
                       script.index("python nasdaq-xray/"+command)):
                    errors.append("PERSONAL_SIP_VENDOR_PREFLIGHT_MISSING:"+jid)
        except (KeyError,IndexError,StopIteration,AttributeError,TypeError,
                ValueError,yaml.YAMLError):
            errors.append("PERSONAL_SIP_ZERO_QUOTA_PREFLIGHT_DRIFT")
    # Explicitly register ONLY the reviewed bounded personal-477 scheduler
    # failover. It may dispatch the existing EOD workflow when its scheduled
    # run is absent; it must never scan prices, publish candidates or trade.
    fallback_name="xray-personal-477-schedule-fallback.yml"
    if fallback_name in files:
        try:
            source=files[fallback_name]
            document=yaml.load(source,Loader=yaml.BaseLoader)
            jobs=document["jobs"]
            dispatch=jobs["dispatch-if-missing"]
            offline=jobs["offline-negative-regression"]
            run_step=next(x for x in dispatch["steps"] if
                          x.get("name")=="Dispatch personal DATA-ONLY scan only on verified missing scheduler epoch")
            run_script=run_step.get("run","")
            triggers=document["on"]
            inputs=triggers["workflow_dispatch"]["inputs"]
            top_perm=document["permissions"]
            job_perm=dispatch["permissions"]
            valid=(
                top_perm.get("contents")=="read"
                and job_perm.get("contents")=="read"
                and job_perm.get("actions")=="read"
                and document["concurrency"].get("group") ==
                    "${{ github.event_name == 'schedule' && github.run_attempt == 1 && "
                    "'xray-personal-477-scheduler-fallback' || "
                    "format('xray-personal-477-scheduler-fallback-test-{0}', github.run_id) }}"
                and document["concurrency"].get("cancel-in-progress")=="false"
                and dispatch.get("needs")=="offline-negative-regression"
                and offline.get("permissions",{}).get("contents")=="read"
                and inputs["dry_run"].get("default")=="true"
                and len(triggers["schedule"])==1
                and triggers["schedule"][0].get("cron")=="26 0 * * 2-6"
                and "github.event_name == 'schedule'" in dispatch.get("if","")
                and "github.event_name == 'workflow_dispatch'" in dispatch.get("if","")
                and "schedule_failover.py" in run_script
                and "--dry-run" in run_script
                and "DRY_RUN_INPUT" in str(run_step.get("env",{}))
                and "GITHUB_TOKEN" in str(run_step.get("env",{}))
                and "XRAY_ALPACA" not in source
                and "XRAY_PRIVATE_SHEET" not in source
                and "issues: write" not in source
                and "git push" not in source
            )
            if not valid:
                errors.append("PERSONAL_EOD_FALLBACK_BOUNDARY_DRIFT")
        except (KeyError,StopIteration,AttributeError,TypeError,ValueError,yaml.YAMLError):
            errors.append("PERSONAL_EOD_FALLBACK_BOUNDARY_DRIFT")
    # Primary 477 EOD workflow file changes only perform offline checks.
    # A GitHub push can never write an immutable scan with source_event=push.
    primary_name="xray-personal-477-eod.yml"
    if primary_name in files:
        try:
            primary=yaml.load(files[primary_name],Loader=yaml.BaseLoader)
            jobs=primary["jobs"]
            triggers=primary["on"]
            writer_guard=EOD_WRITER_GUARD
            writer_jobs=("daily-private-scan","private-sheets-auth-preflight")
            downstream=("private-episode-followups","guardian-acceptance","daily-private-score-acceptance")
            safe=(set(triggers).issuperset({"schedule","push","pull_request","workflow_dispatch"})
                and len(triggers["schedule"])==1
                and triggers["schedule"][0].get("cron")=="16 22 * * 1,2,3,4,5"
                and all(jobs[j].get("if")==writer_guard for j in writer_jobs)
                and all(jobs[j].get("needs")=="offline-guard" for j in writer_jobs)
                and all("github.event_name == 'schedule'" in jobs[j].get("if","")
                        and "needs.offline-guard.outputs.natural_eod_eligible == 'true'" in jobs[j].get("if","")
                        and "offline-guard" in jobs[j].get("needs",[])
                        and "workflow_dispatch" not in jobs[j].get("if","")
                        for j in downstream)
                and jobs["offline-guard"].get("outputs",{}).get("natural_eod_eligible")=="${{ steps.natural_receipt.outputs.eligible }}"
                and jobs["offline-guard"].get("if") is None
                and primary.get("permissions",{}).get("contents")=="read")
            if not safe:
                errors.append("PRIMARY_477_EOD_PUSH_WRITER_BOUNDARY_DRIFT")
        except (KeyError,AttributeError,TypeError,ValueError,yaml.YAMLError):
            errors.append("PRIMARY_477_EOD_PUSH_WRITER_BOUNDARY_DRIFT")
    # A14 private readers may follow only a genuine scheduled or explicitly
    # dispatched completed EOD, not an offline-only primary workflow push.
    a14_name="xray-personal-nasdaq-a14-readonly.yml"
    if a14_name in files:
        try:
            a14=yaml.load(files[a14_name],Loader=yaml.BaseLoader)
            a14_jobs=a14["jobs"]
            guarded=("private-flight-recorder","private-research-after-eod")
            def safe_a14_origin(job):
                condition=a14_jobs[job]["if"]
                return (isinstance(condition,str)
                    and "github.event_name == 'workflow_run'" in condition
                    and "github.event.workflow_run.conclusion == 'success'" in condition
                    and "github.event.workflow_run.event == 'schedule' ||" in condition
                    and "github.event.workflow_run.event == 'workflow_dispatch'" in condition
                    and "github.event.workflow_run.event != 'pull_request'" not in condition
                    and "needs.parent-eod-admission.result == 'success'" in condition
                    and a14_jobs[job].get("needs")==["parent-eod-admission"])
            if not all(safe_a14_origin(j) for j in guarded):
                errors.append("PERSONAL_A14_UPSTREAM_EVENT_PROVENANCE_DRIFT")
            one_time=a14_jobs["private-one-time-real-source-readback"]["if"]
            recorder=a14_jobs["private-flight-recorder"]["if"]
            if not (isinstance(one_time,str)
                    and "github.event_name == 'workflow_dispatch'" in one_time
                    and "github.event_name == 'push'" not in one_time
                    and "github.ref == 'refs/heads/main'" in one_time
                    and "github.ref_protected == true" in one_time
                    and "vars.XRAY_NASDAQ_RESEARCH_PRIVATE_ENABLED == 'true'" in one_time
                    and isinstance(recorder,str)
                    and "github.event_name == 'push'" not in recorder):
                errors.append("PERSONAL_A14_PRIVATE_PUSH_READERS_BLOCKED_DRIFT")
        except (KeyError,AttributeError,TypeError,ValueError,yaml.YAMLError):
            errors.append("PERSONAL_A14_UPSTREAM_EVENT_PROVENANCE_DRIFT")
    for n,expected in EXPECTED.items():
        if n not in names:errors.append("SCHEDULED_WORKFLOW_FILE_MISSING:"+n)
        elif crons(files[n])!=expected:errors.append("SCHEDULED_CRON_CHANGED:"+n)
    for n in scheduled:
        if n not in EXPECTED:errors.append("UNREVIEWED_NEW_SCHEDULE:"+n)
    for n in writer_names:
        if n not in ISSUE_WRITERS:errors.append("UNAUTHORIZED_ISSUE_WRITE_PRIVILEGE:"+n)
    delivery=files.get("nasdaq-xray-delivery.yml","")
    if ("issues: read" not in delivery or
        "if: steps.prep.outputs.ready == 'true' && false" not in delivery or
        "chatgpt_only_delivery_mode.py --check" not in delivery or
        "SUPPRESSED_CHATGPT_ONLY" not in delivery):
        errors.append("CHATGPT_ONLY_DELIVERY_USER_PREFERENCE_DRIFT")
    for n,needles in PROVIDER_RIGHTS.items():
        if n not in names:continue
        for value in needles:
            if value not in files[n]:
                errors.append("SCHEDULED_VENDOR_ENTITLEMENT_GUARD_DRIFT:"+n+":"+value)
    return {"schema":SCHEMA,"total_workflow_yaml_files":len(names),
            "scheduled_count":len(scheduled),
            "expected_scheduled_count":len(EXPECTED),
            "automated_schedules":dict(sorted(scheduled.items())),
            "issue_writers":sorted(writer_names),
            "extra_readonly_provider_scheduled":sorted(READONLY_PROVIDER_SCHEDULED),
            "contract_status":"PASS" if not errors else "FAIL",
            "blockers":sorted(set(errors)),
            "alpha_authority":False,"device_delivery_attested":False,
            "execution":"NONE","real_money":"NO-GO","unknown_never_pass":True}

def read_files():
    return {p.name:p.read_text(encoding="utf-8")
            for p in sorted(WF.iterdir())
            if p.is_file() and p.suffix in (".yml",".yaml")}

def selftest():
    actual=read_files()
    base=inventory(actual)
    assert base["contract_status"]=="PASS",base["blockers"]
    assert base["scheduled_count"]==len(EXPECTED)
    # Broker/account sync is retired from unattended signal-only processing.
    assert "xray-account-gate-reconcile.yml" not in base["automated_schedules"]
    assert base["automated_schedules"]["xray-alpaca-free-sip-shadow-proof.yml"]==["10 22 * * 1-5"]
    assert base["automated_schedules"]["xray-alpaca-delayed-sip-research.yml"]==["55 13 * * 1-5"]
    assert base["issue_writers"]==[]
    assert base["automated_schedules"]["xray-candidate-local-alpaca-sip-recovery.yml"]==["10 23 * * 1-5"]
    assert "xray-candidate-local-alpaca-sip-recovery.yml" in base["extra_readonly_provider_scheduled"]
    assert base["automated_schedules"]["xray-personal-full-universe-sip-coverage.yml"]==["10 22 * * 1-5"]
    assert base["automated_schedules"]["xray-research-watch-radar.yml"]==["0 13 * * 1-5","17 15,20,23 * * 1-5"]
    assert base["automated_schedules"]["xray-personal-full-cohort-early-watch.yml"]==["42 22 * * 1-5"]
    assert base["automated_schedules"]["xray-personal-477-eod.yml"]==["16 22 * * 1,2,3,4,5"]
    assert base["automated_schedules"]["xray-nasdaq-a34-preopen.yml"]==["17 3 * * 1-5"]
    assert "xray-nasdaq-a34-preopen.yml" in base["extra_readonly_provider_scheduled"]
    assert base["automated_schedules"]["xray-personal-477-schedule-fallback.yml"]==["26 0 * * 2-6"]
    assert base["automated_schedules"]["xray-research-source-lab.yml"]==["41 5 * * *"]
    assert "xray-research-source-lab.yml" in base["extra_readonly_provider_scheduled"]
    assert "xray-personal-477-eod.yml" in base["extra_readonly_provider_scheduled"]
    assert base["automated_schedules"]["xray-watch-delivery-microaudit.yml"]==["5 13 * * 1-5","35 22 * * 1-5"]
    assert base["automated_schedules"]["xray-manual-decision-research-shadow.yml"]==["17 21 * * 1-5","15 13 * * 1-5"]
    assert "xray-personal-full-cohort-early-watch.yml" in base["extra_readonly_provider_scheduled"]
    assert "xray-personal-full-universe-sip-coverage.yml" in base["extra_readonly_provider_scheduled"]
    def bad(modify,want):
        sample=dict(actual)
        modify(sample)
        if sample == actual:
            raise AssertionError("NEGATIVE_FIXTURE_MUTATION_NOOP:"+want)
        result=inventory(sample)
        assert result["contract_status"]=="FAIL"
        assert any(want in x for x in result["blockers"]),(want,result["blockers"])
    primary="xray-personal-477-eod.yml"
    bad(lambda x:x.update({primary:x[primary].replace(
        "    if: github.event_name == 'schedule'",
        "    if: github.event_name != 'pull_request'",1)}),
        "PRIMARY_477_EOD_PUSH_WRITER_BOUNDARY_DRIFT")
    bad(lambda x:x.update({primary:x[primary].replace(
        "    if: always() && needs.offline-guard.result == 'success' && github.event_name == 'schedule'",
        "    if: always() && needs.offline-guard.result == 'success' && github.event_name != 'pull_request'",1)}),
        "PRIMARY_477_EOD_PUSH_WRITER_BOUNDARY_DRIFT")
    bad(lambda x:x.update({primary:x[primary].replace(
        "    if: github.event_name == 'schedule'",
        "    if: github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'",1)}),
        "PRIMARY_477_EOD_PUSH_WRITER_BOUNDARY_DRIFT")
    bad(lambda x:x.update({primary:x[primary].replace(
        " && needs.offline-guard.outputs.natural_eod_eligible == 'true'", "", 1)}),
        "PRIMARY_477_EOD_PUSH_WRITER_BOUNDARY_DRIFT")
    bad(lambda x:x.update({primary:x[primary].replace(
        "needs: [offline-guard, guardian-acceptance, private-episode-followups]",
        "needs: [guardian-acceptance, private-episode-followups]",1)}),
        "PRIMARY_477_EOD_PUSH_WRITER_BOUNDARY_DRIFT")
    # No blanket exemption: workflow drift, wrong event or scope is RED.
    bad(lambda x:x.update({primary:x[primary]+"\n# unreviewed drift\n"}),
        "EOD_TAG_CANARY_REVIEWED_SCOPE_DRIFT")
    bad(lambda x:x.update({primary:x[primary].replace(
        "    if: github.event_name == 'schedule'",
        "    if: github.event_name != 'pull_request'",1)}),
        "EOD_TAG_CANARY_REVIEWED_SCOPE_DRIFT")
    bad(lambda x:x.update({primary:x[primary].replace(
        "      contents: write","      contents: read",1)}),
        "EOD_TAG_CANARY_REVIEWED_SCOPE_DRIFT")
    bad(lambda x:x.update({primary:x[primary].replace(
        "      contents: write\n      actions: read",
        "      contents: write\n      actions: write",1)}),
        "EOD_TAG_CANARY_REVIEWED_SCOPE_DRIFT")
    bad(lambda x:x.update({primary:x[primary].replace(
        "python epoch_natural_claim_canary.py --schedule-canary",
        "python epoch_natural_claim_canary.py --unreviewed",1)}),
        "EOD_TAG_CANARY_REVIEWED_SCOPE_DRIFT")
    bad(lambda x:x.update({primary:x[primary].replace(
        "      contents: read\n      actions: read",
        "      contents: write\n      actions: read",1)}),
        "SCHEDULED_SHADOW_WRITE_PRIVILEGE")
    a14="xray-personal-nasdaq-a14-readonly.yml"
    bad(lambda x:x.update({a14:x[a14].replace(
        "github.event.workflow_run.event == 'schedule' ||",
        "github.event.workflow_run.event != 'pull_request' ||",1)}),
        "PERSONAL_A14_UPSTREAM_EVENT_PROVENANCE_DRIFT")
    bad(lambda x:x.update({a14:x[a14].replace(
        "github.event.workflow_run.event == 'workflow_dispatch'",
        "github.event.workflow_run.event != 'pull_request'",1)}),
        "PERSONAL_A14_UPSTREAM_EVENT_PROVENANCE_DRIFT")
    # Neither protected-main workflow edit nor an offline EOD push may
    # accidentally read private data or claim a ChatGPT delivery.
    bad(lambda x:x.update({a14:x[a14].replace(
        "github.event_name == 'workflow_dispatch' &&",
        "github.event_name == 'push' &&",1)}),
        "PERSONAL_A14_PRIVATE_PUSH_READERS_BLOCKED_DRIFT")
    bad(lambda x:x.update({a14:x[a14].replace(
        "vars.XRAY_NASDAQ_RESEARCH_PRIVATE_ENABLED == 'true' && github.event_name == 'workflow_run' &&",
        "vars.XRAY_NASDAQ_RESEARCH_PRIVATE_ENABLED == 'true' && (github.event_name == 'push' || github.event_name == 'workflow_run') &&",1)}),
        "PERSONAL_A14_PRIVATE_PUSH_READERS_BLOCKED_DRIFT")
    bad(lambda x:x.update({a14:x[a14].replace(
        "needs.parent-eod-admission.result == 'success' &&", "",1)}),
        "PERSONAL_A14_UPSTREAM_EVENT_PROVENANCE_DRIFT")
    shadow="xray406_close_window_shadow.yml"
    bad(lambda x:x.update({shadow:x[shadow].replace("America/New_York","UTC")}),
        "XRAY406_SHADOW_SCHEDULE_OR_PRIVILEGE_DRIFT")
    bad(lambda x:x.update({shadow:x[shadow].replace("permissions: {}", "permissions: {contents: write}")}),
        "XRAY406_SHADOW_SCHEDULE_OR_PRIVILEGE_DRIFT")
    bad(lambda x:x.update({shadow:x[shadow].replace("  schedule:", "  workflow_dispatch:\n  schedule:")}),
        "XRAY406_SHADOW_SCHEDULE_OR_PRIVILEGE_DRIFT")
    bad(lambda x:x.update({shadow:x[shadow].replace("      contents: read", "      contents: write")}),
        "XRAY406_SHADOW_SCHEDULE_OR_PRIVILEGE_DRIFT")
    bad(lambda x:x.update({shadow:x[shadow]+"\n# unexpected byte change\n"}),
        "XRAY406_SHADOW_REVIEWED_BYTES_DRIFT")
    bad(lambda x:x.update({"xray-account-gate-reconcile.yml":
        x["xray-account-gate-reconcile.yml"].replace(
          "  workflow_dispatch:\n",
          '  schedule:\n    - cron: "12 * * * *"\n  workflow_dispatch:\n',1)}),
        "UNREVIEWED_NEW_SCHEDULE")
    bad(lambda x:x.update({"nasdaq-xray.yml":x["nasdaq-xray.yml"]+
        '\nschedule:\n  - cron: "15 * * * *"\n'}),"UNREVIEWED_NEW_SCHEDULE")
    bad(lambda x:x.update({"xray-sec-mirror-cik-shadow.yml":
        x["xray-sec-mirror-cik-shadow.yml"].replace(
            "contents: read","contents: write")}),
        "SCHEDULED_SHADOW_CONTENTS_NOT_READ_ONLY")
    bad(lambda x:x.update({"xray-massive-grouped-history-resume.yml":
        x["xray-massive-grouped-history-resume.yml"].replace(
            "XRAY_MASSIVE_PRIVATE_CACHE_RIGHTS_OK","BYPASS_PRIVATE_CACHE")}),
        "SCHEDULED_VENDOR_ENTITLEMENT_GUARD_DRIFT")
    bad(lambda x:x.update({"xray-twelve-history-resume.yml":
        x["xray-twelve-history-resume.yml"].replace(
            "BLOCKED_SOURCE_LICENSE_OR_KEY","UNCONDITIONAL_CALL")}),
        "SCHEDULED_VENDOR_ENTITLEMENT_GUARD_DRIFT")
    # Negative tests: global write, source-job write, and broken publisher
    # dependencies MUST fail despite valid existing scoped publisher access.
    recovery="xray-candidate-local-alpaca-sip-recovery.yml"
    bad(lambda x:x.update({recovery:x[recovery].replace(
        "permissions:\n  contents: read","permissions:\n  contents: write",1)}),
        "SCHEDULED_SHADOW_CONTENTS_NOT_READ_ONLY")
    bad(lambda x:x.update({recovery:x[recovery].replace(
        "  source-recovery:\n    needs: [session-gate]\n",
        "  source-recovery:\n    needs: [session-gate]\n    permissions:\n      contents: write\n",1)}),
        "SCHEDULED_SHADOW_WRITE_PRIVILEGE")
    bad(lambda x:x.update({recovery:x[recovery].replace(
        "needs: [source-recovery, personal-price-current-exact30]",
        "needs: [source-recovery]",1)}),
        "SCHEDULED_SHADOW_PUBLISHER_DEPENDENCIES_DRIFT")
    bad(lambda x:x.update({"xray-alpaca-delayed-sip-research.yml":
        x["xray-alpaca-delayed-sip-research.yml"].replace(
            '"55 13 * * 1-5"', '"55 13,17 * * 1-5"')}),
        "SCHEDULED_CRON_CHANGED")
    # A34 must remain an exactly reviewed, read-only preopen research audit.
    bad(lambda x:x.update({"xray-nasdaq-a34-preopen.yml":
        x["xray-nasdaq-a34-preopen.yml"].replace(
            "17 3 * * 1-5","18 3 * * 1-5",1)}),
        "SCHEDULED_CRON_CHANGED")
    bad(lambda x:x.update({"xray-nasdaq-a34-preopen.yml":
        x["xray-nasdaq-a34-preopen.yml"].replace(
            "contents: read","contents: write",1)}),
        "SCHEDULED_SHADOW_CONTENTS_NOT_READ_ONLY")
    # Reviewed cron contracts are exact; any new cadence or provider writes fail.
    bad(lambda x:x.update({"xray-personal-eod-research-digest.yml":
        x["xray-personal-eod-research-digest.yml"].replace(
            '"51 5-23 * * 1-5"', '"52 5-23 * * 1-5"', 1)}),
        "SCHEDULED_CRON_CHANGED")
    bad(lambda x:x.update({"xray-personal-free-iex-eod-signals.yml":
        x["xray-personal-free-iex-eod-signals.yml"].replace(
            '"55 12 * * 1-5"', '"56 12 * * 1-5"', 1)}),
        "SCHEDULED_CRON_CHANGED")
    bad(lambda x:x.update({"xray-personal-free-iex-eod-signals.yml":
        x["xray-personal-free-iex-eod-signals.yml"].replace(
            "contents: read", "contents: write", 1)}),
        "SCHEDULED_SHADOW_CONTENTS_NOT_READ_ONLY")
    # Regression: a removed diagnostic cron must not silently reappear.
    bad(lambda x:x.update({"xray-e2e-production-readiness.yml":
        x["xray-e2e-production-readiness.yml"].replace(
            "  workflow_dispatch:",
            '  schedule:\n    - cron: "13 * * * 1-5"\n  workflow_dispatch:',1)}),
        "UNREVIEWED_NEW_SCHEDULE")
    bad(lambda x:x.update({"xray-sec-mirror-cik-shadow.yml":
        x["xray-sec-mirror-cik-shadow.yml"].replace(
            "contents: read","contents: read\n  issues: write")}),
        "UNAUTHORIZED_ISSUE_WRITE_PRIVILEGE")
    bad(lambda x:x.pop("xray-research-watch-radar.yml"),
        "SCHEDULED_WORKFLOW_FILE_MISSING")
    bad(lambda x:x.update({"nasdaq-xray-delivery.yml":
        x["nasdaq-xray-delivery.yml"].replace(
            "issues: read","issues: write")}),
        "UNAUTHORIZED_ISSUE_WRITE_PRIVILEGE")
    bad(lambda x:x.update({"nasdaq-xray-delivery.yml":
        x["nasdaq-xray-delivery.yml"].replace(
            "if: steps.prep.outputs.ready == 'true' && false",
            "if: steps.prep.outputs.ready == 'true'")}),
        "CHATGPT_ONLY_DELIVERY_USER_PREFERENCE_DRIFT")
    shadow="xray-alpaca-free-sip-shadow-proof.yml"
    bad(lambda x:x.update({shadow:x[shadow].replace(
        "if: ${{ github.event_name == 'workflow_dispatch' || (github.event_name == 'schedule' && steps.scheduled_root.outputs.ready == 'true') || (github.event_name == 'push' && steps.push_price.outputs.ready == 'true') }}",
        "if: ${{ github.event_name != 'pull_request' }}",1)}),
        "ALPACA_SCHEDULED_VENDOR_GUARD_DRIFT")
    bad(lambda x:x.update({shadow:x[shadow].replace(
        "contains(github.event.head_commit.message, '[sip-probe-once]')",
        "true",1)}),
        "ALPACA_ONE_SHOT_SOURCE_PREFLIGHT_DRIFT")
    bad(lambda x:x.update({shadow:x[shadow].replace(
        "one_shot_price_probe_allowed(now,p,m,remote,os.environ[\"GITHUB_SHA\"])",
        "True",1)}),
        "ALPACA_ONE_SHOT_SOURCE_PREFLIGHT_DRIFT")
    bad(lambda x:x.update({shadow:x[shadow].replace(
        'args+=(--rotate-unknown)', 'echo SKIP_ROTATION',1)}),
        "ALPACA_SCHEDULED_PRICE_ROTATION_MISSING")
    bad(lambda x:x.update({shadow:x[shadow].replace(
        "Quota-free scheduled root ASOF and latest-main preflight",
        "DISABLED scheduled root preflight",1)}),
        "ALPACA_SCHEDULED_PREFLIGHT_ORDER_DRIFT")
    personal="xray-personal-full-universe-sip-coverage.yml"
    bad(lambda x:x.update({personal:x[personal].replace(
        "python nasdaq-xray/personal_sip_head_preflight.py --check",
        "echo SKIP_MAIN_SHA_PREFLIGHT",1)}),
        "PERSONAL_SIP_VENDOR_PREFLIGHT_MISSING")
    bad(lambda x:x.update({personal:x[personal].replace(
        "steps.source.outputs.ready == 'true'",
        "true",1)}),
        "PERSONAL_SIP_ZERO_QUOTA_PREFLIGHT_DRIFT")
    print("XRAY_ALL_WORKFLOW_TRIGGER_AUDIT_SELFTEST=PASS_18_NEGATIVES_"+str(len(EXPECTED))+"_REVIEWED_CRONS_ZERO_ISSUE_WRITERS")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--selftest",action="store_true")
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.selftest:selftest();return
    if not a.out:p.error("--out required")
    result=inventory(read_files())
    a.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print("XRAY_ALL_WORKFLOW_SCHEDULE_INVENTORY="+result["contract_status"])
    print("XRAY_ALL_WORKFLOW_YAML_FILES="+str(result["total_workflow_yaml_files"]))
    print("XRAY_ALL_WORKFLOW_SCHEDULES="+str(result["scheduled_count"]))
    print("XRAY_ALL_WORKFLOW_ISSUE_WRITERS="+str(len(result["issue_writers"])))
    if result["blockers"]:
        print("XRAY_ALL_WORKFLOW_BLOCKERS="+json.dumps(result["blockers"]))
        raise SystemExit(2)

if __name__=="__main__":main()

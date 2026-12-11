"""Build the December 11 visual update offline from an approved, answer-free capture."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
import csv
from decimal import Decimal
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import posixpath
import re
from shutil import copy2, copytree
import statistics
from urllib.parse import urlsplit, urlunsplit

from benchmark import canonical
from publish_celeris_images_2026_10_26 import money as old_money
from publish_local_images_2026_10_25 import categories_html, is_local
from validate_llm_image_reference_2026_10_25 import percentile

ROOT = Path(__file__).resolve().parents[1]
NAME = 'hosted_refresh_2026-12-11'
DATE = '2026-12-11'
PREVIOUS = ROOT/'results/releases/native_updates_2026-10-30'
PAIRWISE_BASE = ROOT/'results/releases/fastino_2026-10-23'
DESTINATION = ROOT/'results/releases'/NAME
ARCHIVE = ROOT/'results/archives/presentation_before_december11_2026'
SITE = 'https://etsabary.github.io/visual-decision-benchmark/report.html'
BANK = ROOT/'data/questions.jsonl'
OLD_LLM = ROOT/'results/releases/llm_reference_2026-10-25'
ASSET_FILE = PREVIOUS/'original_asset_manifest.json'
PNG_FILE = OLD_LLM/'image_variant_manifest.json'
ORDER_FILE = OLD_LLM/'llm_execution_protocol.json'
ORIGINAL = 'Original reviewed mixed PNG/JPEG, exact bytes'
PNG = 'PNG-lossless-from-reviewed-decoded-RGB-v1'
MODEL_IDS = ('terra61','snap13','drex12','liquid13')
REQUESTED = dict(zip(MODEL_IDS, ('openai/gpt-6.1-terra','subq-snap-1.3','drex-max-v1.2','liquid/d1.3-ultra')))
COMPARATORS = {'terra61':('reference_sol',),'liquid13':('liquid11_decision','liquid_ultra')}
STATUS_SET = {'complete','single_image_subset','speed_stop','failure_stop','accuracy_stop','admission_blocked','access_blocked','collection_stop'}
HISTORICAL = ('README.md','docs/report.html','docs/sitemap.xml')
TIMING_FIELDS = {
    'model_id','item_id','family_id','request_index','attempt','status','latency_ms','question_sha256',
    'request_sha256','response_sha256','image_sha256','input_tokens','output_tokens','reported_cost_usd',
    'model_returned','reasoning_tokens','reasoning_text_present','provider','http_status',
    'tariff_estimate_usd','image_tokens','pricing_scenario_usd','date_toronto','request_body_bytes','probabilities_valid',
}
HASH = re.compile(r'[a-f0-9]{64}')


def load(path):
    return json.loads(Path(path).read_text())


def rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def packet(value):
    return sha256(canonical(value)).hexdigest()


def write(path, text):
    Path(path).write_text(text.rstrip()+'\n', encoding='utf-8')


def dump(path, value):
    write(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def historical(name):
    catalog = ARCHIVE/'manifest.json'
    if catalog.exists():
        path = ARCHIVE/name
        assert digest(path) == load(catalog)['files'][name]
        return path
    return ROOT/name


def bank_inputs():
    questions = {q['candidate_id']:q for q in rows(BANK)}
    order = load(ORDER_FILE)['question_order']
    assets = {ORIGINAL:load(ASSET_FILE)['assets'], PNG:load(PNG_FILE)['assets']}
    assert len(order) == len(questions) == 200 and set(order) == set(questions)
    assert all(len(a)==227 for a in assets.values())
    return questions,order,assets


def timing_record(row, model, question, assets, variant):
    """Only retain the public timing/provenance fields from the approved input."""
    assert row.get('model_id',model)==model and row['attempt']==1
    assert row['family_id']==question['family_id']
    assert row['question_sha256']==packet(question)
    assert row['image_sha256']==[assets[variant][a]['sha256'] for a in question['asset_ids']]
    assert all(HASH.fullmatch(row[name]) for name in ('request_sha256','response_sha256'))
    assert type(row['latency_ms']) in (float,int) and 0 < row['latency_ms'] < float('inf')
    fields = {key:row[key] for key in sorted(TIMING_FIELDS) if key in row}
    return {**fields,'model_id':model}


def monetary_fields(outcome, times):
    c = deepcopy(outcome['cost'])
    assert set(c) <= {'basis','known_api_usd','reported_records','tariff_estimate_usd','estimate_records','pricing_scenario_usd','qualification'}
    receipts = [Decimal(str(r['reported_cost_usd'])) for r in times if r.get('reported_cost_usd') is not None]
    estimates = [Decimal(str(r['tariff_estimate_usd'])) for r in times if r.get('tariff_estimate_usd') is not None]
    bases=('api_reported','tariff_estimate','unknown','free_access')
    if c['basis'] not in bases:
        c['qualification']=c['basis']
        c['basis']='api_reported' if receipts else 'tariff_estimate' if estimates else 'unknown'
    assert all(f.is_finite() and f>=0 for f in receipts+estimates)
    assert len(receipts)==c['reported_records'] and len(estimates)==c.get('estimate_records',0)
    assert c['known_api_usd'] is None if not receipts else Decimal(str(c['known_api_usd']))==sum(receipts)
    assert c.get('tariff_estimate_usd') is None if not estimates else Decimal(str(c['tariff_estimate_usd']))==sum(estimates)
    if c['basis']=='api_reported':
        assert receipts and not estimates
    elif c['basis']=='tariff_estimate':
        assert estimates and not receipts
    else:
        assert not receipts and not estimates
    return c


def previous_rows():
    return load(PREVIOUS/'summary.json')


def normalize_pairs(pairs):
    names={'terra_correct':'new','sol_correct':'reference','terra_only_correct':'new_only','sol_only_correct':'reference_only'}
    def normalize(pair):
        return {names.get(k,k):{key:normalize(p) for key,p in v.items()}
                if k in ('families','image_count_groups') else v for k,v in pair.items()}
    return {m:normalize(p) for m,p in pairs.items()}


def model_fields(model, row, times):
    count = len(times)
    status = row['status']
    assert count == row['n'] and status in STATUS_SET
    assert type(row['correct']) is int and type(row['usable']) is int
    assert 0<=row['correct']<=row['usable']<=count
    assert row['usable']==sum(r['status']=='ok' for r in times)
    assert row['model_requested']==REQUESTED[model]
    assert row['image_variant']==(PNG if model=='terra61' else ORIGINAL)
    assert all(type(p['correct']) is int and 0<=p['correct']<=p['usable']<=p['n']<=10 for p in row['families'].values())
    cohort = Counter(r['family_id'] for r in times)
    assert {k:p['n'] for k,p in row['families'].items() if p['n']}==cohort
    usable = Counter(r['family_id'] for r in times if r['status']=='ok')
    assert {k:p['usable'] for k,p in row['families'].items() if p['usable']}==usable
    assert sum(p['correct'] for p in row['families'].values())==row['correct']
    if status=='complete':
        assert count==200
        assert all(p['n']==10 for p in row['families'].values()) and len(row['families'])==20
    elif status=='single_image_subset':
        assert count==177
    else:
        assert count<200 and row.get('reason')
    if status in ('admission_blocked','access_blocked'):
        assert count==0
    elapsed = [r['latency_ms'] for r in times]
    stats = {'mean_ms':statistics.mean(elapsed),'median_ms':statistics.median(elapsed),'p95_ms':percentile(elapsed)} if elapsed else dict.fromkeys(('mean_ms','median_ms','p95_ms'))
    # Preserve all first attempts in the median and the denominator.
    for k,v in stats.items():
        if row.get(k) is not None:
            assert abs(row[k]-v)<1e-7,(model,k,row[k],v)
    for n in range(20,count+1):
        med = statistics.median(elapsed[:n])
        bad = sum(r['status']!='ok' for r in times[:n])
        if n<count or status in ('complete','single_image_subset'):
            assert med<=2000 and 20*bad<n
        elif status=='speed_stop':
            assert med>2000
        elif status=='failure_stop':
            assert 20*bad>=n
    if status=='accuracy_stop':
        assert model=='terra61' and count==100 and row['correct']<50
    if model=='terra61':
        assert all(r.get('reasoning_tokens')==0 and r.get('reasoning_text_present') is False for r in times if r['status']=='ok')
        assert row.get('explicit_zero_reasoning_count',row['usable'])==row['usable']
    if model=='liquid13':
        assert row.get('provider')=='Liquid'
        assert all(r.get('provider','Liquid')=='Liquid' for r in times if r['status']=='ok')
    cost = monetary_fields(row,times)
    cfg = {k:deepcopy(row[k]) for k in ('label','route','model_requested','image_variant','n','correct','usable',
           'families','status','reason','admission','notes','matched','counter_note','reasoning_verification','provider',
           'pause_after_request_indices','declared_snapshot','image_count_distribution') if k in row}
    if 'paired' in row:
        cfg['paired']=normalize_pairs(row['paired'])
    identity = Counter(r.get('model_returned') or 'unreported' for r in times)
    if row.get('returned_counts') is not None:
        assert row['returned_counts']==identity
    seen = set(identity)-{'unreported'}
    if row.get('model_returned') and seen:
        assert {row['model_returned']}==seen
    assert len(seen)<=1
    cfg.update(model_id=model,date=DATE,model_kind='llm_reference' if model=='terra61' else 'hosted_decision',
               execution_location='hosted',complete=status=='complete',reused=False,accuracy=row['correct']/count if count else None,
               accuracy_usable=row['correct']/row['usable'] if row['usable'] else None,
               returned_counts=dict(identity),status_counts=dict(Counter(r['status'] for r in times)),retries=0,cost=cost,
               reported_input_tokens=sum(r['input_tokens'] or 0 for r in times),
               reported_output_tokens=sum(r['output_tokens'] or 0 for r in times),
               missing_input_token_rows=sum(r['input_tokens'] is None for r in times),
               missing_output_token_rows=sum(r['output_tokens'] is None for r in times),
               known_reasoning_token_rows=sum(r.get('reasoning_tokens') is not None for r in times),
               reported_reasoning_text=sum(r.get('reasoning_text_present') is True for r in times),**stats)
    if row.get('model_returned'):
        cfg['returned_identity'] = row['model_returned']
    if model=='terra61':
        cfg['explicit_zero_reasoning_count']=row['usable']
    basis = cost['basis']
    estimate = cost.get('tariff_estimate_usd')
    reported = cost['known_api_usd']
    value = estimate if basis=='tariff_estimate' else reported
    cfg.update(public_free_access=basis=='free_access',
               cost_source='usage_times_published_tariff' if basis=='tariff_estimate' else basis,
               usage_based_core_cost_usd=estimate,
               core_cost=dict(known_api_usd=reported,reported_records=cost['reported_records'],
                              missing_api_records=count-cost['reported_records'],accounted_usd=value),
               core_cost_per_1000_known_usd=str(Decimal(str(value))*1000/count) if value is not None and status=='complete' else None)
    return cfg


def aggregate(old, models):
    s = deepcopy(old)
    pairwise = s.pop('leader_pairwise')
    pairwise_base = load(PAIRWISE_BASE/'summary.json')
    assert pairwise==pairwise_base['leader_pairwise']
    admitted = [m for m in MODEL_IDS if models[m]['complete']]
    for m in admitted:
        s['models'][m] = models[m]
    native = [m for m in admitted if m!='terra61']
    superseded = {'liquid_ultra':s['models'].pop('liquid_ultra')} if 'liquid13' in admitted else {}
    s.update(version='visual-hosted-refresh-20261211-v1',updated_date_toronto=DATE,
             prior_summary_sha256=digest(PREVIOUS/'summary.json'),added_model_ids=admitted,
             complete_routes=len(s['models']),measured_complete_routes=len(s['models'])+len(superseded),
             hosted_model_count=old['hosted_model_count']+len(native)-len(superseded),
             complete_first_attempt_cases=len(s['models'])*200,
             measured_complete_first_attempt_cases=(len(s['models'])+len(superseded))*200,
             decision_models_ranked=old['decision_models_ranked']+len(native)-len(superseded),
             decision_models_reviewed=old['decision_models_reviewed']+3,
             decision_model_ids=[m for m in old['decision_model_ids']+native if m not in superseded],
             reference_model_ids=old['reference_model_ids']+(['terra61'] if 'terra61' in admitted else []),
             complete_llm_reference_count=old['complete_llm_reference_count']+int('terra61' in admitted),
             llm_references_tested=old['llm_references_tested']+int(bool(models['terra61']['n'])),
             december11_outcomes=models,
             december11_first_attempts=sum(m['n'] for m in models.values()),
             llm_reference_first_attempt_cases=old['llm_reference_first_attempt_cases']+models['terra61']['n'],
             partial_llm_first_attempt_cases=old['partial_llm_first_attempt_cases']+(0 if models['terra61']['complete'] else models['terra61']['n']),
             new_complete_models=old['new_complete_models']+len(native),
             superseded_models=superseded,
             historical_leader_pairwise=dict(base_release=PAIRWISE_BASE.name,
                 base_date_toronto=pairwise_base['updated_date_toronto'],leader_model_id=pairwise_base['rank_order'][0],
                 pairs=pairwise),
             rank_order=sorted(s['models'],key=lambda id:(-s['models'][id]['correct'],s['models'][id]['median_ms'])))
    return s


def approved(source, path):
    gate = load(path)
    assert gate['publication_approved'] is True
    hashes = gate['source_files_sha256']
    assert {'publication_input.json','timing_evidence.jsonl'}<=hashes.keys()
    for name,value in hashes.items():
        file = (source/name).resolve()
        assert file.is_relative_to(source.resolve()) and digest(file)==value, name
    return {name:hashes[name] for name in ('publication_input.json','timing_evidence.jsonl')}


def read_capture(source):
    capture = load(source/'publication_input.json')
    assert capture['question_sha256']==digest(BANK) and set(capture['models'])==set(MODEL_IDS)
    assert capture.get('timing_evidence_sha256',digest(source/'timing_evidence.jsonl'))==digest(source/'timing_evidence.jsonl')
    questions, order, assets = bank_inputs()
    records = rows(source/'timing_evidence.jsonl')
    assert {r['model_id'] for r in records}<=set(MODEL_IDS)
    models = {}
    timings = []
    for model in MODEL_IDS:
        proposal = capture['models'][model]
        raw_rows = sorted((r for r in records if r['model_id']==model),key=lambda r:r['request_index'])
        intended = [id for id in order if len(questions[id]['asset_ids'])==1] if proposal['status']=='single_image_subset' else order
        assert [(r['request_index'],r['item_id']) for r in raw_rows] == list(enumerate(intended[:len(raw_rows)],1))
        clean = [timing_record(r,model,questions[r['item_id']],assets,proposal['image_variant']) for r in raw_rows]
        models[model] = model_fields(model,proposal,clean)
        timings.extend(clean)
    return models,timings


def money(row, normalized=False):
    if 'cost' not in row:
        return old_money(row,normalized)
    basis = row['cost']['basis']
    if basis=='unknown':
        return 'Unknown'
    if basis=='free_access':
        return 'Free access†'
    m = row['core_cost_per_1000_known_usd'] if normalized else row['core_cost']['accounted_usd']
    if m is None:
        return '—'
    prefix = '~' if basis=='tariff_estimate' else ''
    n = row['cost'].get('estimate_records',0) if basis=='tariff_estimate' else row['cost']['reported_records']
    return prefix+'$'+f'{Decimal(str(m)):.6f}'+('*' if n<row['n'] else '')


def write_csv(path, fields, data):
    with path.open('w',newline='',encoding='utf-8') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow(fields)
        writer.writerows(data)


def outcome_text(row):
    if not row['n']:
        return 'Admission only'
    return f"{row['correct']}/{row['n']} ({row['accuracy']:.1%})"


def status_text(row):
    return {
        'complete':'Full 200-question run',
        'single_image_subset':'177 single-image questions',
        'speed_stop':'Speed stop',
        'failure_stop':'Usability stop',
        'accuracy_stop':'Accuracy stop',
        'admission_blocked':'Image admission blocked',
        'access_blocked':'Access blocked',
        'collection_stop':'Collection stopped',
    }[row['status']]


def timing_text(row):
    if not row['n']:
        return '—'
    return f"{row['median_ms']:,.0f} / {row['p95_ms']:,.0f} ms"


def category_profiles(s, model):
    row = s['december11_outcomes'][model]
    if not row['complete']:
        return []
    categories = s['families']
    ordered = sorted(row['families'], key=lambda f:(row['families'][f]['correct'],f))
    high = sorted(ordered[-2:],key=lambda f:(-row['families'][f]['correct'],f))
    low = ordered[:2]
    def scores(xs):
        return ' and '.join(f"{categories[f]['name']} ({row['families'][f]['correct']}/10)" for f in xs)
    parts=[f"Its highest-scoring categories included {scores(high)}. Its lowest scores were {scores(low)}."]
    for comparison in COMPARATORS.get(model,()):
        old=(s['models']|s['superseded_models'])[comparison]
        delta=row['correct']-old['correct']
        parts.append(f"Compared with {old['label']} on the same questions, the overall score changed by {delta:+d} correct. "
                     f"Median latency was {row['median_ms']:,.0f} ms versus {old['median_ms']:,.0f} ms in the earlier session.")
        paired=row.get('paired',{}).get(comparison)
        if paired and paired.get('n')==200:
            parts.append(f"It answered {paired['new_only']} items that {old['label']} missed, and missed {paired['reference_only']} items that {old['label']} got right.")
        if model=='terra61' and row['cost']['basis']=='api_reported' and not row['core_cost']['missing_api_records']:
            parts.append(f"Reported cost for the 200 questions was {money(row)} versus {money(old)} for Sol.")
    return parts


def native_tradeoffs(s):
    native=[s['december11_outcomes'][m] for m in MODEL_IDS[1:] if s['december11_outcomes'][m]['complete']]
    if len(native)<2:
        return ''
    accuracy=max(native,key=lambda m:m['correct'])
    median=min(native,key=lambda m:m['median_ms'])
    return (f"Among the new native routes, {accuracy['label']} answered the most correctly ({accuracy['correct']}/200). "
            f"{median['label']} had the lowest median latency ({median['median_ms']:,.0f} ms). "
            'Each category contains ten questions, so one answer changes its category score by ten percentage points.')


def evidence_links(base, entries):
    return ' · '.join(f'[{label}]({base}/{name})' if base else f'[{label}]({name})' for label,name in entries)


def narrative(s, links):
    models = s['december11_outcomes']
    result=['## December 11 visual results', '',
            '| Route | Scope | Correct | Usable | Median / p95 | USD cost for scored calls |',
            '| --- | --- | ---: | ---: | ---: | ---: |']
    for mid in MODEL_IDS:
        m=models[mid]
        result.append(f"| {m['label']} | {status_text(m)} | {outcome_text(m)} | {m['usable']}/{m['n']} | {timing_text(m)} | {money(m)} |")
    result.extend(['', 'The 200-question ranking includes only complete runs. The results above retain the denominator actually attempted for each route. '
                   'A tilde marks a tariff estimate. An asterisk marks missing charge or estimate records. Unknown cost indicates unavailable monetary telemetry.'])
    result.extend(['',evidence_links(links,(
        ('Current aggregate scores','summary.json'),('Leaderboard CSV','leaderboard.csv'),
        ('Category scores CSV','family_scores.csv'),('Answer-free timing and usage','timing_evidence.jsonl')))])
    if tradeoffs:=native_tradeoffs(s):
        result.extend(['',tradeoffs])
    if s['superseded_models']:
        old=s['superseded_models']['liquid_ultra']
        previous=SITE.replace('/report.html',f'/{PREVIOUS.name}/report.html')
        result.extend(['',f"Liquid d1.3-ultra takes the prior Ultra entry's place in the active ranking. Liquid d1-ultra's "
                       f"{old['correct']}/200 remains in the version comparison and the [October 30 archive]({previous}). "
                       'Liquid d1.1 remains in the ranking as the standard-tier model.'])
    for mid in MODEL_IDS:
        m=models[mid]
        result.extend(['',f"### {m['label']}",''])
        paragraphs=category_profiles(s,mid)
        if m.get('reason'):
            paragraphs.append(m['reason'])
        note=m.get('notes',[])
        notes=[note] if isinstance(note,str) else note
        paragraphs.extend(p for p in notes if not p.startswith('Reasoning was disabled explicitly.'))
        if m['cost'].get('qualification'):
            paragraphs.append(re.sub(r'; ([a-z])',lambda match:'. '+match[1].upper(),m['cost']['qualification']))
        if m.get('counter_note'):
            paragraphs.append(m['counter_note'])
        if mid=='terra61' and m.get('reasoning_verification'):
            paragraphs.append(m['reasoning_verification'])
        if m['n'] and mid!='terra61':
            paragraphs.append(f"The route reported {m['reported_output_tokens']:,} native output-accounting tokens over {m['n']-m['missing_output_token_rows']} requests.")
        ach=m.get('admission',{})
        if isinstance(ach,dict):
            if ach.get('summary'):
                paragraphs.append(ach['summary'])
            elif ach.get('attempted'):
                paragraphs.append(f"Synthetic input admission passed {ach['passed']}/{ach['attempted']} checks"+
                                  (', including a check that targeted the third image.' if ach.get('third_image_targeted') else '.'))
        observed=', '.join(k for k in m['returned_counts'] if k!='unreported')
        body=observed or (m.get('returned_identity') if m['n'] else None)
        paragraphs.append(f"The route was {m['route']}. It requested `{m['model_requested']}`."+(f" Returned identity was `{body}`." if body else ''))
        if m.get('declared_snapshot'):
            paragraphs.append(f"The provider catalogue declared `{m['declared_snapshot']}` for that route.")
        result.extend(['\n\n'.join(paragraphs)])
    result.extend(['', 'Terra used the exact lossless PNG inputs previously used by Sol. New native decision routes used the original reviewed PNG/JPEG files. '
                        'Image order, question text, rules and choices stayed fixed. The response clock includes connection, upload and full response. '
                        'Admission probes are outside scores and scored costs. All scored records are first attempts. '
                        'Native output-token counts are accounting telemetry, with no independent attestation about internal generation.',
                   '', evidence_links(links, (('Model outcomes','model_outcomes.json'),
                        ('Execution protocol','execution_protocol.json'),('Audit','audit_receipt.json'))), ''])
    return '\n'.join(result)


def complete_table(s):
    columns = ['Model','Type / inputs','Correct / 200','Accuracy','Usable','Mean','Median','p95','200 cost / basis','Cost / 1,000','Date']
    output = ['| '+' | '.join(columns)+' |','| '+' | '.join(['---','---']+['---:']*8+['---'])+' |']
    for mid in s['rank_order']:
        m=s['models'][mid]
        text = m.get('image_variant',ORIGINAL)
        role= 'LLM reference · reasoning off' if mid in s['reference_model_ids'] else 'Local RTX 2060 6 GB' if is_local(m) else 'Hosted decision'
        variant= 'PNG' if 'lossless' in text else 'original PNG/JPEG'
        if mid=='celeris11_decision':
            variant='PNG · resolution 1120'
        date=m['date']+(' (reused)' if m['reused'] else '')
        values=[m['label'],f'{role} · {variant}',f'{m["correct"]}/200',f'{m["accuracy"]:.1%}',f'{m["usable"]}/200',
                *[f'{m[k]:.0f} ms' for k in ('mean_ms','median_ms','p95_ms')],money(m),money(m,True),date]
        output.append('| '+' | '.join(values)+' |')
    return '\n'.join(output)


def html_summary(s, original):
    table = next(p.group() for p in re.finditer(r'<table\b.*?</table>',original,re.S) if 'data-summary-model=' in p.group())
    head=table.split('<tbody>',1)[0]+'<tbody>'
    old_rows={re.search(r'data-summary-model="([^"]+)"',row).group(1):row
              for row in re.findall(r'<tr\b[^>]*data-summary-model=.*?</tr>',table,re.S)}
    out=[]
    for mid in s['rank_order']:
        if mid in old_rows:
            out.append(old_rows[mid])
            continue
        m=s['models'][mid]
        ref=m['model_kind']=='llm_reference'
        badge='<span class="reference-badge">LLM · reasoning off · PNG</span>' if ref else '<small>Hosted decision · original PNG/JPEG</small>'
        row=f'<tr class="{"llm-reference" if ref else "hosted-model"}" data-summary-model="{mid}"><th scope="row">{escape(m["label"])}{badge}</th><td>{m["correct"]}/200</td><td class="accuracy" data-ratio="{m["accuracy"]}">{m["accuracy"]:.1%}</td><td>{m["usable"]}/200</td>'
        for key in ('mean_ms','median_ms','p95_ms'):
            val=m[key]
            color='#d9eee2' if val<=500 else '#fff1c9' if val<=1000 else '#ffdfc2' if val<=2000 else '#f4ced6'
            row+=f'<td style="background:{color}">{val:.0f} ms</td>'
        val=m['core_cost_per_1000_known_usd']
        color='#edf1f5' if val is None else '#d9eee2' if float(val)<=.05 else '#fff1c9' if float(val)<=.15 else '#ffdfc2' if float(val)<=.5 else '#f4ced6'
        row+=''.join(f'<td style="background:{color}">{escape(money(m,flag))}</td>' for flag in (False,True))
        out.append(row+f'<td>{m["date"]}</td></tr>')
    return table,head+''.join(out)+'</tbody></table>'


def html_categories(s):
    band=categories_html(s)
    for mid in s['reference_model_ids']:
        label=escape(s['models'][mid]['label'])
        band=band.replace(f'<tr class="hosted-model" data-model="{label}">',f'<tr class="llm-reference" data-model="{label}">')
        band=band.replace(f'<th scope="row">{label}</th>',f'<th scope="row">{label}<span class="reference-badge">LLM · reasoning off · PNG</span></th>')
    return band


def cohort_text(s):
    return (f"{s['complete_routes']} active complete routes on 200 questions each, including {s['hosted_model_count']} hosted decision models, "
            f"{s['local_model_count']} local decision models and {s['complete_llm_reference_count']} reasoning-off LLM references")


def current_intro(s):
    leader=s['models'][s['rank_order'][0]]
    return (f"The comparison contains **{cohort_text(s)}**. Each route covers the same 20 categories. "
            f"**{leader['label']}** leads the observed comparison at **{leader['correct']}/200 ({leader['accuracy']:.1%})**. "
            f"There are {s['measured_complete_routes']} complete measurements across the active comparison and its archive. "
            "All 22 October 30 measurements and the earlier partial and single-image comparisons remain available.")


def readme(s):
    old=historical('README.md').read_text()
    start=old.index('The comparison contains')
    end=old.index('## New:177',start)
    intro=current_intro(s)+'\n\n'+f'[Open the colour-coded report]({SITE})\n\n'
    intro+=f'![Accuracy, speed and cost](results/releases/{NAME}/overview.png)\n\n'
    intro+='**Colour key:** blue = hosted decisions, purple = local CUDA, gold frame = adaptive AutoThink, pale yellow = reasoning-off LLM references.\n\n'
    intro+=narrative(s,f'results/releases/{NAME}')+'\n'
    text=old[:start]+intro+old[end:]
    start=text.index('## Overall results');end=text.index('\n## ',start+1)
    text=text[:start]+'## Overall results\n\n'+complete_table(s)+'\n'+text[end:]
    return historical_labels(text,s)


def historical_labels(text,s):
    for stem in [f'abilities_{i}' for i in range(1,5)]:
        text=text.replace(f'{PREVIOUS.name}/{stem}',f'{NAME}/{stem}')
    for old,new in [('Aggregate results','October 27 aggregate results'),('Category CSV','October 27 category CSV'),
                    ('New timing/usage','October 27 timing and usage'),('New method','October 27 method')]:
        text=text.replace(f'>{old}</a>',f'>{new}</a>').replace(f'[{old}](',f'[{new}](')
    return (text.replace('Amos, Fastino and D3 Turbo retain the three highest full-bank scores.',
                         'Amos, Fastino and D3 Turbo held the three highest full-bank scores in the October 30 release.')
                .replace('Why Sol is the strongest non-reasoning-capable LLM reference',
                         'Why Sol was selected as the October 25 reasoning-off LLM reference')
                .replace('Fastino\'s separate text lead does not make it the image leader.',
                         'Fastino led the earlier text comparison and placed second in the October 30 image comparison.')
                .replace('full 440-cell category matrix',f"full {s['complete_routes']*20}-cell category matrix"))


def page(s):
    from markdown import markdown
    old=historical('docs/report.html').read_text()
    start=old.index('<p>The comparison contains')
    end=old.index('<section id="single-image-subset">',start)
    intro=markdown(current_intro(s))
    lead=(intro+f'<p><a href="{NAME}/overview.svg">Open the full-size accuracy, speed and cost figure</a></p>'
          f'<p><img alt="Accuracy, speed and cost" src="{NAME}/overview.png" /></p>'
          '<p><strong>Colour key</strong> Blue marks hosted decisions, purple marks local CUDA, gold frames adaptive AutoThink, '
          'and pale yellow marks reasoning-off LLM references.</p>')
    update=markdown(narrative(s,NAME),extensions=['tables'])
    update=update.replace('<table>','<div class="table-scroll"><table>',1).replace('</table>','</table></div>',1)
    lead+='<section id="december11-update">'+update+'</section>'
    text=old[:start]+lead+old[end:]
    styles=('#december11-update{scroll-margin-top:118px} #december11-update .table-scroll table{min-width:680px} '
            '#december11-update th:first-child{text-align:left} #december11-update p{max-width:1100px}')
    text=text.replace('</style>',styles+'\n</style>',1)
    text=text.replace('<a href="#">Overview</a>','<a href="#">Overview</a><a href="#december11-update">December 11 results</a>',1)
    text=text.replace('>New 177-item comparison<','>177-image subset<',1)
    a,b=html_summary(s,text)
    text=text.replace(a,b,1)
    start=text.index('<label class="filter">');end=text.index('<h2 id="what-the-categories-test"',start)
    charts=['Objects, space and routes','Transformations, rules and state','Diagrams and documents','Comparison, perspective and uncertainty']
    links=' · '.join(f'<a href="{NAME}/abilities_{i}.svg">{title}</a>' for i,title in enumerate(charts,1))
    text=text[:start]+'<p>Download category figures. '+links+'</p>'+html_categories(s)+'\n'+text[end:]
    text=re.sub(r'<title>.*?</title>',f"<title>Image decisions · {s['complete_routes']} complete routes</title>",text,count=1)
    text=re.sub(r'<meta name="description" content="[^"]*"\s*/?>',
                '<meta name="description" content="'+escape(cohort_text(s),quote=True)+'.">',text,count=1)
    text=re.sub(r'<footer>.*?</footer>','<footer>Updated December 11, 2026. All 22 October 30 measurements preserved.</footer>',text,count=1)
    return historical_labels(text,s)


def dated_links(body):
    def rebase(match):
        field,url=match.groups()
        u=urlsplit(url)
        if u.scheme or u.netloc or not u.path:
            return match.group()
        path=u.path.removeprefix(NAME+'/') if u.path.startswith(NAME+'/') else posixpath.join('..',u.path)
        return f'{field}="{urlunsplit(("", "", path, u.query, u.fragment))}"'
    return re.sub(r'(href|src)="([^"]+)"',rebase,body)


def plots(s, output):
    import textwrap
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    from matplotlib.patches import Patch
    import numpy as np
    from plot_native_images import cost_color, speed_color

    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'svg.hashsalt':NAME,'svg.fonttype':'none'})
    ink='#182f43'
    models=[s['models'][i] for i in s['rank_order']]
    labels=[m['label']+(' †' if m['reused'] else '') for m in models]
    colors=['#f2d46b' if i in s['reference_model_ids'] else '#7c3aed' if is_local(m) else '#16728c'
            for i,m in zip(s['rank_order'],models)]
    y=np.arange(len(models))

    def save(fig, name):
        fig.savefig(output/(name+'.png'),dpi=150,bbox_inches='tight',facecolor='white',metadata={'Software':NAME})
        fig.savefig(output/(name+'.svg'),bbox_inches='tight',facecolor='white',metadata={'Date':None,'Creator':NAME})
        svg=output/(name+'.svg')
        write(svg,'\n'.join(line.rstrip() for line in svg.read_text().splitlines()))
        plt.close(fig)

    fig,axes=plt.subplots(1,3,sharey=True,figsize=(17.5,3.3+len(models)*.39),
                          gridspec_kw={'width_ratios':[1.24,1,1.22]})
    score,speed,cost=axes
    score.barh(y,[100*m['accuracy'] for m in models],height=.65,color=colors)
    score.set_yticks(y,labels)
    score.set_xlim(0,106)
    score.invert_yaxis()
    score.axvline(100*s['random_uniform_baseline'],color='#85949f',linestyle=':',linewidth=1)
    score.set_title('Accuracy on 200 questions',loc='left',weight='bold')
    speed.barh(y,[m['median_ms'] for m in models],height=.65,color=[speed_color(m['median_ms']) for m in models])
    speed_limit=max(m['median_ms'] for m in models)*1.2
    speed.set_xlim(0,speed_limit)
    speed.set_title('Median response · ms',loc='left',weight='bold')
    paid=[float(m['core_cost_per_1000_known_usd']) for m in models if m.get('core_cost_per_1000_known_usd') is not None]
    cost_limit=max(paid,default=.05)*1.22
    cost.set_xlim(0,cost_limit)
    cost.set_title('Cost per 1,000 · USD',loc='left',weight='bold')
    for index, m in enumerate(models):
        score.text(100*m['accuracy']+1,index,f"{m['correct']}/200 · {m['accuracy']:.1%}",va='center',fontsize=9)
        speed.text(m['median_ms']+speed_limit*.012,index,f"{m['median_ms']:,.0f}",va='center',fontsize=9)
        amount=m.get('core_cost_per_1000_known_usd')
        if amount is None:
            cost.text(cost_limit*.012,index,money(m,True),va='center',fontsize=9,color='#526579')
        else:
            value=float(amount)
            cost.barh(index,value,height=.65,color=cost_color(value))
            cost.text(value+cost_limit*.012,index,money(m,True),va='center',fontsize=9)
    for axis in axes:
        axis.spines[['top','right','left']].set_visible(False)
        axis.tick_params(axis='y',length=0)
        axis.grid(axis='x',alpha=.13)
        axis.set_axisbelow(True)
    fig.suptitle(f"Image-grounded decisions · {s['complete_routes']} active routes",x=.02,y=.992,ha='left',fontsize=21,weight='bold',color=ink)
    fig.legend(handles=[Patch(color='#16728c',label='Hosted decision'),Patch(color='#7c3aed',label='Local CUDA'),
                        Patch(color='#f2d46b',label='Reasoning-off LLM')],loc='upper left',bbox_to_anchor=(.015,.965),ncol=3,frameon=False)
    fig.text(.02,.017,'† Earlier measurement or free access, as marked. ~ Published tariff estimate. * Missing charges or charge estimates.\n'
             'Speed bands (green/yellow/orange/red) ≤500 ms / ≤1,000 ms / ≤2,000 ms / higher.\n'
             'Cost bands (green/yellow/orange/red) ≤$0.05 / ≤$0.15 / ≤$0.50 / higher per 1,000. Unmetered local cost, free access and unknown cost are labelled.',
             fontsize=9,color='#4e6477',va='bottom')
    fig.tight_layout(rect=(0,.085,1,.93),w_pad=3)
    save(fig,'overview')

    cmap=LinearSegmentedColormap.from_list('accuracy',['#fff4d0','#d5ebce','#77c5c8','#338bac','#183f7a'])
    family_order=list(s['families'])
    headings=['Objects, space and routes','Transformations, rules and state',
              'Reasoning from diagrams and documents','Comparison, perspective and uncertainty']
    for block,heading in enumerate(headings):
        families=family_order[5*block:5*(block+1)]
        correct=np.array([[m['families'][f]['correct'] for f in families] for m in models])
        fig,axis=plt.subplots(figsize=(12.5,2.3+len(models)*.38))
        im=axis.imshow(correct,vmin=0,vmax=10,cmap=cmap,aspect='auto')
        axis.set_yticks(y,labels)
        for tick,color in zip(axis.get_yticklabels(),colors):
            tick.set_color('#795b00' if color=='#f2d46b' else color)
        axis.set_xticks(range(5),['\n'.join(textwrap.wrap(s['families'][f]['name'],23))+f'\n({f}, n=10)' for f in families])
        axis.tick_params(length=0,pad=8)
        for (x,j),value in np.ndenumerate(correct):
            axis.text(j,x,f'{value}/10',ha='center',va='center',fontsize=11,color='white' if value>=7 else ink)
        for spine in axis.spines.values():
            spine.set_visible(False)
        bar=fig.colorbar(im,ax=axis,pad=.025,fraction=.025)
        bar.set_ticks([0,2.5,5,7.5,10],labels=['0%','25%','50%','75%','100%'])
        fig.suptitle(heading,x=.04,y=.99,ha='left',fontsize=18,weight='bold',color=ink)
        fig.text(.04,.014,'Each cell is correct / 10. Rows follow the overall comparison. † Earlier measurement reused.',fontsize=9,color='#4e6477')
        fig.tight_layout(rect=(0,.05,1,.96))
        save(fig,'abilities_'+str(block+1))


def protocol():
    _,order,_=bank_inputs()
    return dict(question_sha256=digest(BANK),question_order=order,questions=200,families=20,
                original_asset_manifest_sha256=digest(ASSET_FILE),terra_png_manifest_sha256=digest(PNG_FILE),
                original_execution_protocol_sha256=digest(ORDER_FILE),new_collection_date_toronto=DATE,
                scored_retries=0,single_image_questions=177,admission_separate=True,
                gates=dict(check_from_attempt=20,max_cumulative_median_ms=2000,unusable_fraction_strictly_below=.05,
                           terra_minimum_correct_at_100=50),
                input_variants={m:PNG if m=='terra61' else ORIGINAL for m in MODEL_IDS},
                requests={m:REQUESTED[m] for m in MODEL_IDS},
                timing_scope='Client elapsed to full response or failure. Idle pauses and admission are separate.',
                public_evidence_scope='Public timing and usage rows omit answer labels and per-item correctness.')


def flat_tables(s):
    models=s['models']
    leaders=[]
    categories=[]
    for rank,mid in enumerate(s['rank_order'],1):
        m=models[mid]
        leaders.append((rank,mid,m['label'],m['n'],m['correct'],m['usable'],m['accuracy'],m['mean_ms'],m['median_ms'],m['p95_ms'],
                        money(m),money(m,True),m['date'],m.get('image_variant',ORIGINAL)))
        for f,p in m['families'].items():
            categories.append((rank,mid,m['label'],f,s['families'][f]['name'],p['n'],p['correct'],p['usable']))
    return leaders,categories


def render_tables(s, output):
    leaders,categories=flat_tables(s)
    write_csv(output/'leaderboard.csv',('rank','model_id','model','n','correct','usable','accuracy','mean_ms','median_ms','p95_ms',
                                       'cost_200_display','cost_1000_display','measurement_date','image_variant'),leaders)
    write_csv(output/'family_scores.csv',('rank','model_id','model','family_id','category','n','correct','usable'),categories)


def build(source, approval, output):
    receipt=approved(source,approval)
    models,times=read_capture(source)
    s=aggregate(previous_rows(),models)
    output.mkdir(parents=True,exist_ok=False)
    dump(output/'summary.json',s)
    dump(output/'model_outcomes.json',models)
    write(output/'timing_evidence.jsonl','\n'.join(json.dumps(r,ensure_ascii=False,allow_nan=False) for r in times))
    dump(output/'execution_protocol.json',protocol())
    dump(output/'audit_receipt.json',dict(publication_approved=True,source_files_sha256=receipt,approval_sha256=digest(approval),
        base_summary_sha256=digest(PREVIOUS/'summary.json'),scored_first_attempts=len(times),
        route_first_attempts={m:models[m]['n'] for m in MODEL_IDS},
        private_scoring_scope='Aggregate accuracy reconciled against frozen labels and captured first attempts before publication.',
        offline_public_check='Verify coverage, image bindings, timing/cost totals, publication safety and preserved historical aggregates.'))
    write(output/'analysis.md',narrative(s,''))
    write(output/'report.html',dated_links(page(s)))
    render_tables(s,output)
    plots(s,output)
    dump(output/'manifest.json',dict(release=NAME,created_date_toronto=DATE,complete_models=s['complete_routes'],
        measured_complete_models=s['measured_complete_routes'],
        new_first_attempts=len(times),prior_summary_sha256=digest(PREVIOUS/'summary.json'),
        artifacts={p.name:digest(p) for p in sorted(output.iterdir()) if p.is_file()}))
    return s


def update_landing(s):
    write(ROOT/'README.md',readme(s))
    write(ROOT/'docs/report.html',page(s))
    sitemap=historical('docs/sitemap.xml').read_text().replace('<lastmod>2026-10-30</lastmod>',f'<lastmod>{DATE}</lastmod>',1)
    dated=SITE.replace('/report.html',f'/{NAME}/report.html')
    write(ROOT/'docs/sitemap.xml',sitemap.replace('</urlset>',f'<url><loc>{dated}</loc><lastmod>{DATE}</lastmod></url></urlset>'))
    results=ROOT/'results/README.md'
    previous=results.read_text().replace('## Current full comparison · October 30','## Previous full comparison · October 30',1)
    index=previous.index('## Previous full comparison · October 30')
    intro=(f'## Current full comparison · December 11, 2026\n\n'
           f'[{s["complete_routes"]} active routes on 200 questions each](releases/{NAME}/report.html), '
           f'with {s["measured_complete_routes"]} complete historical measurements. '
           f'[New route outcomes](releases/{NAME}/model_outcomes.json), [category scores](releases/{NAME}/family_scores.csv), '
           f'and [answer-free timing and usage](releases/{NAME}/timing_evidence.jsonl).\n\n')
    write(results,previous[:index]+intro+previous[index:])


def install(output):
    from validate_visual_hosted_refresh_2026_12_11 import validate
    assert not any(p.exists() for p in [DESTINATION,ROOT/'docs'/NAME,ARCHIVE]),'Never overwrite a sealed release'
    s=validate(output,installed=False)
    for name in HISTORICAL:
        saved=ARCHIVE/name
        saved.parent.mkdir(parents=True,exist_ok=True)
        copy2(ROOT/name,saved)
    dump(ARCHIVE/'manifest.json',dict(replaced_by=NAME,files={name:digest(ARCHIVE/name) for name in HISTORICAL}))
    copytree(output,DESTINATION)
    copytree(output,ROOT/'docs'/NAME)
    update_landing(s)
    manifest=ROOT/'scripts/layout_manifest.json'
    layout=load(manifest)
    paths=set(layout['current_files'])|{p.relative_to(ROOT).as_posix() for p in (ROOT/'scripts').glob('*.py')}
    layout['current_files']={name:digest(ROOT/name) for name in sorted(paths)}
    dump(manifest,layout)
    return validate(DESTINATION,installed=True)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True,type=Path)
    parser.add_argument('--approval',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--install',action='store_true')
    args=parser.parse_args()
    build(args.source,args.approval,args.output)
    if args.install:
        install(args.output)


if __name__=='__main__':
    main()

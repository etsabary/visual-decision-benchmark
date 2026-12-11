"""Validate December 11 visual results and preservation using only public files."""
from collections import Counter
import csv
from pathlib import Path
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree

from publish_visual_hosted_refresh_2026_12_11 import (
    ARCHIVE, BANK, DATE, DESTINATION, HASH, HISTORICAL, MODEL_IDS, NAME, PAIRWISE_BASE, PREVIOUS, ROOT, SITE,
    aggregate, bank_inputs, digest, flat_tables, historical, load, model_fields, previous_rows,
    protocol, rows, status_text, timing_record,
)
from validate_llm_image_reference_2026_10_25 import Page


FIGURES=('overview',*(f'abilities_{i}' for i in range(1,5)))
ARTIFACTS={f'{stem}.{ext}' for stem in FIGURES for ext in ('svg','png')} | {
    'summary.json','model_outcomes.json','timing_evidence.jsonl','execution_protocol.json','audit_receipt.json',
    'analysis.md','report.html','leaderboard.csv','family_scores.csv',
}
SENSITIVE=('/Users/','192.168.','"choice":','"probabilities":','"correct_option_id":','"raw_response":','API_KEY=')


def check_manifest(path):
    manifest=load(path/'manifest.json')
    assert manifest['release']==NAME and manifest['created_date_toronto']==DATE
    assert set(manifest['artifacts'])==ARTIFACTS
    assert set(p.name for p in path.iterdir())==ARTIFACTS|{'manifest.json'}
    for name,h in manifest['artifacts'].items():
        artifact=path/name
        assert digest(artifact)==h,name
        if artifact.suffix in ('.json','.jsonl','.md','.html','.csv'):
            text=artifact.read_text()
            assert not any(needle in text for needle in SENSITIVE),name
    for stem in FIGURES:
        assert (path/(stem+'.png')).read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
        root=ElementTree.parse(path/(stem+'.svg')).getroot()
        assert root.tag.endswith('}svg') and root.attrib['viewBox']
    return manifest


def check_comparison(s,models):
    old=previous_rows()
    merged=aggregate(old,models)
    assert s==merged
    measured=s['models']|s['superseded_models']
    assert len(old['models'])==22 and all(measured[m]==row for m,row in old['models'].items())
    assert s['measured_complete_routes']==len(measured)==22+sum(m['complete'] for m in models.values())
    assert set(s['superseded_models'])==({'liquid_ultra'} if models['liquid13']['complete'] else set())
    assert not (set(s['superseded_models']) & set(s['rank_order']))
    for series in ('compatibility_screens','exclusions','llm_speed_stops','selection_basis'):
        assert s[series]==old[series],series
    historical_pairs=s['historical_leader_pairwise']
    pairwise_base=load(PAIRWISE_BASE/'summary.json')
    assert 'leader_pairwise' not in s
    assert historical_pairs==dict(base_release=PAIRWISE_BASE.name,base_date_toronto='2026-10-23',
        leader_model_id='amos_large',pairs=pairwise_base['leader_pairwise'])
    assert historical_pairs['leader_model_id']==pairwise_base['rank_order'][0]
    assert historical_pairs['pairs']==old['leader_pairwise']
    assert all(p['both_correct']+p['leader_only']==pairwise_base['models']['amos_large']['correct']
               and sum(p[k] for k in ('both_correct','leader_only','other_only','neither_correct'))==200
               for p in historical_pairs['pairs'].values())
    for mid,m in models.items():
        if m['complete']:
            assert m['n']==200 and mid in s['models'] and mid in s['rank_order']
        else:
            assert mid not in s['models'] and mid not in s['rank_order']
        for prior,pair in m.get('paired',{}).items():
            assert prior in old['models'] and 0<=pair['n']<=m['n']
            assert 0<=pair['new_only']<=pair['new']<=pair['n'] and 0<=pair['reference_only']<=pair['reference']<=pair['n']
            assert pair['new']-pair['reference']==pair['new_only']-pair['reference_only']
            if pair['n']==200:
                assert pair['new']==m['correct'] and pair['reference']==old['models'][prior]['correct']


def check_timings(path,models):
    questions,order,assets=bank_inputs()
    all_timings=rows(path/'timing_evidence.jsonl')
    assert all(r['model_id'] in MODEL_IDS for r in all_timings)
    assert len(all_timings)==sum(m['n'] for m in models.values())
    assert all_timings==sorted(all_timings,key=lambda r:(MODEL_IDS.index(r['model_id']),r['request_index']))
    for mid,m in models.items():
        timings=[r for r in all_timings if r['model_id']==mid]
        for r in timings:
            assert timing_record(r,mid,questions[r['item_id']],assets,m['image_variant'])==r
            assert r['status']!='ok' or bool(r.get('model_returned'))
            if mid=='liquid13' and r['status']=='ok' and 'provider' in r:
                assert r['provider']=='Liquid'
            for k in ('input_tokens','output_tokens','reasoning_tokens'):
                value=r.get(k)
                assert value is None or type(value) is int and value>=0
        intended=[q for q in order if len(questions[q]['asset_ids'])==1] if m['status']=='single_image_subset' else order
        assert [(r['request_index'],r['item_id']) for r in timings]==list(enumerate(intended[:m['n']],1))
        check_row={**m,'model_returned':m.get('returned_identity')}
        assert model_fields(mid,check_row,timings)==m
        assert m['status_counts']==Counter(r['status'] for r in timings)
    return len(all_timings)


def check_tables(path,s):
    leaders,families=flat_tables(s)
    for name,expected in (('leaderboard.csv',leaders),('family_scores.csv',families)):
        with (path/name).open(newline='',encoding='utf-8') as handle:
            got=list(csv.reader(handle))[1:]
        assert got==[[str(v) for v in row] for row in expected],name


def check_page(text,s,site=None):
    page=Page()
    page.feed(text)
    assert page.rows==s['rank_order']
    assert set(page.reference_rows)==set(s['reference_model_ids'])
    assert set(page.local_rows)==set(s['local_model_ids'])
    assert len(page.cells)==s['complete_routes']*20
    assert {(c['data-model-id'],c['data-family']) for c in page.cells}=={
        (m,f) for m in s['rank_order'] for f in s['families']}
    for c in page.cells:
        assert int(c['data-correct'])==s['models'][c['data-model-id']]['families'][c['data-family']]['correct']
    assert 'december11-update' in page.ids
    published_section=text.split('<section id="december11-update">',1)[1].split('</section>',1)[0]
    for item in ('summary.json','leaderboard.csv','family_scores.csv','timing_evidence.jsonl'):
        assert f'href="{item}"' in published_section or f'href="{NAME}/{item}"' in published_section,item
    assert 'October 27 aggregate results</a>' in text and 'October 27 category CSV</a>' in text
    for m in s['december11_outcomes'].values():
        assert m['label'] in text and status_text(m) in text
    for link in page.links:
        url=urlsplit(link)
        if url.scheme or url.netloc:
            continue
        if url.fragment and not url.path:
            assert url.fragment in page.ids,link
        if site and url.path:
            assert (site/url.path).exists(),(site,link)


def check_installed(path,s):
    from build_image_site import build

    history=load(ARCHIVE/'manifest.json')
    assert history['replaced_by']==NAME and set(history['files'])==set(HISTORICAL)
    old=historical('docs/report.html').read_text()
    archive_page=Page()
    archive_page.feed(old)
    assert archive_page.rows==previous_rows()['rank_order']
    mirror=ROOT/'docs'/NAME
    assert {p.name for p in mirror.iterdir()}=={p.name for p in path.iterdir()}
    for item in path.iterdir():
        assert item.read_bytes()==(mirror/item.name).read_bytes(),item.name
    report=(ROOT/'docs/report.html').read_text()
    readme=(ROOT/'README.md').read_text()
    current=readme.split('## December 11 visual results',1)[1].split('## New:177',1)[0]
    for item in ('summary.json','leaderboard.csv','family_scores.csv','timing_evidence.jsonl'):
        assert f'](results/releases/{NAME}/{item})' in current,item
    assert '[October 27 aggregate results]' in readme and '[October 27 category CSV]' in readme
    for prior in re.findall(r'<table\b.*?</table>',old,re.S):
        if any(tag in prior for tag in ('data-subset-model=','data-speed-stop=')):
            assert prior in report
    sitemap=(ROOT/'docs/sitemap.xml').read_text()
    assert f'<loc>{SITE}</loc><lastmod>{DATE}</lastmod>' in sitemap
    assert f'/{NAME}/report.html</loc><lastmod>{DATE}</lastmod>' in sitemap
    build()
    site=ROOT/'_site'
    assert report==(site/'report.html').read_text()
    check_page(report,s,site)
    check_page((path/'report.html').read_text(),s,site/NAME)
    for item in path.iterdir():
        assert item.read_bytes()==(site/NAME/item.name).read_bytes(),item.name


def validate(path=DESTINATION,installed=True):
    path=Path(path)
    manifest=check_manifest(path)
    s=load(path/'summary.json')
    models=load(path/'model_outcomes.json')
    assert set(models)==set(MODEL_IDS) and len(models)==4
    assert s['december11_outcomes']==models
    check_comparison(s,models)
    n=check_timings(path,models)
    assert n==manifest['new_first_attempts']==s['december11_first_attempts']
    assert manifest['complete_models']==s['complete_routes'] and manifest['measured_complete_models']==s['measured_complete_routes']
    assert manifest['prior_summary_sha256']==digest(PREVIOUS/'summary.json')
    assert load(path/'execution_protocol.json')==protocol()
    audit=load(path/'audit_receipt.json')
    assert audit['base_summary_sha256']==manifest['prior_summary_sha256']
    assert audit['publication_approved'] is True and audit['scored_first_attempts']==n
    assert audit['route_first_attempts']=={m:models[m]['n'] for m in MODEL_IDS}
    assert set(audit['source_files_sha256'])=={'publication_input.json','timing_evidence.jsonl'}
    assert all(HASH.fullmatch(h) for h in [audit['approval_sha256'],*audit['source_files_sha256'].values()])
    check_tables(path,s)
    check_page((path/'report.html').read_text(),s)
    if installed:
        check_installed(path,s)
    print(f"PASS: {s['complete_routes']} complete visual routes, 22 prior results preserved, {n} new first attempts, {s['complete_routes']*20} category cells.")
    return s


if __name__=='__main__':
    validate()

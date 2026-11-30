"""Export source-backed historical decisions on civilian commercial acquisitions."""
from datetime import date
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

SCHEMA = 'public_civilian_competition_concentration_outcomes/v1'
PROFILES = {
    'first_party_order': ('html','decision_document_date'),
    'first_party_annual_report': ('pdf','report_document_date'),
}
SCOPE = {1056587:'英特尔公司', 2572960:'思科系统公司'}
DIGEST = re.compile(r'[a-f0-9]{64}')
CASE_ID = re.compile(r'SAMR-\d{4}-[A-Z0-9-]+')
FIELDS = {'risk_point','risk_desc','source_url'}
RECEIPTS = {'title','subject_scope','outcome','decision_date'}

def linked_evidence(ref,url,digest,extension,public_url):
    kind,pointer=ref['locator_type'],ref['pointer']
    if extension=='pdf':
        valid = kind=='pdf_page' and bool(re.fullmatch(r'page=[1-9]\d*',pointer))
        source_url=url+'#'+pointer
    else:
        valid = kind in {'html_xpath','html_xpath_attribute'} and pointer.startswith('/html/')
        source_url=url
    if (not valid or public_url(url)!=url or evidence_url(ref)!=url or ref['source_sha256']!=digest
            or ref['raw_locator']!=f'originals/{digest}.{extension}' or ref['quote']!=ref['source_literal']):
        raise ValueError('Competition source must be an exact official document')
    return source_url

def official_civilian_competition_outcomes(group, approved, existing, public_url, display_value):
    if not group:
        return []
    if (group.get('schema')!=SCHEMA or not DIGEST.fullmatch(group.get('capture_manifest_sha256',''))):
        raise ValueError('Unrecognized civilian competition source bundle')
    urls={(row['kt_id'],row['source_url'].split('#',1)[0]) for row in existing if row.get('source_url')}
    keys=set()
    out=[]
    for item in group['rows']:
        kid,case,v,e=item['kt_id'],item['case_id'],item['values'],item['evidence']
        scope = SCOPE.get(kid)
        url=v['source_url']
        parsed=urlsplit(url)
        mode=item['source_form']
        if (type(kid) is not int or kid not in approved or scope is None or item['tab']!='T05'
                or not CASE_ID.fullmatch(case) or (kid,case) in keys or (kid,url) in urls
                or item['status']!='historical_conditional_approval' or mode not in PROFILES
                or parsed.scheme!='https' or parsed.netloc!='www.samr.gov.cn' or parsed.query or parsed.fragment
                or v.keys()!=FIELDS or e.keys()!=RECEIPTS):
            raise ValueError('Competition decision lacks historical civilian official scope')
        extension,date_kind=PROFILES[mode]
        if extension=='pdf' and not (parsed.path.startswith('/cms_files/') and parsed.path.endswith('.pdf')):
            raise ValueError('Official annual review must point to original PDF')
        digest=e['outcome']['source_sha256']
        if not DIGEST.fullmatch(digest):
            raise ValueError('Official competition original checksum required')
        links={field:linked_evidence(ref,url,digest,extension,public_url) for field,ref in e.items()}
        d=date.fromisoformat(item['decision_day'])
        title=display_value(v['risk_point'])
        desc=display_value(v['risk_desc'])
        if (not title or not desc or '历史决定' not in title or '附条件批准' not in title or '附限制性条件批准' not in desc
                or scope not in e['subject_scope']['quote'] or '附加限制性条件批准' not in e['outcome']['quote']
                or d.isoformat()!=item['decision_day'] or f'{d.year}年{d.month}月{d.day}日' not in e['decision_date']['quote']):
            raise ValueError('Decision date, scope, and conditional approval must match the original')
        urls.add((kid,url))
        keys.add((kid,case))
        out.append(dict(kt_id=kid,risk_point=title,risk_desc=desc,source_url=url,
                        source_urls=list(dict.fromkeys([url,*links.values()])),
                        field_source_urls={'risk_point':links['title'],'risk_desc':links['outcome'],
                                           'source_document_dates':links['decision_date']},
                        source_document_dates=[dict(day=d.isoformat(),kind=date_kind,url=links['decision_date'])]))
    return out

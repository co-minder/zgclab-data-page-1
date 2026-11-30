"""Project one independently confirmed public education project into both roster views."""
from collections import defaultdict
from datetime import date
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

NAMES = {1056630: 'IBM', 2572960: 'Cisco'}
PARTICIPANT_HOSTS = {'uk.newsroom.ibm.com', 'newsroom.ibm.com', 'newsroom.cisco.com', 'blogs.cisco.com'}
PUBLIC_AGENCY_HOSTS = {'assets.gov.ie', 'www.gov.ie'}
DIGEST = re.compile(r'[a-f0-9]{64}')
PROJECT = re.compile(r'education:[a-z]{2}:[a-z0-9-]+:[a-z0-9-]+:\d{4}-\d{2}-\d{2}')
FIELDS = {'party_a','party_b','project_name','project_identity','project_announced_day','project_status_asof_day',
          'cooperation_status','partner_role','source_url','source_urls'}

def source(ref, public_url):
    url=evidence_url(ref)
    host=urlsplit(url).netloc
    digest=ref['source_sha256']
    kind=ref['locator_type']
    locator=ref['pointer']
    suffix='pdf' if kind=='pdf_page_layout_line' else 'html'
    if (public_url(url)!=url or host not in PARTICIPANT_HOSTS|PUBLIC_AGENCY_HOSTS or not DIGEST.fullmatch(digest)
            or ref['raw_locator']!=f'originals/{digest}.{suffix}' or ref['quote']!=ref['source_literal']
            or (kind=='pdf_page_layout_line' and not re.fullmatch(r'page:[1-9]\d*;lines:[1-9]\d*-[1-9]\d*',locator))
            or (kind!='pdf_page_layout_line' and (kind!='html_xpath' or not locator.startswith('/html/')))):
        raise ValueError('Shared education project requires exact locatable official originals')
    return url

def official_shared_education_rows(group, approved, existing_rows, public_url):
    if not group:
        return []
    if (group.get('schema')!='official_shared_education_cooperation/v1'
            or not DIGEST.fullmatch(group.get('capture_manifest_sha256',''))):
        raise ValueError('Unrecognized shared public education project supplement')
    seen={(row['kt_id'],row.get('project_identity')) for row in existing_rows}
    seen_pages={(row['kt_id'],row['source_url']) for row in existing_rows}
    projects=defaultdict(list)
    for item in group['rows']:
        v, kid, refs=item['values'],item['kt_id'],item['field_evidence']
        if (item.get('tab')!='T14' or kid not in NAMES or kid not in approved or v.keys()!=FIELDS
                or refs.keys()!=FIELDS or NAMES[kid] not in {v['party_a'],v['party_b']}
                or any(not isinstance(v[field],str) or not v[field] for field in FIELDS-{'source_urls'})):
            raise ValueError('Named participant must have a scoped bilateral education project')
        pid=v['project_identity']
        start, status=v['project_announced_day'],v['project_status_asof_day']
        if (not PROJECT.fullmatch(pid) or not pid.endswith(':'+start) or date.fromisoformat(start).isoformat()!=start
                or date.fromisoformat(status).isoformat()!=status or status<start):
            raise ValueError('Publisher announcement and agency status must have separate chronological dates')
        urls=v['source_urls']
        by_field={field:list(dict.fromkeys(source(ref,public_url) for ref in references)) for field,references in refs.items()}
        if (not isinstance(urls,list) or len(urls)!=2 or v['source_url']!=urls[0]
                or urlsplit(urls[0]).netloc not in PARTICIPANT_HOSTS or urlsplit(urls[1]).netloc not in PUBLIC_AGENCY_HOSTS
                or set(urls)!=set(by_field['source_urls'])
                or by_field['project_announced_day']!=[urls[0]] or by_field['project_status_asof_day']!=[urls[1]]
                or any(not origins or not set(origins)<=set(urls) for origins in by_field.values())
                or set(by_field['cooperation_status'])!=set(urls)):
            raise ValueError('Joint project requires publisher and independent agency confirmation')
        if (kid,pid) in seen or (kid,v['source_url']) in seen_pages:
            raise ValueError('Shared project is already in an institution view')
        seen.add((kid,pid))
        seen_pages.add((kid,v['source_url']))
        projects[pid].append((kid,v,refs,by_field))
    rows=[]
    for members in projects.values():
        if len(members)!=2:
            raise ValueError('Both institution views must be projected together')
        (a,v,refs,_),(b,w,other,_)=members
        if v!=w or refs!=other or {NAMES[a],NAMES[b]}!={v['party_a'],v['party_b']}:
            raise ValueError('Institution views would disagree on the same project')
        rows.extend(dict(kt_id=kid,**values,field_source_urls={field:origins[0] for field,origins in by_field.items()})
                    for kid,values,_,by_field in members)
    return rows

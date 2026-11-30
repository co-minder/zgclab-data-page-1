"""Project public academic collaboration terms and role disclosures into T14."""
from datetime import date
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

PROFILE = {
    1001210: {'www.brookings.edu'},
    1002550: {'www.astate.edu'},
    1056630: {'newsroom.ibm.com','mea.newsroom.ibm.com','in.newsroom.ibm.com'},
}
REQUIRED_NEW = {'party_a','party_b','project_name','cooperation_status','partner_role','time_period','source_url'}
FILLABLE = {'time_period','partner_role'}
HEX_DIGEST = re.compile(r'[a-f0-9]{64}')

def key(row):
    return (row['kt_id'],row['party_a'],row['party_b'],row.get('project_name'),row['source_url'])

def checked_source(reference, allowed_hosts, public_url):
    url=evidence_url(reference)
    origin=urlsplit(url)
    digest=reference['source_sha256']
    file=reference['raw_locator']
    pointer=reference['pointer']
    kind=reference['locator_type']
    pdf = kind=='pdf_page_layout_line'
    valid_pointer = (re.fullmatch(r'page:[1-9]\d*;lines:[1-9]\d*-[1-9]\d*',pointer)
                     if pdf else kind=='html_xpath' and pointer.startswith('/html/'))
    if (public_url(url)!=url or origin.netloc not in allowed_hosts or origin.query or origin.fragment
            or not valid_pointer or not HEX_DIGEST.fullmatch(digest)
            or file!=f'originals/{digest}.{("pdf" if pdf else "html")}'
            or reference['quote']!=reference.get('source_literal')):
        raise ValueError('T14 original must have a locatable, official source')
    return url

def apply_education_cooperation_lifecycle(group, approved_scope, existing, public_url):
    if not group:
        return []
    if (group.get('schema')!='official_civilian_education_cooperation_lifecycle/v1'
            or not HEX_DIGEST.fullmatch(group.get('capture_manifest_sha256',''))):
        raise ValueError('Unrecognized T14 cooperation source bundle')
    allowed_keys={key(row):row for row in existing}
    known_urls={(row['kt_id'],row['source_url']) for row in existing}
    known_projects={key(row)[:4] for row in existing}
    pending, appended = [],[]
    for item in group['rows']:
        kid=item['kt_id']
        if (type(kid) is not int or kid not in approved_scope or kid not in PROFILE or item['tab']!='T14'):
            raise ValueError('T14 official education cooperation lies outside scope')
        values, evidence = item['values'],item['field_evidence']
        if (not values or values.keys()!=evidence.keys()
                or any(not isinstance(value,str) or not value.strip() for value in values.values())
                or any(not references for references in evidence.values())):
            raise ValueError('T14 fields must each have typed source evidence')
        links={field: list(dict.fromkeys(checked_source(reference,PROFILE[kid],public_url) for reference in refs))
               for field,refs in evidence.items()}
        if item['mode']=='fill_existing':
            row=allowed_keys.pop(key(dict(kt_id=kid,**item['target'])),None)
            if not values.keys()<=FILLABLE or row is None or any(row.get(field) for field in values):
                raise ValueError('T14 source supplement must fill one existing empty field set')
            pending.append((row,values,links))
            continue
        if item['mode']!='append' or not REQUIRED_NEW<=values.keys()<=REQUIRED_NEW|{'project_announced_day'}:
            raise ValueError('Incomplete or unrecognized T14 official agreement')
        row=dict(kt_id=kid,**values)
        key_url=(kid,values['source_url'])
        key_project=key(row)[:4]
        if ((key_url in known_urls or key_project in known_projects)
                or any(values['source_url'] not in urls for urls in links.values())):
            raise ValueError('T14 new relationship duplicates or lacks its official originating source')
        if 'project_announced_day' in values:
            day=values['project_announced_day']
            if date.fromisoformat(day).isoformat()!=day:
                raise ValueError('Invalid announcement day precision')
        known_urls.add(key_url)
        known_projects.add(key_project)
        row['field_source_urls']={field: urls[0] for field,urls in links.items()}
        appended.append(row)
    for row,values,links in pending:
        row.update(values)
        row.setdefault('field_source_urls',{}).update({field:urls[0] for field,urls in links.items()})
        row['source_urls']=list(dict.fromkeys([row['source_url'],*row.get('source_urls',[]),
                                              *(url for urls in links.values() for url in urls)]))
    return appended

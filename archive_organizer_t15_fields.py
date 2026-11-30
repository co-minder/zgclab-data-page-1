"""Apply source-bound official organizer fields to existing T15 rows."""
from datetime import date, datetime
import re
from urllib.parse import urlsplit

FIELDS = {'topic','start_date','conference_type'}
HOSTS = {1001210:'www.brookings.edu',1001290:'www.cfr.org',1002550:'www.astate.edu'}
TOPIC_KINDS = {'official_organizer_event_subject','organizer_explicit_workshop_topics'}
TYPE_KIND = 'organizer_exact_event_title_genre'
DATE_KINDS = {'organizer_named_event_calendar_day','same_day_organizer_notice_publication_year'}

def row_identity(row):
    return row['kt_id'],row['conference_name'],row['source_url'],row.get('start_date')

def apply_organizer_t15_fields(rows, batch, public_url):
    if not batch:
        return 0
    if (batch.get('schema')!='official_organizer_original_t15_empty_fields/v1'
            or not re.fullmatch(r'[0-9a-f]{64}',batch.get('capture_manifest_sha256',''))):
        raise ValueError('Unrecognized organizer T15 source bundle')
    candidates={}
    for row in rows:
        candidates.setdefault(row_identity(row), []).append(row)
    pending, seen = [],set()
    for item in batch['rows']:
        key=(int(item['ktid']),item['target_conference_name'],item['target_source_url'],item['target_start_date'])
        url=key[2]
        rows_for_key=candidates.get(key,[])
        if (key in seen or len(rows_for_key)!=1 or item['tab']!='T15' or public_url(url)!=url
                or urlsplit(url).netloc!=HOSTS.get(key[0])):
            raise ValueError('Organizer patch requires a single existing T15 identity')
        seen.add(key)
        row=rows_for_key[0]
        changes, evidence=item['patch'],item['field_evidence']
        if not changes or changes.keys()!=evidence.keys() or not changes.keys()<=FIELDS:
            raise ValueError('Unexpected organizer field patch')
        for field,value in changes.items():
            refs=evidence[field]
            kinds={ref['kind'] for ref in refs}
            if row.get(field) or not isinstance(value,str) or not value or not refs:
                raise ValueError('Organizer fields may only fill an empty field')
            for ref in refs:
                digest=ref.get('sha256','')
                if (ref['url']!=url or ref['official_event_url']!=url or not ref['locator'].startswith('/html/')
                        or not ref['quote'] or not re.fullmatch(r'[0-9a-f]{64}',digest)
                        or ref['raw_locator']!=f'originals/{digest}.html' or digest!=refs[0]['sha256']):
                    raise ValueError('Organizer field is missing a precise source locator')
            if field=='topic':
                if len(refs)!=1 or not kinds<=TOPIC_KINDS or value.rstrip('.').casefold() not in refs[0]['quote'].casefold():
                    raise ValueError('Topic must be extracted from the official event scope')
            elif field=='conference_type':
                if (len(refs)!=1 or kinds!={TYPE_KIND} or not re.search(fr'\b{re.escape(value)}\b',refs[0]['quote'],re.I)
                        or value not in {'Conference','Forum','Seminar','Workshop','Webinar'}):
                    raise ValueError('Event type must appear in the exact official title')
            else:
                event_day=date.fromisoformat(value)
                dated=next((ref['quote'] for ref in refs if ref['kind']=='same_day_organizer_notice_publication_year'),'')
                event=next((ref['quote'] for ref in refs if ref['kind']=='organizer_named_event_calendar_day'),'')
                day=datetime.strptime(dated,'%B %d, %Y').date()
                if (len(refs)!=2 or kinds!=DATE_KINDS or day!=event_day or day.isoformat()!=value
                        or not re.search(fr'\b{day.strftime("%A")}, {day.strftime("%b")}\. {day.day}\b',event)):
                    raise ValueError('Event date must appear in the explicit event notice')
            pending.append((row,field,value,url))
    for row,field,value,url in pending:
        row[field]=value
        row.setdefault('field_source_urls',{})[field]=url
    return len(pending)

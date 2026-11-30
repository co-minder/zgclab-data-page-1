"""Project exact dated and undated educational arrangements without risk scores."""
from datetime import date
import re
from urllib.parse import urlsplit

SCHEMA = 'zgclab.official_archived_education_arrangements.v1'
CHANNEL = '机构公开合作档案'
ALLOWED = {
    1001210: {'www.brookings.edu': ('/centers/', '/events/', '/news/')},
    1002550: {'kb.astate.edu': ('/attachments/', '/books/international-agreements/page/'),
              'www.astate.edu': ('/admissions-and-aid/undergraduate-admissions/transfer-partnerships-with-other-institutions/',)},
}
FIELDS = {
    'T14': {'party_a', 'party_b', 'cooperation_status', 'project_name', 'source_url'},
    'T16': {'entity', 'event_type', 'event_title', 'source_url'},
}

def permitted_url(url, kid, public_url):
    parsed = urlsplit(url)
    return (public_url(url) == url and parsed.scheme == 'https'
            and not (parsed.query or parsed.fragment or parsed.username or parsed.password)
            and parsed.path.startswith(ALLOWED[kid].get(parsed.netloc, ())))

def education_history_rows(group, tab, approved, existing, public_url):
    if not group:
        return []
    if group.get('schema') != SCHEMA or not re.fullmatch(r'[a-f0-9]{64}', group['capture_sha256']):
        raise ValueError('Education history requires a sealed source capture')
    known = {(r['kt_id'], r.get('source_url')) for r in existing}
    result = []
    for record in group['rows']:
        if record['tab'] != tab:
            continue
        kid = record['kt_id']
        values, evidence = record['values'].copy(), record['field_evidence']
        sources = record['source_urls']
        url = values['source_url']
        required = FIELDS[tab]
        if tab == 'T14' and 'project_period' in values:
            required = required | {'project_period'}
        if tab == 'T16':
            date_field, = values.keys() & {'event_date', 'announcement_date'}
            day = values[date_field]
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError('Education history event requires an exact calendar date')
            required = required | {date_field}
        if (type(kid) is not int or kid not in approved or kid not in ALLOWED
                or values.keys() != required or evidence.keys() != required
                or not sources or sources[0] != url or len(sources) != len(set(sources))
                or any(not permitted_url(source, kid, public_url) for source in sources)
                or any(not isinstance(value, str) or not value.strip() for value in values.values())):
            raise ValueError('Education history falls outside the scoped source or fields')
        for ref in evidence.values():
            if (ref['source_url'] not in sources or not re.fullmatch(r'[a-f0-9]{64}', ref['source_sha256'])
                    or not ref['anchors'] or any(not anchor.strip() for anchor in ref['anchors'])
                    or not (ref['pointer'].startswith('/html/')
                            or re.fullmatch(r'pdf:page=[1-9][0-9]*,lines=[1-9][0-9]*-[1-9][0-9]*', ref['pointer']))):
                raise ValueError('Education history needs a locatable first-party anchor')
        key = kid, url
        if key in known:
            continue
        known.add(key)
        links = {k: evidence[k]['source_url'] for k in values}
        if tab == 'T14' and 'project_period' in values:
            values['time_period'] = values.pop('project_period')
            links['time_period'] = links.pop('project_period')
        elif tab == 'T16':
            values['source_channel'] = CHANNEL
        result.append({'kt_id': kid, **values, 'source_urls': sources, 'field_source_urls': links})
    return result

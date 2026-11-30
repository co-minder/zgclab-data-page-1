"""Additional official agency case-closure evidence profile for the T04 projector."""

POSTURE = 'closed_public_administrative_records_case'
PROFILE = {
    'hosts': {'www.archives.gov','archives.gov'},
    'primary': 'finding',
    'description': ('finding','record_scope','case_closed'),
    'dates': {'closure_letter_on': ('records_schedule_case_closure_date','closure_date')},
}

def verify_registry_evidence(bundle):
    """Check that each confirmed NARA case resolves to its precise public closing letter."""
    import re
    from urllib.parse import urljoin, urlsplit

    dig = re.compile(r'[a-f0-9]{64}')
    docket = re.compile(r'UD-\d{4}-\d{4}')
    registry_paths = {'/records-mgmt/resources/unauthorizeddispositionoffederalrecords'}
    for row in bundle['rows']:
        if row.get('source_posture') != POSTURE:
            continue
        e = row['evidence']
        confirmation, edge = e['registry_founded'], e['registry_closure_link']
        pdf = row['values']['source_url']
        registry = urlsplit(confirmation['source_url'])
        if (not docket.fullmatch(row['case_id']) or row['case_id'].lower() not in urlsplit(pdf).path
                or registry.netloc not in PROFILE['hosts'] or registry.path not in registry_paths
                or registry.scheme!='https' or registry.query or registry.fragment
                or confirmation['source_url']!=edge['source_url']
                or confirmation['source_sha256']!=edge['source_sha256']
                or confirmation['evidence_fragment']!='Founded' or not edge['pointer'].endswith('/@href')
                or urljoin(edge['source_url'],edge['evidence_fragment'])!=pdf):
            raise ValueError('Case does not link to an authoritative final disposition')
        pdf_receipts = [ref for field,ref in e.items() if field not in {'registry_founded','registry_closure_link'}]
        hashes={ref['source_sha256'] for ref in pdf_receipts}
        if (len(hashes)!=1
                or any(ref['source_url']!=pdf
                       or ref['locator_type']!='pdf_page' for ref in pdf_receipts)):
            raise ValueError('All finding and closure fields must cite the same original closing letter')
        for reference in (confirmation,edge,*pdf_receipts):
            if (not dig.fullmatch(reference['source_sha256'])
                    or reference['object_path']!='objects/'+reference['source_sha256']):
                raise ValueError('Required exact NARA capture digest')
    return bundle

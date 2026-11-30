"""Project sealed publisher-catalog quarter receipts into customer T17."""
from datetime import date
import re
from urllib.parse import urlsplit

SCHEMA = 'zgclab.t17-issuer-quarter-replay.v1'
BASIS = 'exact_fiscal_period_consolidated_10Q_XBRL_USD'
CHANNEL = '发行人官方财报目录'
FILING_TYPE = '发行人季度财报（未经审计）'
SHA = re.compile(r'[a-f0-9]{64}')
REVENUE = {'营业收入', '收入', 'total_revenue'}
PROFILES = {
    1056630: ('https://www.ibm.com/investor/financial-reporting', 51143, 'Revenues',
              r'/downloads/documents/us-en/[a-f0-9]+|/investor/att/pdf/[A-Za-z0-9._-]+\.pdf'),
    1056587: ('https://www.intc.com/financial-info/financial-results', 50863,
              'RevenueFromContractWithCustomerExcludingAssessedTax',
              r'/news-events/press-releases/detail/[0-9]+/intel-reports-[a-z0-9-]+/?'),
}


def route_url(url, catalog, route, public_url):
    parts = urlsplit(url)
    return (public_url(url) == url and parts.scheme == 'https' and parts.netloc == urlsplit(catalog).netloc
            and not parts.query and not parts.fragment and re.fullmatch(route, parts.path))


def release_ref(ref, url, digest):
    pointer = ref.get('pointer', '')
    return (ref.get('source_url') == url and ref.get('source_sha256') == digest and ref.get('quote')
            and (re.fullmatch(r'pdf:page=[1-9][0-9]*,line=[1-9][0-9]*', pointer)
                 or pointer.startswith('/html/')))


def quarter_fact(row, approved, public_url):
    kid = row['kt_id']
    if type(kid) is not int or kid not in approved or kid not in PROFILES or row.get('tab') != 'T17' or row.get('original_sources'):
        raise ValueError('Issuer quarter is outside approved catalog scope')
    catalog, cik, concept, route = PROFILES[kid]
    seed, values, evidence = row['seed'], row['values'], row['field_evidence']
    digest, url, located = row['source_sha256'], values['source_url'], seed['release_url']
    if (seed.get('kt_id') != kid or seed.get('catalog_url') != catalog
            or not SHA.fullmatch(digest) or not SHA.fullmatch(seed['catalog_sha256'])
            or seed.get('catalog_object_path') != 'objects/' + seed['catalog_sha256']
            or not seed['evidence'].get('href_pointer', '').endswith('/@href')
            or not seed['evidence'].get('period_pointer', '').startswith('/html/')
            or not route_url(url, catalog, route, public_url) or not route_url(located, catalog, route, public_url)
            or located not in {url, url + '/'}):
        raise ValueError('Issuer quarter does not match its approved catalog evidence')
    required = ('title', 'release_date', 'statement', 'scale_and_audit', 'quarter_axis', 'period_end', 'value')
    if not all(release_ref(evidence[field], url, digest) for field in required):
        raise ValueError('Issuer quarter lacks exact release references')
    major = values['value']
    first_amount = re.search(r'(?<![0-9])[1-9][0-9]{0,2}(?:,[0-9]{3})+(?![0-9])', evidence['value']['quote'])
    if (type(major) is not int or major <= 0 or not first_amount
            or int(first_amount[0].replace(',', '')) * 1_000_000 != major
            or not all(word in evidence['scale_and_audit']['quote'].lower() for word in ('unaudited', 'millions'))
            or not evidence['quarter_axis']['quote'].startswith('Three Months Ended')
            or (values['metric'], values['unit'], values['period_kind'], values['financial_statement_scope'],
                values['filing_type']) != ('营业收入', 'USD', 'quarter', 'consolidated', FILING_TYPE)):
        raise ValueError('Issuer quarter values do not reflect the unaudited consolidated period')
    usd = evidence['unit']
    fact = usd['fact']
    sec_url = f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json'
    start, end, announcement = (date.fromisoformat(values[key])
                                for key in ('period_start', 'period_end', 'announcement_date'))
    if (evidence['period_start'] != usd or usd['source_url'] != sec_url or public_url(sec_url) != sec_url
            or usd['basis'] != BASIS or not SHA.fullmatch(usd['source_sha256'])
            or not re.fullmatch(rf'/facts/us-gaap/{concept}/units/USD/[0-9]+', usd['pointer'])
            or type(seed['fiscal_quarter']) is not int or seed['fiscal_quarter'] not in range(1, 5)
            or fact['fy'] != seed['fiscal_year'] or fact['fp'] != f"Q{seed['fiscal_quarter']}" or fact['form'] != '10-Q'
            or fact['start'] != start.isoformat() or fact['end'] != end.isoformat() or fact['val'] != major
            or seed.get('period_end') not in {None, end.isoformat()}
            or not 80 <= (end-start).days <= 100 or not 0 < (announcement-end).days <= 60
            or not 0 <= (date.fromisoformat(fact['filed'])-announcement).days <= 30
            or not re.fullmatch(rf'{cik:010d}-{fact["filed"][2:4]}-[0-9]{{6}}', fact['accn'])):
        raise ValueError('Issuer quarter differs from its direct filed USD fact')
    accession = fact['accn']
    accession_directory = accession.replace('-', '')
    filing_url = f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession_directory}/{accession}-index.htm'
    if public_url(filing_url) != filing_url:
        raise ValueError('Invalid SEC quarter filing permalink')
    fields = ('metric', 'value', 'unit', 'period_start', 'period_end', 'period_kind',
              'financial_statement_scope', 'announcement_date', 'filing_type')
    projected = {field: values[field] for field in fields}
    projected.update(
        source_channel=CHANNEL, source_urls=[url, filing_url, sec_url],
        financial_currency_basis='SEC 季度 10-Q 申报事实（USD）',
        sec_accession=accession, sec_report=filing_url, sec_filed_date=fact['filed'],
        sec_financial_year=fact['fy'],
    )
    projected['field_source_urls'] = (dict.fromkeys(fields, url)
                                     | dict.fromkeys(('unit', 'period_start', 'financial_currency_basis'), sec_url)
                                     | dict.fromkeys(('sec_accession', 'sec_report', 'sec_filed_date',
                                                      'sec_financial_year'), filing_url))
    key = (values['period_end'], 'quarter', 'consolidated', major)
    return kid, url, key, projected


def official_catalog_quarter_facts(group, approved, existing, public_url):
    """Return exact previously absent USD quarter facts and their provenance."""
    if not group:
        return []
    if (group['schema'] != SCHEMA or any(not SHA.fullmatch(group[k]) for k in
            ('archive_sha256', 'catalog_summary_sha256', 'release_summary_sha256', 'baseline_sample_sha256'))):
        raise ValueError('Unexpected issuer quarter receipt')
    known = {(r['kt_id'], r.get('period_end'), r.get('value')) for r in existing
             if r.get('metric') in REVENUE and r.get('unit') == 'USD'
             and r.get('period_kind') not in {'annual', 'fiscal_year', 'year'}
             and r.get('financial_statement_scope') in {None, 'consolidated'}}
    result = []
    for row in group['records']:
        kid, url, key, projected = quarter_fact(row, approved, public_url)
        identity = kid, projected['period_end'], projected['value']
        if identity not in known:
            result.append((kid, url, key, projected))
            known.add(identity)
    return result

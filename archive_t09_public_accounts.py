"""Validate institution-linked public social account projections."""
from datetime import datetime, timedelta
import re
from urllib.parse import urlsplit

from archive_public_source_additions import evidence_url

INSTITUTIONS = {'astate-main':1002550, 'atlantic-main':1001190, 'cfr-main':1001290,
                'cisco-main':2572960, 'ibm-main':1056630, 'jpm-main':1056514, 'openai-main':5775050}
ACCOUNT_PATH = r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}'
PROFILES = {
    'facebook.com': ('Facebook',rf'/{ACCOUNT_PATH}/?'),
    'instagram.com': ('Instagram',rf'/{ACCOUNT_PATH}/?'),
    'linkedin.com': ('LinkedIn',rf'/company/{ACCOUNT_PATH}/?'),
    'youtube.com': ('YouTube',rf'/(?:@|c/|user/|channel/)?{ACCOUNT_PATH}/?'),
    'tiktok.com': ('TikTok',rf'/@{ACCOUNT_PATH}/?'),
    'twitter.com': ('X',rf'/{ACCOUNT_PATH}/?'),
    'x.com': ('X',rf'/{ACCOUNT_PATH}/?'),
    'vimeo.com': ('Vimeo',rf'/{ACCOUNT_PATH}/?'),
}
RESERVED = {'share','sharer','intent','watch','login','home','help','stories','reel','reels','p','signup','search','about'}

def profile(url):
    parsed=urlsplit(url)
    host=parsed.netloc.lower().removeprefix('www.')
    if parsed.scheme!='https' or parsed.query or parsed.fragment or host not in PROFILES:
        return None
    platform,pattern=PROFILES[host]
    if not re.fullmatch(pattern,parsed.path) or any(x.casefold() in RESERVED for x in parsed.path.strip('/').split('/')):
        return None
    return platform,parsed.path.strip('/').casefold()

def accept_canonical(publisher_url, canonical_url):
    p,c=urlsplit(publisher_url),urlsplit(canonical_url)
    if p.scheme!=c.scheme or p.netloc!=c.netloc or p.query or c.query or p.fragment or c.fragment:
        return False
    return p.path.removesuffix('index.html').rstrip('/')==c.path.removesuffix('index.html').rstrip('/')

SOURCE_HOSTS = {
    1002550: {'www.astate.edu'},
    1001190: {'www.atlanticcouncil.org','atlanticcouncil.org'},
    1001290: {'www.cfr.org'},
    2572960: {'www.cisco.com'},
    1056630: {'www.ibm.com'},
    1056514: {'www.jpmorganchase.com'},
    5775050: {'openai.com'},
}
REQUIRED = {'asset_type','asset_desc','network_assets','source_url','observed_date'}
DIGEST = re.compile(r'[a-f0-9]{64}')

def normalized_platform_label(text):
    return (' '.join(text.lower().split()).removeprefix('follow us on ')
            .removesuffix(' (opens in a new window)'))

def official_public_social_accounts(group, approved, existing, public_url):
    if not group:
        return []
    if (group.get('schema')!='official_public_social_account_anchors/v1'
            or not DIGEST.fullmatch(group.get('capture_manifest_sha256',''))):
        raise ValueError('Unrecognized official linked social account supplement')
    known={(r['kt_id'],profile(r['network_assets'])) for r in existing}
    output=[]
    for item in group['additions']:
        kid,v,refs=item['kt_id'],item['values'],item['field_evidence']
        if (type(kid) is not int or kid not in approved or kid not in SOURCE_HOSTS or item['tab']!='T09'
                or v.keys()!=REQUIRED or refs.keys()!=REQUIRED):
            raise ValueError('Official profile is outside the approved institutional scope')
        origin,url=v['source_url'],v['network_assets']
        identity=profile(url)
        if (not identity or public_url(url)!=url or public_url(origin)!=origin
                or urlsplit(origin).netloc not in SOURCE_HOSTS[kid] or (kid,identity) in known):
            raise ValueError('Profile must have a unique official institutional link')
        (href,),(label,),(canonical,),(clock,)=(refs[name] for name in
            ('network_assets','asset_type','source_url','observed_date'))
        capture_sha=href['source_sha256']
        if not DIGEST.fullmatch(capture_sha):
            raise ValueError('Capture checksum is missing')
        for ref in (href,label,canonical,*refs['asset_desc']):
            if (evidence_url(ref)!=origin or ref['source_sha256']!=capture_sha
                    or ref['raw_locator']!=f'originals/{capture_sha}.html'
                    or ref['quote']!=ref['source_literal'] or ref['locator_type']!='html_xpath_attribute'):
                raise ValueError('Profile evidence must resolve to the official source')
        pointer=href['locator']
        base=pointer.removesuffix('/@href')
        platform=identity[0]
        label_names={platform.lower(), 'twitter'} if platform=='X' else {platform.lower()}
        if (not pointer.endswith('/@href') or not re.search(r'/footer(?:\[\d+\])?/',base)
                or href['quote']!=url or label['locator'] not in {base+'/@aria-label',base+'/@title'}
                or normalized_platform_label(label['quote']) not in label_names
                or refs['asset_desc']!=[href,label]
                or not canonical['locator'].startswith('/html/head/') or not canonical['locator'].endswith('/@href')
                or not accept_canonical(origin,canonical['quote'])
                or v['asset_type']!=f'机构官方账号（{platform}）'
                or v['asset_desc']!=f'机构官网页脚列出的 {platform} 公开账号。'):
            raise ValueError('Profile type and description must match its official footer link')
        captured=datetime.fromisoformat(clock['capture_observed_utc'])
        if (captured.utcoffset()!=timedelta(0) or captured.date().isoformat()!=v['observed_date']
                or clock['source_url']!=origin or clock['source_sha256']!=capture_sha):
            raise ValueError('Observation day must match capture custody')
        known.add((kid,identity))
        output.append(dict(kt_id=kid,**v,field_source_urls=dict.fromkeys(sorted(REQUIRED),origin)))
    return output

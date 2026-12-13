import http.cookiejar
import json
import os
import urllib.error
import urllib.request
from pathlib import Path


def credentials():
    lines = Path(os.environ['ADSENZE_TEST_CREDENTIALS']).read_text(
        encoding='utf-8-sig',
    ).splitlines()
    result = {}
    role = None
    for line in lines:
        if line.startswith('User: '):
            role = 'ordinary'
            result[role] = {'email': line.removeprefix('User: ')}
        elif line.startswith('Staff operator: '):
            role = 'admin'
            result[role] = {'email': line.removeprefix('Staff operator: ')}
        elif line.startswith('Password: ') and role:
            result[role]['password'] = line.removeprefix('Password: ')
            role = None
    if set(result) != {'ordinary', 'admin'}:
        raise RuntimeError('The local credentials file is incomplete.')
    return result


def request(opener, method, url, *, data=None, headers=None):
    body = json.dumps(data).encode('utf-8') if data is not None else None
    request_headers = {'Accept': 'application/json'}
    if body is not None:
        request_headers['Content-Type'] = 'application/json'
    if headers:
        request_headers.update(headers)
    req = urllib.request.Request(
        url,
        data=body,
        headers=request_headers,
        method=method,
    )
    try:
        with opener.open(req, timeout=8) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def login(role, identity, backend):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar),
    )
    csrf_status, _ = request(
        opener,
        'GET',
        f'{backend}/api/v1/auth/csrf/',
    )
    if csrf_status != 200:
        raise RuntimeError(f'{role} CSRF bootstrap returned HTTP {csrf_status}.')
    csrf = next(
        (cookie.value for cookie in jar if cookie.name == 'csrftoken'),
        None,
    )
    if not csrf:
        raise RuntimeError(f'{role} CSRF cookie was not set.')
    status, body = request(
        opener,
        'POST',
        f'{backend}/api/v1/auth/login/',
        data={
            'username': identity['email'],
            'password': identity['password'],
        },
        headers={
            'Origin': 'http://127.0.0.1:5174',
            'Referer': 'http://127.0.0.1:5174/user/login',
            'X-CSRFToken': csrf,
        },
    )
    if status != 200:
        raise RuntimeError(f'{role} login returned HTTP {status}.')
    payload = json.loads(body)
    if payload.get('two_factor_required') is not False:
        raise RuntimeError(f'{role} login did not establish a normal test session.')
    return opener


def main():
    backend = 'http://127.0.0.1:8001'
    frontend = 'http://127.0.0.1:5174'
    identities = credentials()

    checks = [
        ('backend health', urllib.request.urlopen(f'{backend}/health/', timeout=8).status, 200),
        ('frontend entry point', urllib.request.urlopen(frontend, timeout=8).status, 200),
    ]
    for name, actual, expected in checks:
        if actual != expected:
            raise RuntimeError(f'{name} returned HTTP {actual}; expected {expected}.')

    status, body = request(
        urllib.request.build_opener(),
        'GET',
        f'{backend}/api/v1/plans/',
    )
    if status != 200:
        raise RuntimeError(f'Plan API returned HTTP {status}.')
    plans = json.loads(body)
    plan_items = plans.get('results', plans) if isinstance(plans, dict) else plans
    if len(plan_items) < 3:
        raise RuntimeError('Expected the three migrated plans in the isolated test database.')

    status, body = request(
        urllib.request.build_opener(),
        'GET',
        f'{backend}/api/v1/payment-providers/',
    )
    if status != 200:
        raise RuntimeError(f'Payment-provider API returned HTTP {status}.')
    providers = json.loads(body)
    if providers != []:
        raise RuntimeError('A payment provider was exposed without a live integration.')

    ordinary = login('ordinary test user', identities['ordinary'], backend)
    status, body = request(ordinary, 'GET', f'{backend}/api/v1/auth/me/')
    ordinary_data = json.loads(body).get('user', {})
    if status != 200 or ordinary_data.get('is_staff') is not False:
        raise RuntimeError('Ordinary test-user session did not authenticate with ordinary-user privileges.')
    status, _ = request(ordinary, 'GET', f'{backend}/api/v1/wallets/')
    if status != 200:
        raise RuntimeError(f'Ordinary wallet read returned HTTP {status}.')
    status, body = request(ordinary, 'GET', f'{backend}/api/v1/deposits/options/')
    if status != 200 or json.loads(body).get('results') != []:
        raise RuntimeError('Real cryptocurrency deposit addresses must not be exposed in the test environment.')
    status, _ = request(ordinary, 'GET', f'{backend}/api/v1/admin/dashboard/')
    if status != 403:
        raise RuntimeError(f'Ordinary user admin-dashboard access returned HTTP {status}, expected 403.')

    admin = login('staff test operator', identities['admin'], backend)
    status, body = request(admin, 'GET', f'{backend}/api/v1/auth/me/')
    admin_data = json.loads(body).get('user', {})
    if status != 200 or admin_data.get('is_staff') is not True:
        raise RuntimeError('Staff test-operator session did not authenticate as staff.')
    status, _ = request(admin, 'GET', f'{backend}/api/v1/admin/dashboard/')
    if status != 200:
        raise RuntimeError(f'Staff admin-dashboard access returned HTTP {status}.')
    status, _ = request(admin, 'GET', f'{backend}/api/v1/admin/roles/')
    if status != 200:
        raise RuntimeError(f'Staff role-management access returned HTTP {status}.')

    print('PASS: isolated backend health and frontend origin return HTTP 200.')
    print('PASS: migrated plan data is served by the isolated database.')
    print('PASS: no payment provider is exposed while live integrations are unavailable.')
    print('PASS: no real cryptocurrency deposit addresses are exposed to test accounts.')
    print('PASS: ordinary-user login, wallet access, and admin 403 restriction.')
    print('PASS: staff login, admin dashboard, and explicit role permission access.')
    print('PASS: authentication used CSRF cookies and did not bypass session security.')


if __name__ == '__main__':
    main()

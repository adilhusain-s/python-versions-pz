"""Exercise the fork's real incident listener and publication pipeline."""
import json
import os
import re
import subprocess
import time
import sys

REPO = 'adilhusain-s/python-versions-pz'
SUITE = os.environ.get('SUITE', str(int(time.time())))
if not re.fullmatch(r'[0-9]{8,20}', SUITE):
    raise ValueError('Invalid suite identifier')
TAG = '0.0.0-alpha.' + SUITE
FLOW = 'simulate-ci-failure.yml'


def api(path, method='GET', **body):
    result = subprocess.run(['gh', 'api', '--method', method, 'repos/' + REPO + '/' + path,
                             '--input', '-'], input=json.dumps(body) if body else '',
                            text=True, capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout) if result.stdout.strip() else {}


def wait(label, check, timeout=240):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = check()
        if result:
            return result
        time.sleep(5)
    raise TimeoutError(label)


def issues():
    return [i for i in api('issues?state=all&per_page=100') if not i.get('pull_request')
            and i['user']['login'] == 'github-actions[bot]'
            and f'Integration {SUITE} / ' in i['title']]


def releases():
    return [r for r in api('releases?per_page=100') if r['tag_name'] == TAG]


def dispatch(mode):
    path = f'actions/workflows/{FLOW}'
    title = f'Probe {mode} / {SUITE}'
    def runs():
        return [r for r in api(path + '/runs?per_page=30')['workflow_runs']
                if r['display_title'] == title]
    old = {r['id'] for r in runs()}
    api(path + '/dispatches', 'POST', ref='main', inputs=dict(suite=SUITE, scenario=mode))
    run = wait(mode, lambda: next((r for r in runs() if r['id'] not in old), None))
    rid = run['id']
    print(mode, run['html_url'], flush=True)
    if mode == 'cancel':
        api(f'actions/runs/{rid}/cancel', 'POST')
    def status():
        return api(f'actions/runs/{rid}')['conclusion']
    expected = {'recover': 'success', 'cancel': 'cancelled', 'retry': 'success'}.get(mode, 'failure')
    actual = wait(mode, status, 480)
    if actual != expected:
        raise RuntimeError(f'{mode}: expected {expected}, got {actual}')
    if mode in ('partial', 'empty'):
        jobs = api(f'actions/runs/{rid}/jobs')['jobs']
        if not any(job['name'].endswith('/ publish') and job['conclusion'] == 'success' for job in jobs):
            raise RuntimeError(f'Publisher failed in {mode} probe')
    # A workflow dispatched by GITHUB_TOKEN does not reliably emit another workflow_run.
    # Invoke the same listener with the actual completed run, using no extra credentials.
    if os.getenv('GITHUB_ACTIONS') == 'true' and actual != 'cancelled':
        api('actions/workflows/ci-incidents.yml/dispatches', 'POST',
            ref='main', inputs={'probe_id': str(rid)})
    return rid


def expect(rid, count, opened):
    def check():
        items = issues()
        active = [i for i in items if i['state'] == 'open']
        if len(items) != count or len(active) != opened:
            return False
        if not any(f'/runs/{rid}' in i['body'] for i in items):
            return False
        return sorted(i['number'] for i in items)
    result = wait(f'issues after run {rid}', check)
    print('Confirmed issues', result, 'open', opened, flush=True)
    return result


def main():
    print('Suite', SUITE, flush=True)
    if releases():
        raise RuntimeError('Refusing to reuse an existing release')
    if issues() or api('git/matching-refs/tags/' + TAG):
        raise RuntimeError('Choose a fresh suite ID')
    first = expect(dispatch('compile'), 1, 1)
    if os.getenv('SMOKE') == 'true':
        expect(dispatch('recover'), 1, 0)
        return
    if expect(dispatch('compile'), 1, 1) != first:
        raise RuntimeError('Duplicate incident')
    expect(dispatch('upload'), 2, 2)
    expect(dispatch('recover'), 2, 0)
    expect(dispatch('invalid'), 3, 1)
    expect(dispatch('retry'), 3, 0)
    dispatch('cancel')
    if len(issues()) != 3:
        raise RuntimeError('Cancellation created an incident')
    expect(dispatch('empty'), 5, 2)
    if releases():
        raise RuntimeError('Empty release created')
    expect(dispatch('partial'), 5, 1)
    release, = wait('partial release visibility', releases)
    names = {item['name'] for item in release['assets']}
    if not release['prerelease'] or len(names) != 6 or f'python-{TAG}-linux-24.04-ppc64le.tar.gz' not in names:
        raise RuntimeError('Unexpected partial release contents')
    print('Partial release verified', release['html_url'], flush=True)
    expect(dispatch('recover'), 5, 0)
    print('Incident and release checks passed', flush=True)


def cleanup():
    for issue in issues():
        if issue['state'] == 'open':
            api('issues/' + str(issue['number']), 'PATCH', state='closed', state_reason='not_planned')
            print('Closed test issue', issue['number'])
    for release in releases():
        if (release['author']['login'] != 'github-actions[bot]' or not release['prerelease']
                or release['name'] != 'Release ' + TAG
                or not all(TAG in asset['name'] for asset in release['assets'])):
            raise RuntimeError('Refusing to delete an unexpected release')
        api('releases/' + str(release['id']), 'DELETE')
        api('git/refs/tags/' + TAG, 'DELETE')
        print('Removed synthetic release and tag', TAG)


if __name__ == '__main__':
    if sys.argv[1:] == ['--cleanup']:
        cleanup()
    else:
        main()

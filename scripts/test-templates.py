#!/usr/bin/env python3
"""House templates -> pinned lmcode client -> real simulator, auth rotation and consumption."""
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
exe, client = (Path(arg).resolve() for arg in sys.argv[1:3])
engine = os.environ.get('LMSCRIPT_BIN', shutil.which('lmscript'))
assert engine, 'Set LMSCRIPT_BIN to a current lmscript compiler'
engine = [shutil.which('node') or 'node', engine]
schema_probe = subprocess.run([str(client), '--lmcode-schema', '--json'], capture_output=True, text=True, encoding='utf-8', timeout=30)
assert schema_probe.returncode == 0 and schema_probe.stdout.strip(), 'pinned client lacks the lmcode host protocol'
cmd = [os.environ.get('JAVA', 'java'), '-Dfile.encoding=UTF-8', '-jar', str(exe)] if exe.suffix == '.jar' else [str(exe)]
env = {k: v for k, v in os.environ.items() if not k.startswith(('SIM_AUTH', 'FLOCI_GCP_', 'QUARKUS_', 'LMGCP_', 'GOOGLE_', 'CLOUDSDK_'))}
env.update(PATH=str(client.parent) + os.pathsep + env['PATH'], LMGCP_BINARY=str(client), LMGCP_PROJECT='gcpsim-local')
TOKEN, TAMPERED = 'dummy-template-token', 'dummy-template-tokeo'
HOSTILE = 'quoted "雪" and \\ paths; literal ${opaque}'
passed = []


def case(name):
    passed.append(name)
    print(f'PASS {len(passed)}: {name}', flush=True)


def no_placeholders(value, path=()):
    """Only explicitly hostile content fields may contain the one literal marker."""
    if isinstance(value, dict):
        for key, item in value.items():
            assert '${' not in key, (path, key)
            no_placeholders(item, path + (key,))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            no_placeholders(item, path + (index,))
    elif isinstance(value, str):
        opaque = {
            ('object', 'content', 'note'): HOSTILE,
            ('object', 'content', 'description'): 'created by ' + HOSTILE + ' pipeline',
            ('pubsub', 'message'): 'message: ' + HOSTILE,
            ('pubsub', 'attributes', 'note'): HOSTILE,
        }
        if path in opaque:
            assert value == opaque[path], (path, value)
            value = value.replace('${opaque}', '')
        assert '${' not in value, (path, value)


with tempfile.TemporaryDirectory(prefix='gcpsim-templates-') as directory:
    tmp = Path(directory)

    def script(stage, run_env, *args):
        source = ROOT / 'examples' / ('templates.lms' if stage in ('prepare', 'rotate', 'redeliver') else 'templates-client.lms')
        result = subprocess.run(engine + [str(source), stage, *args], cwd=tmp, env=run_env,
                                capture_output=True, text=True, encoding='utf-8', timeout=120)
        assert result.returncode == 0 and f'PASS templates {stage}' in result.stdout, result.stdout + result.stderr
        assert all(token not in result.stdout + result.stderr for token in (TOKEN, TAMPERED))

    def load(name):
        return json.loads((tmp / name).read_text(encoding='utf-8'))

    script('prepare', env)
    script('assertions', env)
    case('structured client denials reject transport ports, wrong statuses and malformed envelopes')
    expected = load('expected.json')
    obj, pubsub, consume = (expected[key] for key in ('object', 'pubsub', 'consume'))
    body = (tmp / 'object-body.json').read_bytes()
    assert json.loads(body) == obj['content']
    assert obj['content']['count'] == 3 and obj['content']['tags'] == ['雪', 'quoted']
    assert expected['credentials'] == {'valid': TOKEN, 'tampered': TAMPERED}
    assert ord(TOKEN[-1]) ^ ord(TAMPERED[-1]) == 1 and TOKEN[:-1] == TAMPERED[:-1]
    config = load('auth.json')
    assert config['Statement'][2]['ResourceGlob'] == 'projects/_/buckets/lmgcp-templates'
    no_placeholders(expected)
    no_placeholders(config)
    case('template types, exact hostile values, expanded paths and one-bit credential fixture')
    # Prove the exception for hostile content does not hide unintended placeholders.
    for bad in ({'path': '${unresolved}'}, {'pubsub': {'message': 'message: ' + HOSTILE + '${unresolved}'}},
                {'labels': {'${unresolved}': 'value'}}):
        try:
            no_placeholders(bad)
        except AssertionError:
            continue
        raise AssertionError('placeholder guard accepted an unresolved substitution')
    case('placeholder guard rejects leftovers in values, hostile fields and keys')

    @contextmanager
    def server(mode, label, port):
        endpoint = f'http://127.0.0.1:{port}'
        run_env = dict(env, LMGCP_ENDPOINT=endpoint)
        if mode == 'enforce':
            run_env['LMGCP_ACCESS_TOKEN'] = expected['credentials']['valid']
        args = ['serve', '--port', str(port), '--auth', mode]
        if mode == 'enforce':
            args += ['--auth-config', str(tmp / 'auth.json'), '--data-dir', str(tmp / 'state')]

        def request(path, method='GET', data=None, status=200, token=TOKEN, raw=False):
            headers = {'Content-Type': 'application/json'}
            if token is not None:
                headers['Authorization'] = 'Bearer ' + token
            req = urllib.request.Request(endpoint + path, method=method, headers=headers,
                                         data=json.dumps(data).encode() if data is not None else None)
            try:
                response = urllib.request.urlopen(req, timeout=10)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                payload = response.read()
                assert response.status == status, (path, response.status, payload)
                value = payload if raw else json.loads(payload) if payload else None
                if status in (401, 403):
                    assert value['error']['code'] == status
                    assert value['error']['status'] == ('UNAUTHENTICATED' if status == 401 else 'PERMISSION_DENIED')
                    assert isinstance(value['error']['message'], str) and value['error']['message']
                    assert all(token.encode() not in payload for token in (TOKEN, TAMPERED))
                    no_placeholders(value)
                return value

        with (tmp / f'{label}.log').open('w', encoding='utf-8') as log:
            process = subprocess.Popen(cmd + args, env=env, cwd=tmp, stdout=log, stderr=log)
            try:
                for _ in range(240):
                    assert process.poll() is None, 'server exited before readiness'
                    try:
                        request('/health', token=None)
                        break
                    except OSError:
                        time.sleep(.25)
                else:
                    raise AssertionError('readiness timeout')
                yield request, run_env
            except BaseException:
                log.flush()
                print((tmp / f'{label}.log').read_text(encoding='utf-8'), file=sys.stderr)
                raise
            finally:
                process.terminate()
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
        log_text = (tmp / f'{label}.log').read_text(encoding='utf-8')
        assert all(token not in log_text for token in (TOKEN, TAMPERED))

    object_path = '/storage/v1/b/lmgcp-templates/o/template.json?alt=media'
    subscription_path = '/v1/' + consume['subscription']
    for mode in ('open', 'enforce'):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        with server(mode, mode, port) as (request, run_env):
            script('run', run_env)
            bucket = request('/storage/v1/b/lmgcp-templates')
            assert bucket['name'] == expected['create']['name']
            assert bucket['labels']['wave'] == expected['create']['labels']['wave']
            metadata = request('/storage/v1/b/lmgcp-templates/o/template.json')
            assert metadata['name'] == obj['name'] and metadata['contentType'] == obj['contentType']
            assert request(object_path, raw=True) == body
            case(f'{mode}: GCS labels/metadata and byte-identical JSON round trip')
            topic = request('/v1/projects/gcpsim-local/topics/lmgcp-templates')
            assert topic['name'] == 'projects/gcpsim-local/topics/' + pubsub['topic']
            subscription = request(subscription_path)
            assert subscription['name'] == consume['subscription'] and subscription['topic'] == topic['name']
            assert subscription['ackDeadlineSeconds'] == pubsub['ackDeadlineSeconds']
            messages = request(subscription_path + ':pull', 'POST', consume['pull'])
            assert len(messages['receivedMessages']) == 1
            received = messages['receivedMessages'][0]
            message = received['message']
            assert base64.b64decode(message['data'], validate=True) == pubsub['message'].encode('utf-8')
            assert message['attributes'] == pubsub['attributes']
            case(f'{mode}: subscription settings and exact Pub/Sub message bytes/attributes')
            # The client consumed its own fanout subscription in the creating host session.
            # lmgcp returns message strings, not ack IDs; exercise acknowledgment via REST.
            script('redeliver', run_env, received['ackId'])
            delivery = load('delivery.json')
            no_placeholders(delivery)
            assert delivery == {'release': {'ackIds': [received['ackId']], 'ackDeadlineSeconds': 0},
                                'acknowledge': {'ackIds': [received['ackId']]}}
            request(subscription_path + ':modifyAckDeadline', 'POST', delivery['release'])
            redelivered = request(subscription_path + ':pull', 'POST', consume['pull'])['receivedMessages']
            assert len(redelivered) == 1
            assert redelivered[0]['message'] == message
            script('redeliver', run_env, redelivered[0]['ackId'])
            delivery = load('delivery.json')
            no_placeholders(delivery)
            request(subscription_path + ':acknowledge', 'POST', delivery['acknowledge'])
            # An acknowledged delivery stays gone even if its old deadline is set to zero.
            request(subscription_path + ':modifyAckDeadline', 'POST', delivery['release'])
            assert request(subscription_path + ':pull', 'POST', consume['pull']).get('receivedMessages', []) == []
            case(f'{mode}: client pull equality plus REST redelivery/acknowledgment without duplicate delivery')
            if mode == 'enforce':
                request(object_path, token=None, status=401)
                case('enforce: missing bearer produces GCP 401 UNAUTHENTICATED')
                request(object_path, token=expected['credentials']['tampered'], status=401)
                script('tampered', dict(run_env, LMGCP_ACCESS_TOKEN=expected['credentials']['tampered']))
                case('enforce: templated one-bit token mutation fails in REST and client')
                request('/storage/v1/b/lmgcp-templates', 'DELETE', status=403)
                request('/storage/v1/b/lmgcp-denied', status=403)
                script('denied', run_env)
                case('enforce: explicit IAM deny overrides binding with vendor 403 and client failure')
                script('read', run_env)
                assert request(object_path, raw=True) == body
                case('rotation: original policy allows the exact object read')
                script('rotate', run_env)
                rotated = load('auth.json')
                no_placeholders(rotated)
                assert rotated['tokens'] == config['tokens'] and rotated['policies'] == config['policies']
                assert rotated['Statement'][:-1] == config['Statement']
                assert rotated['Statement'][-1] == {'Effect': 'Deny', 'Action': 'storage.objects.get',
                                                   'ResourceGlob': 'projects/_/buckets/lmgcp-templates/objects/template.json'}
                assert request(object_path, raw=True) == body
                case('rotation: second template rewrites auth.json; active process keeps startup policy')
        if mode == 'enforce':
            # Same port, state, identity and URI: only the startup policy changes.
            with server(mode, 'rotated', port) as (request, run_env):
                assert request('/storage/v1/b/lmgcp-templates')['name'] == expected['create']['name']
                objects = request('/storage/v1/b/lmgcp-templates/o')['items']
                assert any(item['name'] == obj['name'] for item in objects), objects
                request(object_path, status=403)
                script('rotated', run_env)
                case('rotation: restart preserves resource but flips identical REST/client read to denied')
    assert len(passed) == 15, passed
    print(f'PASS: {len(passed)} template scenarios; open/enforce/rotated startup states; no credential leakage')

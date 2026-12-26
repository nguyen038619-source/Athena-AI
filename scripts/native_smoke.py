#!/usr/bin/env python3
"""Render and exercise the native desktop against a disposable local gateway."""
import json, os, pathlib, signal, socket, subprocess, sys, tempfile, time, urllib.request
build=pathlib.Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='athena-native-') as temp:
    state=pathlib.Path(temp)/'state'
    bootstrap=subprocess.run([build/'athena-gateway','--state',state,'--bootstrap'],capture_output=True,text=True,check=True)
    token=json.loads(bootstrap.stdout)['secret']
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    env=dict(os.environ,ATHENA_API_KEY=token,ATHENA_BASE_URL=base,ATHENA_PROJECT='local',ATHENA_ENVIRONMENT='test',ATHENA_CONFIG=str(pathlib.Path(temp)/'config.json'),ATHENA_UI_TEST_GATEWAY='1')
    server=subprocess.Popen([build/'athena-gateway','--state',state,'--port',str(port)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        for i in range(100):
            try:
                urllib.request.urlopen(base+'/health',timeout=1).close();break
            except OSError:time.sleep(.05)
        desktop=build/'athena-desktop.app/Contents/MacOS/athena-desktop' if sys.platform=='darwin' else build/'athena-desktop'
        result=subprocess.run([desktop,'--self-test'],env=env,capture_output=True,text=True,timeout=60)
        if token in result.stdout+result.stderr:raise RuntimeError('Native diagnostics leaked a credential')
        # All credentials are disposable, but avoid displaying arbitrary response payloads.
        if result.returncode:print(result.stderr[-4000:],file=sys.stderr);raise RuntimeError('Native self-test failed')
        print('Native UI navigation, keyboard text input, forms, credential dialogs, HTTP creation/rotation/revocation, and unavailable backend checks passed.')
    finally:
        server.send_signal(signal.SIGTERM);server.communicate(timeout=10)

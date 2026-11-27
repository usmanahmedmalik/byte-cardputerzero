import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import URLError

from byte_app.chat import ChatClient, configure, read_config, normalize_config, validate_base_url


class OmniRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'ai.json'

    def config(self, base='http://127.0.0.1:20128/v1', key=''):
        return {'provider':'omniroute','base_url':base,'model':'cx/gpt-6-sol','api_key':key}

    def test_optional_key_and_exact_model_are_preserved(self):
        self.path.write_text(json.dumps(self.config('http://192.168.1.170:20128/v1/')))
        self.path.chmod(0o600)
        config=read_config(self.path)
        self.assertEqual(config['base_url'],'http://192.168.1.170:20128/v1')
        self.assertEqual(config['api_key'],'')
        self.assertEqual(config['model'],'cx/gpt-6-sol')

    def test_invalid_url_cannot_leak_authentication_to_redirect_or_query(self):
        for url in ('https://user:secret@example.com/v1','http://example.com/v1',
                    'http://127.0.0.1:20128/v1?key=secret','http://localhost:20128/v1#key',
                    'file:///v1','http://localhost:99999/v1','http://localhost:20128/v1/chat/completions'):
            with self.subTest(url=url),self.assertRaises(ValueError): validate_base_url(url)
        for url in ('https://gateway.example/v1','http://localhost:20128/v1','http://192.168.1.170:20128/v1'):
            self.assertEqual(validate_base_url(url),url)

    def test_terminal_setup_does_not_require_an_openai_key(self):
        with patch('byte_app.chat.os.isatty',return_value=True),patch('byte_app.chat.config_path',return_value=self.path),patch('builtins.input',side_effect=['http://192.168.1.170:20128/v1','cx/gpt-6-sol']),patch('byte_app.chat.getpass.getpass',return_value=''),redirect_stdout(io.StringIO()):
            configure()
        self.assertEqual(read_config(self.path),self.config('http://192.168.1.170:20128/v1'))
        self.assertEqual(self.path.stat().st_mode & 0o777,0o600)

    def test_actual_http_transport_uses_gateway_without_auth_or_models_probe(self):
        calls=[]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append((self.path,dict(self.headers),body))
                data=json.dumps({'choices':[{'message':{'content':'Hello from the test gateway.'}}]}).encode()
                self.send_response(200)
                self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            def log_message(self,*args): pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            client=ChatClient(self.config(f'http://127.0.0.1:{server.server_port}/v1'))
            self.assertEqual(client.complete([{'role':'user','content':'Hello'}]),'Hello from the test gateway.')
            self.assertEqual(len(calls),1)
            path,headers,body=calls[0]
            self.assertEqual(path,'/v1/chat/completions')
            self.assertNotIn('Authorization',headers)
            self.assertEqual(body['model'],'cx/gpt-6-sol')
            self.assertEqual(body['messages'][-1]['content'],'Hello')
            self.assertFalse(body['stream'])
            self.assertNotIn('max_completion_tokens',body)
            self.assertNotIn('tools',body)
            self.assertEqual({k.lower():v for k,v in headers.items()}['x-omniroute-no-memory'],'true')
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_failed_gateway_never_retries_or_falls_back_to_direct_api(self):
        with patch('byte_app.chat.request.build_opener') as build:
            build.return_value.open.side_effect=URLError('private gateway detail')
            with self.assertRaisesRegex(RuntimeError,'Cannot reach OmniRoute'):
                ChatClient(self.config()).complete([{'role':'user','content':'Hello'}])
            self.assertEqual(build.return_value.open.call_count,1)
            req=build.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url,'http://127.0.0.1:20128/v1/chat/completions')
            self.assertIsNone(req.get_header('Authorization'))

    def test_legacy_direct_configuration_remains_explicit(self):
        config=normalize_config({'api_key':'test-secret','model':'gpt-4.1-mini'})
        self.assertEqual(config['provider'],'openai')
        self.assertEqual(config['base_url'],'https://api.openai.com/v1')
        with self.assertRaises(ValueError): normalize_config({'provider':'unknown','api_key':''})


if __name__=='__main__': unittest.main()

import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from byte_app.app import ByteApp
from byte_app.chat import ChatSession, OpenAIClient, NoRedirect, read_config, configure
from byte_app.core import Repository
from byte_app.platform import EvdevKeyboard, INPUT_EVENT, DesktopDisplay
from byte_app.render import Renderer
from byte_app.text_input import TextInput


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.config=self.root/'ai.json'
        self.config.write_text(json.dumps({'api_key':'test-secret','model':'gpt-4.1-mini'}))
        self.config.chmod(0o600)

    def session(self,client=None):
        chat=ChatSession(self.root/'chat.json',client=client,config_file=self.config)
        self.addCleanup(chat.close)
        return chat

    def wait_reply(self,chat):
        deadline=time.monotonic()+2
        while not chat.poll() and time.monotonic()<deadline:
            time.sleep(.001)
        self.assertFalse(chat.busy)

    def test_key_permissions_and_validation(self):
        self.assertEqual(read_config(self.config)['model'],'gpt-4.1-mini')
        self.config.chmod(0o644)
        with self.assertRaises(ValueError): read_config(self.config)
        self.config.chmod(0o600)
        self.config.write_text('{}')
        with self.assertRaises(ValueError): read_config(self.config)
        self.assertIsNone(read_config(self.root/'missing'))

    def test_secret_setup_requires_private_interactive_terminal(self):
        with patch('byte_app.chat.os.isatty',return_value=False):
            with self.assertRaises(ValueError): configure()

    def test_private_setup_writes_owner_only_config_without_echoing_secret(self):
        from contextlib import redirect_stdout
        output=io.StringIO()
        with patch('byte_app.chat.os.isatty',return_value=True), patch('byte_app.chat.getpass.getpass',return_value='new-test-secret'), patch('builtins.input',return_value=''), patch('byte_app.chat.config_path',return_value=self.config), redirect_stdout(output):
            configure()
        self.assertEqual(self.config.stat().st_mode & 0o777,0o600)
        self.assertEqual(read_config(self.config)['api_key'],'new-test-secret')
        self.assertNotIn('new-test-secret',output.getvalue())

    def test_clear_confirmation_can_be_cancelled_without_leaving_chat(self):
        app=ByteApp(Repository(self.root/'state.json'))
        app.chat=self.session()
        app.chat.messages=[{'role':'user','content':'Keep this'}]
        app.open_chat()
        app.chat_compose=False
        app.handle('new_chat',1)
        app.handle('back',1)
        self.assertEqual(app.screen,'chat')
        self.assertFalse(app.chat_clear_confirm)
        self.assertEqual(app.chat.messages[0]['content'],'Keep this')

    def test_api_payload_is_text_only_and_does_not_follow_redirects(self):
        response=io.BytesIO(json.dumps({'choices':[{'message':{'content':'A small step.'}}]}).encode())
        with patch('byte_app.chat.request.build_opener') as build:
            build.return_value.open.return_value=response
            text=OpenAIClient(read_config(self.config)).complete([{'role':'user','content':'Hello'}])
            self.assertEqual(text,'A small step.')
            req=build.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url,'https://api.openai.com/v1/chat/completions')
            payload=json.loads(req.data)
            self.assertEqual(payload['messages'][-1]['content'],'Hello')
            self.assertFalse(payload['store'])
            self.assertNotIn('tools',payload)
            self.assertNotIn('test-secret',req.data.decode())
            self.assertIsInstance(build.call_args.args[0],NoRedirect)
            self.assertIsNone(NoRedirect().redirect_request(None,None,None,None,None,None))

    def test_api_errors_never_display_response_body_or_secret(self):
        for exc in (HTTPError('url',401,'test-secret',{},None),HTTPError('url',429,'test-secret',{},None),URLError('test-secret')):
            with self.subTest(type=type(exc)),patch('byte_app.chat.request.build_opener') as build:
                build.return_value.open.side_effect=exc
                with self.assertRaises(RuntimeError) as caught:
                    OpenAIClient(read_config(self.config)).complete([])
                self.assertNotIn('test-secret',str(caught.exception))

    def test_oversized_and_invalid_replies_are_bounded(self):
        for content in (b'x'*131073,b'{}',b'not-json'):
            with patch('byte_app.chat.request.build_opener') as build:
                build.return_value.open.return_value=io.BytesIO(content)
                with self.assertRaises(RuntimeError):
                    OpenAIClient(read_config(self.config)).complete([])

    def test_background_reply_single_request_and_history_opt_in(self):
        gate=threading.Event()
        class Client:
            def complete(self,messages):
                gate.wait(1)
                return 'Hello, human.'
        chat=self.session(Client())
        self.assertTrue(chat.send('Hi'))
        self.assertFalse(chat.send('Duplicate'))
        self.assertTrue(chat.busy)
        self.assertFalse(chat.path.exists())
        gate.set()
        self.wait_reply(chat)
        self.assertEqual([m['role'] for m in chat.messages],['user','assistant'])
        chat.toggle_history()
        self.assertEqual(chat.path.stat().st_mode & 0o777,0o600)
        restored=self.session(Client())
        self.assertEqual(restored.messages,chat.messages)
        chat.toggle_history()
        self.assertFalse(chat.path.exists())
        self.assertFalse(self.session(Client()).messages)

    def test_no_config_preserves_draft_and_sends_nothing(self):
        self.config.unlink()
        chat=self.session()
        self.assertFalse(chat.send('Hello'))
        self.assertFalse(chat.messages)
        self.assertIn('--configure-ai',chat.error)

    def test_failure_unblocks_and_does_not_invent_a_reply(self):
        class Client:
            def complete(self,messages): raise RuntimeError('Connection failed')
        chat=self.session(Client())
        chat.send('Hi')
        self.wait_reply(chat)
        self.assertEqual(len(chat.messages),1)
        self.assertEqual(chat.error,'Connection failed')
        self.assertTrue(chat.send('Try again'))
        self.wait_reply(chat)

    def test_histories_are_bounded_and_malformed_history_is_not_rendered(self):
        messages=[{'role':'user' if i%2==0 else 'assistant','content':'x'*2000} for i in range(40)]
        chat=self.session()
        chat.messages=ChatSession.bounded(messages)
        self.assertLessEqual(sum(len(m['content']) for m in chat.messages),16000)
        chat.path.write_text('{bad')
        restored=self.session()
        self.assertEqual(restored.messages,[])
        self.assertTrue(restored.error)

    def test_compose_does_not_trigger_shortcuts_and_timer_continues(self):
        class Client:
            def complete(self,messages): return 'You have got this.'
        app=ByteApp(Repository(self.root/'state.json'))
        app.duration=1
        app.start(100)
        app.chat=self.session(Client())
        app.open_chat()
        app.handle('text:qfxzc 456',101)
        self.assertEqual(app.screen,'chat')
        self.assertTrue(app.running)
        self.assertEqual(app.chat_draft,'qfxzc 456')
        app.handle('edit_left',101)
        app.handle('backspace',101)
        app.handle('text:!',101)
        self.assertEqual(app.chat_draft,'qfxzc 4!6')
        app.handle('enter',102)
        self.wait_reply(app.chat)
        self.assertFalse(app.chat_draft)
        app.handle('tab',103)
        app.handle('settings',103)
        self.assertTrue(app.chat.save_history)
        app.handle('new_chat',103)
        self.assertTrue(app.chat_clear_confirm)
        app.handle('enter',103)
        self.assertFalse(app.chat.messages)
        app.tick(160)
        self.assertEqual(app.screen,'complete')
        self.assertEqual(app.repo.state['xp'],10)
        app.shutdown(161)

    def test_chat_menu_and_render_states(self):
        app=ByteApp(Repository(self.root/'state.json'))
        app.chat=self.session()
        app.handle('menu',0)
        app.selection=3
        app.handle('enter',0)
        self.assertEqual(app.screen,'chat')
        renderer=Renderer()
        for theme in ('mint','ocean','amber'):
            app.repo.update_settings(theme=theme)
            for compose in (True,False):
                app.chat_compose=compose
                app.chat.messages=[{'role':'user','content':'Hello'}, {'role':'assistant','content':'W'*1000}]
                app.chat.error='Connection failed. Check Wi-Fi.'
                app.chat_scroll=999
                self.assertEqual(renderer.draw(app,1).size,(320,170))
                self.assertLess(app.chat_scroll,999)
        app.chat_compose=True
        app.handle('back',2)
        self.assertEqual(app.screen,'chat')
        app.handle('back',2)
        self.assertEqual(app.screen,'home')


class TextInputTests(unittest.TestCase):
    def test_shift_caps_and_punctuation(self):
        keyboard=TextInput()
        self.assertEqual(keyboard.feed(33,1),'text:f')
        keyboard.feed(42,1)
        self.assertEqual(keyboard.feed(33,1),'text:F')
        self.assertEqual(keyboard.feed(2,1),'text:!')
        keyboard.feed(54,1)
        keyboard.feed(42,0)
        self.assertEqual(keyboard.feed(46,1),'text:C')
        keyboard.feed(54,0)
        keyboard.feed(58,1)
        self.assertEqual(keyboard.feed(44,1),'text:Z')
        self.assertIsNone(keyboard.feed(28,2))
        self.assertEqual(keyboard.feed(14,2),'backspace')

    def test_native_chat_letters_digits_and_controls_are_separate_from_navigation(self):
        read_fd,write_fd=os.pipe()
        self.addCleanup(os.close,write_fd)
        os.set_blocking(read_fd,False)
        with patch('byte_app.platform._keyboard_candidates',return_value=['fake']),patch('byte_app.platform.os.open',return_value=read_fd):
            with EvdevKeyboard() as keyboard:
                keyboard.set_text_mode(True)
                os.write(write_fd,b''.join(INPUT_EVENT.pack(0,0,1,c,1) for c in (16,33,45,5,14,28)))
                self.assertEqual(keyboard.poll(),['text:q','text:f','text:x','text:4','backspace','enter'])
                keyboard.set_text_mode(False)
                os.write(write_fd,INPUT_EVENT.pack(0,0,1,33,1))
                self.assertEqual(keyboard.poll(),['focus'])

    def test_desktop_composition_has_no_quit_or_menu_shortcuts(self):
        with patch.dict(os.environ,{'SDL_VIDEODRIVER':'dummy'}):
            import pygame
            with DesktopDisplay(scale=1) as display:
                display.set_text_mode(True)
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_q))
                pygame.event.post(pygame.event.Event(pygame.TEXTINPUT,text='qfx 456!'))
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_BACKSPACE))
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_RETURN))
                self.assertEqual(display.poll(),['text:qfx 456!','backspace','enter'])


if __name__=='__main__': unittest.main()

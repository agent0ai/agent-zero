"""Browser RPC client. No browser SDK or bundled driver executes in the host."""
import asyncio
import base64
import contextlib
import html
import json
import mimetypes
from pathlib import Path
import re
import shutil
import uuid

from helpers.sandbox_worker import SandboxWorker
from helpers.sandbox import SandboxMount
from helpers import files, kvp, chat_media, virtual_desktop
from helpers.errors import RepairableException

worker = SandboxWorker('_browser', idle_seconds=None)
root = Path(__file__).resolve().parents[3]
worker.support_files = {
    'native_display.py': root / 'helpers/native_display.py',
    'errors.py': root / 'helpers/errors.py',
    'build-gui.sh': root / 'plugins/_desktop/build/gui.sh',
    'bundle-gui.sh': root / 'plugins/_desktop/build/bundle-gui.sh',
    'build-audio.sh': root / 'plugins/_desktop/build/audio.sh',
}
MAX_MESSAGE = 128 * 1024 * 1024
STARTUP_STEPS = {
    'sandbox': 1,
    'installing': 2, 'viewer': 2,
    'chromium': 3,
    'starting_worker': 4, 'display': 4,
    'browser': 5,
    'tabs': 6, 'ready': 6,
}
RESTART_ACTION = (
    '<div class="toast-action-row"><button type="button" class="button confirm" '
    '@click.stop="$store.notificationStore.dismissToast(toast.toastId); '
    "(await import('/plugins/_browser/webui/browser-store.js')).store.restartChromium()\">"
    'Restart Chromium</button></div>')


class BrowserStartupError(RuntimeError):
    """Chromium could not be launched for this request."""


def report_startup_failure(failure):
    from agent import AgentContext
    from helpers.notification import NotificationPriority, NotificationType
    notifications = AgentContext.get_notification_manager()
    reason, _, reported = failure.partition('\n')
    # A toast scrolls past a fixed height, so the action sits above Chromium's own lines.
    message = (html.escape(reason) + RESTART_ACTION
               + f'<div class="toast-action-row">{html.escape(reported)}</div>' * bool(reported))
    shown = next((item for item in notifications.notifications if item.id == 'browser-startup-failed'), None)
    # Requests sharing one failed launch, and retries while the toast is still up, keep that toast.
    if shown and not shown.read and shown.message == message:
        return
    notifications.add_notification(NotificationType.ERROR, NotificationPriority.HIGH, message,
        title='Browser could not start', display_time=0, group='browser-startup-failed', id='browser-startup-failed')


def local_file_mounts():
    """Read-only binds at their own paths, so file:// URLs the agent writes open in place."""
    from helpers import settings
    folders = {Path(files.get_abs_path('usr/projects')), Path(files.fix_dev_path(settings.get_settings()['workdir_path']))}
    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)
    return [SandboxMount(folder.resolve(), str(folder)) for folder in sorted(folders)]


def upload_request(path='', paths=None):
    if paths is not None and not isinstance(paths, list):
        raise ValueError('paths must be a list of file paths')
    selected = [*(paths or []), *([path] if str(path or '').strip() else [])]
    result = {'paths': [], 'files': []}
    for item in selected:
        raw = str(item or '').strip()
        if not raw:
            continue
        candidate = Path(files.fix_dev_path(raw) if raw.startswith('/a0/') else raw).expanduser()
        if not candidate.is_absolute():
            candidate = Path(files.get_abs_path(str(candidate)))
        candidate = candidate.resolve()
        if not candidate.is_file():
            raise FileNotFoundError(f'Upload file does not exist: {candidate}')
        result['paths'].append(str(candidate))
        result['files'].append({'name': candidate.name, 'mimeType': mimetypes.guess_type(candidate.name)[0] or 'application/octet-stream',
                                'buffer': base64.b64encode(candidate.read_bytes()).decode()})
    if not result['files']:
        raise ValueError('upload_file requires path or non-empty paths')
    return result


class BrowserConnection:
    def __init__(self, context_id):
        self.context_id = context_id
        self.process = None
        self.reader_task = None
        self.pending = {}
        self.consumers = {}
        self.frame_tasks = set()
        self.start_lock = asyncio.Lock()
        self.write_lock = asyncio.Lock()
        self.token = 'browser-' + uuid.uuid4().hex
        self.profile = Path(files.get_abs_path('usr/plugins/_browser/profile'))
        self.downloads = Path(files.get_abs_path('usr/downloads/browser'))
        self._startup = {'state': 'idle', 'stage': 'idle', 'message': 'Browser is stopped'}
        self._closing = False

    def startup_status(self):
        progress = dict(self._startup)
        if progress['state'] == 'starting' and progress['stage'] == 'sandbox':
            setup = worker.status()
            if setup['state'] == 'starting':
                progress = setup
        return {**progress, 'step': STARTUP_STEPS.get(progress['stage']), 'steps': 6}

    def startup_progress(self, stage, message):
        if stage not in {*STARTUP_STEPS, 'idle', 'error'}:
            return
        state = stage if stage in {'idle', 'ready', 'error'} else 'starting'
        self._startup = {'state': state, 'stage': stage, 'message': str(message)[:240]}

    async def start(self, context_id):
        async with self.start_lock:
            if self.process and self.process.returncode is None and self.reader_task and not self.reader_task.done():
                return
            if self.process:
                await self.close()
            self._closing = False
            from plugins._browser.helpers.config import get_browser_config, build_browser_launch_config
            config = get_browser_config()
            launch = build_browser_launch_config(config)
            self.profile.parent.mkdir(parents=True, exist_ok=True)
            self.adopt_legacy_profile(context_id)
            worker.prepare_directory(self.profile)
            # Existing workers validate the old mount before replacing their mount list.
            Path(files.get_abs_path('tmp/browser/sessions/shared')).mkdir(parents=True, exist_ok=True)
            worker.prepare_directory(self.downloads)
            worker.mounts = [SandboxMount(self.profile.resolve(), str(self.profile), False),
                             SandboxMount(self.downloads.resolve(), str(self.downloads), False)]
            worker.mounts.extend(SandboxMount(Path(path).resolve(), path) for path in launch['extensions']['active_paths'])
            worker.mounts.extend(local_file_mounts())
            display_bundle = Path('/usr/local/lib/tuxee-gui')
            if (display_bundle / 'bin/tuxee-Xvnc').is_file():
                worker.mounts.append(SandboxMount(display_bundle, '/opt/tuxee-gui'))
            audio_bundle = Path('/usr/local/lib/tuxee-audio')
            if (audio_bundle / 'tuxee-pulseaudio').is_file():
                worker.mounts.append(SandboxMount(audio_bundle, str(audio_bundle)))
            native_tools = Path('/opt/tuxee-guest-bin')
            if native_tools.is_dir():
                worker.mounts.extend([
                    SandboxMount(native_tools, '/opt/tuxee-guest-bin'),
                    SandboxMount(audio_bundle, '/opt/tuxee-guest-audio'),
                ])
            try:
                self.startup_progress('sandbox', 'Preparing browser sandbox')
                await worker.aprepare()
                self.startup_progress('display', 'Starting browser runtime')
                manager, _ = worker._paths()
                command = manager.process_command(worker.name, ['python', '/plugin/sandbox/rpc.py'])
                self.process = await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE, stderr=None, limit=MAX_MESSAGE)
                self.reader_task = asyncio.create_task(self.read())
                from plugins._browser.helpers.runtime import _load_browser_tabs
                exists, tabs = _load_browser_tabs()
                await self.request('init', context_id, [], {'config': config, 'launch_config': launch,
                    'profile': str(self.profile), 'downloads': str(self.downloads), 'tabs': tabs if exists else None,
                    'keyboard': {'layout': config.get('keyboard_layout', ''), 'variant': config.get('keyboard_variant', '')}})
            except BaseException:
                await self.close()
                self.startup_progress('error', 'Browser startup failed; retry to resume')
                raise

    def adopt_legacy_profile(self, context_id):
        if self.profile.exists():
            return
        sessions = Path(files.get_abs_path('tmp/browser/sessions'))
        context = re.sub(r'[^a-zA-Z0-9_.-]+', '_', context_id).strip('._') or 'default'
        for legacy in (sessions / 'shared', sessions / context):
            if legacy.is_dir():
                self.profile.parent.mkdir(parents=True, exist_ok=True)
                # tmp and usr may be different mounts; publish only a complete copy.
                if worker.prepare_directory(self.profile, legacy):
                    shutil.rmtree(legacy)
                return

    async def send(self, payload):
        data = json.dumps(payload, separators=(',', ':')).encode() + b'\n'
        if len(data) > MAX_MESSAGE:
            raise ValueError('Browser request exceeds the IPC limit')
        async with self.write_lock:
            self.process.stdin.write(data)
            await self.process.stdin.drain()

    async def read(self):
        try:
            while line := await self.process.stdout.readline():
                message = json.loads(line)
                if 'startup' in message:
                    self.startup_progress(message['startup']['stage'], message['startup']['message'])
                elif message.get('legacy_tabs_imported'):
                    kvp.remove_persistent('browser_open_tabs')
                elif 'stream' in message:
                    task = asyncio.create_task(self.deliver_frame(message))
                    self.frame_tasks.add(task)
                    task.add_done_callback(self.frame_tasks.discard)
                else:
                    future = self.pending.get(message.get('id'))
                    if future and not future.done():
                        future.set_result(message)
        finally:
            if not self._closing:
                self.startup_progress('error', 'Browser process disconnected')
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(ConnectionError('Browser worker pipe closed; operation outcome is unconfirmed'))

    async def deliver_frame(self, message):
        consumer = self.consumers.get(message['stream'])
        try:
            if consumer:
                callback = consumer[1] if message.get('stopped') else consumer[0]
                if callback:
                    result = callback() if message.get('stopped') else callback(message['frame'])
                    if asyncio.iscoroutine(result):
                        await result
        finally:
            if message.get('frame_id'):
                with contextlib.suppress(Exception):
                    await self.send({'frame_ack': message['frame_id']})

    async def request(self, method, context_id, args, kwargs, options=None, uploads=None):
        request_id = uuid.uuid4().hex
        future = self.pending[request_id] = asyncio.get_running_loop().create_future()
        try:
            await self.send({'id': request_id, 'method': method, 'context_id': context_id,
                             'args': args, 'kwargs': kwargs, 'options': options or {}, 'uploads': uploads or {}})
            try:
                response = await asyncio.wait_for(asyncio.shield(future), 180)
            except (asyncio.CancelledError, asyncio.TimeoutError) as stopped:
                await self.send({'cancel': request_id})
                try:
                    await asyncio.wait_for(asyncio.shield(future), 20)
                except Exception as exc:
                    raise RuntimeError('Browser cancellation cleanup was not confirmed') from exc
                if isinstance(stopped, asyncio.TimeoutError):
                    raise TimeoutError(f'Browser {method} did not finish within 180 seconds and was cancelled') from None
                raise
            if failure := response.get('startup_failed'):
                report_startup_failure(failure)
                if 'error' in response:
                    raise BrowserStartupError(response['error'])
            if 'error' in response:
                errors = {'TimeoutError': TimeoutError, 'ValueError': ValueError, 'KeyError': KeyError,
                          'RepairableException': RepairableException}
                raise errors.get(response.get('error_type'), RuntimeError)(response['error'])
            if response.get('cancelled'):
                raise asyncio.CancelledError()
            return response['result']
        finally:
            self.pending.pop(request_id, None)

    async def call(self, context_id, method, *args, **kwargs):
        from plugins._browser.helpers.config import get_browser_config
        from agent import AgentContext
        from plugins._browser.helpers.runtime import has_restorable_browser_tabs
        if method == 'release_cdp':
            if self.process and self.process.returncode is None:
                await self.request(method, context_id, [], {})
            return
        if not self.process and method in {'list', 'list_windows'} and not has_restorable_browser_tabs(context_id):
            return {'active_tab': None, 'windows': []} if method == 'list_windows' else {'browsers': [], 'last_interacted_browser_id': None}
        await self.start(context_id)
        context = AgentContext.get(context_id)
        options = get_browser_config(agent=context.agent0 if context else None)
        uploads = kwargs.pop("prepared_uploads", {})
        calls = args[0] if method == 'multi' else []
        selected = calls if method == 'multi' else ([{'action': method, 'path': args[2] if len(args) > 2 else kwargs.get('path', ''),
                     'paths': args[3] if len(args) > 3 else kwargs.get('paths')}] if method == 'upload_file' else [])
        for call in selected:
            if str(call.get('action') or '').strip().lower().replace('-', '_') == 'upload_file':
                path, paths = call.get('path') or '', call.get('paths')
                try:
                    key = json.dumps([path, paths])
                    if key not in uploads:
                        uploads[key] = upload_request(path, paths)
                except Exception as exc:
                    uploads[json.dumps([path, paths])] = {'error': str(exc)}
        if method == 'attach_screencast_consumer':
            self.consumers[args[0]] = (args[1], args[2] if len(args) > 2 else None)
            args = args[:1]
        result = await self.request(method, context_id, args, kwargs, options, uploads)
        if method == 'stop_screencast':
            self.consumers.pop(args[0], None)
        if method == 'screenshot_file':
            result = self.save_screenshot(result, kwargs.get('path', ''))
        if method == 'multi':
            for call, item in zip(calls, result):
                if item.get('ok') and str(call.get('action') or '').strip().lower() == 'screenshot':
                    item['result'] = self.save_screenshot(item['result'], call.get('path', ''))
        if method == 'interactive_viewer' and result.get('available'):
            self.loop = asyncio.get_running_loop()
            virtual_desktop.register_session(token=self.token, host='127.0.0.1', port=int(result['port']),
                                             owner='browser-vnc', title='Browser', resize=self.resize, password=result.pop('password'))
            result.update(token=self.token, url=f'/browser/vnc/session/{self.token}/index.html')
        return result

    def resize(self, width, height):
        future = asyncio.run_coroutine_threadsafe(
            self.request('resize_display', self.context_id, [width, height], {}), self.loop)
        try:
            return future.result(timeout=20)
        except Exception:
            future.cancel()
            return {'ok': False, 'error': 'Browser resize failed'}

    def save_screenshot(self, result, path):
        image = base64.b64decode(result.pop('image'), validate=True)
        if not str(path or '').strip():
            saved = chat_media.save_image_bytes(context_id=result['context_id'], payload=image,
                mime_type=result['mime'], category='screenshots', source='browser',
                preferred_name=f"browser-{result['browser_id']}")
            result.update(path=saved.path, a0_path=saved.a0_path, ephemeral=False, chat_scoped=True)
            load_path = saved.a0_path
        else:
            output = Path(files.fix_dev_path(path) if path.startswith('/a0/') else path)
            if not output.is_absolute():
                output = Path(files.get_abs_path(str(output)))
            if output.suffix.lower() not in {'.jpg', '.jpeg', '.png'}:
                output = output.with_name(output.name + '.jpg')
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(image)
            load_path = str(output)
            result.update(path=str(output), a0_path=files.normalize_a0_path(str(output)))
        result['vision_load'] = {'tool_name': 'vision_load', 'tool_args': {'paths': [load_path]}}
        return result

    async def close(self, delete_profile=False):
        self._closing = True
        if self.process:
            if self.process.returncode is None:
                if self.reader_task and not self.reader_task.done():
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(self.request('close', self.context_id, [], {'delete_profile': delete_profile}), 20)
                self.process.stdin.close()
                try:
                    await asyncio.wait_for(self.process.wait(), 15)
                except asyncio.TimeoutError:
                    self.process.terminate()  # Killed, the launcher would orphan a guest that still holds these pipes.
                    await self.process.wait()
            if self.reader_task:
                await asyncio.gather(self.reader_task, return_exceptions=True)
            self.process = None
        for task in list(self.frame_tasks):
            task.cancel()
        await asyncio.gather(*list(self.frame_tasks), return_exceptions=True)
        virtual_desktop.unregister_session(self.token)
        self.consumers.clear()
        await asyncio.to_thread(worker.stop)
        self.startup_progress('idle', 'Browser is stopped')
        if delete_profile:
            shutil.rmtree(self.profile, ignore_errors=True)

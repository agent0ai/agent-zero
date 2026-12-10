"""Real DOM regressions; requires Playwright and an installed Chromium browser."""

import mimetypes
from pathlib import Path
from urllib.parse import urlparse

import pytest


playwright = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def page():
    # Serve repository assets entirely in-process: no backend, keys, or user data.
    html = """<!doctype html><html><head>
    <link rel="stylesheet" href="/index.css">
    <link rel="stylesheet" href="/css/messages.css">
    <link rel="stylesheet" href="/components/messages/process-group/process-group.css">
    <script src="/vendor/katex/katex.min.js"></script>
    <script src="/vendor/katex/katex.auto-render.min.js"></script>
    <style>#chat-history {width: 100%; height: 700px; overflow: auto;}</style>
    <script>globalThis.runtimeInfo = {webuiExtensions: {js: {
      get_process_step_types: [
        '/plugins/_text_editor/extensions/webui/get_process_step_types/text-editor-types.js',
        '/plugins/_code_execution/extensions/webui/get_process_step_types/code-exe-types.js',
        '/plugins/_a0_connector/extensions/webui/get_process_step_types/computer-use-types.js'
      ],
      get_tool_message_handler: [
        '/plugins/_sandboxing/extensions/webui/get_tool_message_handler/sandbox-handler.js',
        '/plugins/_browser/extensions/webui/get_tool_message_handler/browser-tool-handler.js'
      ],
      get_message_handler: [
        '/plugins/_text_editor/extensions/webui/get_message_handler/_10_text_editor_handler.js',
        '/plugins/_code_execution/extensions/webui/get_message_handler/code-exe-handler.js',
        '/plugins/_a0_connector/extensions/webui/get_message_handler/computer-use-handler.js'
      ]
    }, html: {}}};</script>
    </head><body><div id="chat-history"></div></body></html>"""

    def serve(route):
        path = urlparse(route.request.url).path
        if path == "/":
            route.fulfill(content_type="text/html", body=html)
            return
        asset = ROOT / (path.lstrip("/") if path.startswith("/plugins/")
                        else "webui/" + path.lstrip("/"))
        if asset.is_file():
            route.fulfill(path=asset, content_type=mimetypes.guess_type(asset)[0])
        else:
            route.abort()

    with playwright.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except playwright.Error as error:
            if "Executable doesn't exist" in str(error):
                pytest.skip("Install a Playwright Chromium browser to run DOM regressions.")
            raise
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.route("**/*", serve)
        page.goto("http://render.test/")
        page.evaluate("""async () => {
          window.msgs = await import('/js/messages.js');
          window.prefs = (await import('/components/sidebar/bottom/preferences/preferences-store.js')).store;
          window.historyEl = document.getElementById('chat-history');
          window.row = (no, type, extra = {}) => ({no, id: `row-${no}`, type,
            heading: `${type} heading`, content: `${type} content`, kvps: {}, ...extra});
          window.check = (condition, message) => { if (!condition) throw new Error(message); };
          window.visible = element => element && getComputedStyle(element).display !== 'none';
        }""")
        yield page
        browser.close()


def test_sandbox_step_shows_only_action_and_name(page):
    page.evaluate("""async () => {
      prefs.detailMode = 'expanded';
      msgs.resetMessageRenderState();
      await msgs.setMessages([row(0, 'tool', {
        kvps: {_tool_name: 'sandbox', action: 'create', name: 'eth-python', network: 'host'},
        content: '{"status":"running"}'
      }), row(1, 'tool', {kvps: {_tool_name: 'sandbox'}})]);
      const steps = historyEl.querySelectorAll('.process-step.SBX');
      const values = step => [...step.querySelectorAll('.kvps-val')].map(el => el.textContent);
      check(steps.length === 2 && steps[0].querySelector('.step-badge').textContent === 'SBX', 'badge');
      check(JSON.stringify(values(steps[0])) === '["create","eth-python"]', 'create fields');
      check(JSON.stringify(values(steps[1])) === '["list"]', 'default action');
      check(!steps[0].textContent.includes('running'), 'raw response rendered');
    }""")


def test_browser_cards_hide_arguments_and_results_but_keep_details(page):
    page.evaluate(r"""async () => {
      prefs.detailMode = 'expanded';
      msgs.resetMessageRenderState();
      const state = {id: 4, currentUrl: 'https://recorded.example.test/', title: 'Result payload'};
      const url = 'https://requested.example.test/';
      const screenshot = 'img:///tmp/saved-browser-preview.jpg';
      const result = JSON.stringify({result: 'Result payload', state});
      const batch = JSON.stringify([{ok: true, result: state}, {ok: false, error: 'Result payload'}]);
      const failure = 'Browser evaluate failed: {"message":"Result payload"}';
      const notice = 'Browser action failed. See View details.';
      const cases = [
        ['open', {url}, result, url, ''],
        ['screenshot', {}, result, state.currentUrl, 'saved-browser-preview.jpg'],
        ['close', {browser_id: 4}, JSON.stringify({browsers: [{id: 7}], last_interacted_browser_id: 7}), '', ''],
        ['evaluate', {script: 'Argument payload'}, result, '', ''],
        ['cdp', {params: {value: 'Argument payload'}}, result, '', ''],
        ['content', {}, 'Result payload from the page', '', ''],
        ['list', {}, JSON.stringify({browsers: [state], last_interacted_browser_id: state.id}), '', ''],
        ['type', {text: 'Argument payload'}, result, '', ''],
        ['evaluate', {}, '{"result":"Result payload\n<< 100 Characters hidden >>', '', ''],
        ['evaluate', {}, failure, '', notice],
        ['multi', {calls: [{text: 'Argument payload'}]}, batch, '', notice],
        ['multi', {browser_failed: true}, '[{"result":{"document":"\n<< 5000 Characters hidden >>\n"}},{"ok":false}]', '', notice],
        ['content', {browser_failed: false}, 'Browser content failed: a quoted page message', '', ''],
      ];
      const logs = cases.map(([action, args, content], no) => row(no, 'tool', {
        heading: `Browser: ${action}`, content,
        kvps: {_tool_name: 'browser', action, browser_snapshot: {uri: screenshot, browser_id: 4}, ...args},
      }));
      await msgs.setMessages(logs);
      const steps = historyEl.querySelectorAll('.process-step.WWW');
      check(steps.length === cases.length, 'Browser renderer did not handle every tool row');
      cases.forEach(([action, _, __, expectedUrl, expectedContent], index) => {
        const step = steps[index];
        const closing = action === 'close';
        const fields = [...step.querySelectorAll('.kvps-key')].map(field => field.textContent);
        const expected = ['Action', ...(expectedUrl ? ['Url'] : []), ...(closing ? [] : ['Screenshot'])];
        check(fields.join(',') === expected.join(','), `Unexpected fields for ${action}: ${fields}`);
        check(step.querySelector('.step-title').textContent === logs[index].heading, `Changed heading for ${action}`);
        check(!!step.querySelector('.browser-screenshot-kvp-button') === !closing, `Screenshot changed for ${action}`);
        check((step.querySelector('.process-step-detail-content')?.textContent || '') === expectedContent, `Inline payload for ${action}`);
        if (expectedUrl) check(step.textContent.includes(expectedUrl), `URL missing for ${action}`);
      });

      const detailStore = (await import('/components/modals/process-step-detail/step-detail-store.js')).store;
      const canvasStore = (await import('/components/canvas/right-canvas-store.js')).store;
      const show = detailStore.showStepDetail;
      const open = canvasStore.openModalSurface;
      let detail, opened;
      detailStore.showStepDetail = data => detail = data;
      canvasStore.openModalSurface = (surface, payload) => opened = {surface, payload};
      try {
        steps[2].querySelector('.action-detail').click();
        check(detail?.kvps.browser_id === 4, 'Requested tab ID lost from details');
        steps[3].querySelector('.action-detail').click();
        check(detail?.kvps.script === 'Argument payload', 'Browser argument lost from details');
        check(JSON.parse(detail.content).result === 'Result payload', 'Browser result lost from details');
        await steps[3].querySelector('.action-visibility').__actionHandler();
        check(opened?.surface === 'browser' && opened.payload.browserId === 4, 'Open Browser lost its tab target');
        steps[9].querySelector('.action-detail').click();
        check(detail?.content === failure, 'Browser diagnostic lost from details');
        steps[11].querySelector('.action-detail').click();
        check(detail?.content === logs[11].content, 'Truncated batch diagnostic lost from details');
        check(!Object.hasOwn(detail.kvps, 'browser_failed'), 'Internal failure flag shown in details');
      } finally {
        detailStore.showStepDetail = show;
        canvasStore.openModalSurface = open;
      }
    }""")


def test_computer_use_cards_show_one_line_and_a_screenshot(page):
    page.evaluate(r"""async () => {
      prefs.detailMode = 'expanded';
      msgs.resetMessageRenderState();
      const note = ' Inspect the attached screenshot before the next action; do not claim or proceed from assumed state.';
      const shot = 'img:///a0/usr/chats/c/screenshots/computer-use/s.png';
      const session = 'Computer-use session started: session_id=f6f8 size=1920x1080, backend=wayland/linux, contract=v1, features=portal-remote-desktop, a0-tag. Load skill `host-computer-use-linux` before using Linux AT-SPI structural actions.';
      const cases = [
        ['capture', {}, `${session}\nCurrent screen attached: Computer-use capture id=17ea 1920x1080, coordinates=normalized_global_screen [0,1].${note}`, 'Session started, 1920x1080, wayland/linux', shot],
        ['capture', {}, `Current screen attached: Computer-use capture id=17ea 1920x1080.${note}`, '', shot],
        ['click', {x: 0.5, y: 0.5}, `Clicked left button 1 time(s). Latest screen attached: Computer-use capture id=2.${note}`, 'Clicked left button 1 time(s).', shot],
        ['list_windows', {}, "Computer-use native window list: 2 window(s). Prefer get_window_state.\n- window_id=1 app='a'\n- window_id=2 app='b'", '2 windows', ''],
        ['status', {}, 'COMPUTER_USE_SESSION_REQUIRED: ' + 'x'.repeat(300), 'COMPUTER_USE_SESSION_REQUIRED: ' + 'x'.repeat(129) + '…', ''],
      ];
      const logs = cases.map(([action, args, content, _, screenshot], no) => row(no, 'computer_use_remote', {
        heading: `icon://desktop_windows Computer use: ${action}`, content,
        kvps: {action, session_id: 'f6f8', ...args, ...(screenshot && {screenshot})},
      }));
      await msgs.setMessages(logs);
      const steps = historyEl.querySelectorAll('.process-step.DSK');
      check(steps.length === cases.length, 'computer use handler did not render every row');
      cases.forEach(([action, args, _, expected, screenshot], index) => {
        const step = steps[index];
        const fields = [...step.querySelectorAll('.kvps-key')].map(field => field.textContent);
        const wanted = ['Action', ...Object.keys(args).map(key => key.toUpperCase() === key ? key : key[0].toUpperCase() + key.slice(1)), ...(screenshot ? ['Screenshot'] : [])];
        check(fields.join(',') === wanted.join(','), `Fields for ${action}: ${fields}`);
        check(!!step.querySelector('img.kvps-img') === !!screenshot, `Screenshot for ${action}`);
        const shown = step.querySelector('.process-step-detail-content')?.textContent || '';
        check(shown === expected, `Card text for ${action}: ${shown}`);
      });
    }""")


def test_editor_line_count_updates_with_result_without_changing_heading(page):
    page.evaluate(r"""async () => {
      prefs.detailMode = 'expanded';
      msgs.resetMessageRenderState();
      const path = '/workspace/sample.txt';
      const heading = 'Writing ' + path;
      const kvps = {action:'write', path, destination:'demo', content:'first\nsecond\nthird\n'};
      const log = row(0, 'text_editor', {heading, kvps, content:''});
      await msgs.setMessages([log]);
      const step = () => historyEl.querySelector('.process-step.TXT');
      check(!step().textContent.includes('lines written'), 'count before completion');
      await msgs.setMessages([{...log, content:path + ' written in demo'}]);
      check(step().querySelector('.step-title').textContent === heading, 'write heading changed');
      check(step().querySelector('.kvps-key').textContent === 'Action', 'Action field missing');
      check(step().querySelector('.process-step-detail-content').textContent === '3 lines written', 'wrong count');
      check(!step().textContent.includes('first'), 'file body shown inline');
      const detailStore = (await import('/components/modals/process-step-detail/step-detail-store.js')).store;
      const show = detailStore.showStepDetail;
      let detail;
      detailStore.showStepDetail = data => detail = data;
      try {
        step().querySelector('.action-detail').click();
        check(detail?.kvps.content === kvps.content, 'file body lost from details');
      } finally {
        detailStore.showStepDetail = show;
      }
    }""")


def test_missing_mcp_step_keeps_canonical_tool_name_and_action(page):
    page.evaluate("""async () => {
      prefs.detailMode = 'expanded';
      msgs.resetMessageRenderState();
      await msgs.setMessages([row(0, 'mcp', {
        heading:"Using MCP tool 'docs.read_page'",
        kvps:{tool_name:'docs.read_page', action:'read'},
        content:'Tool docs_read_page_abc not found. Available tools: catalog'
      })]);
      const step = historyEl.querySelector('.process-step.MCP');
      check(step.querySelector('.step-title').textContent === "Tool not found - 'docs.read_page'", 'canonical title missing');
      check(step.querySelector('.kvps-key').textContent === 'Action', 'Action field missing');
      check(!step.textContent.includes('catalog'), 'diagnostic catalog shown inline');
      check(!!step.querySelector('.action-detail'), 'View details missing');
    }""")


def test_mcp_result_excerpt_preserves_details(page):
    page.evaluate(r"""async () => {
      prefs.detailMode = 'expanded';
      msgs.resetMessageRenderState();
      const tool = 'docs.list_pages';
      const heading = "Using MCP tool '" + tool + "'";
      const kvps = {tool_name: tool, action: 'list'};
      const content = 'Pages\nOne\nTwo\nThree\nFour\n\n<< 100 Characters hidden >>\n\nLast page';
      await msgs.setMessages([
        row(0, 'mcp', {heading, kvps, content}),
        row(1, 'mcp', {heading, kvps, content:'No pages found.'}),
        row(2, 'mcp', {heading, kvps, content:'Long result '.repeat(40)}),
      ]);
      const steps = historyEl.querySelectorAll('.process-step.MCP');
      const output = step => step.querySelector('.process-step-detail-content').textContent;
      check(output(steps[0]).startsWith('Pages\nOne'), 'opening excerpt missing');
      check(output(steps[0]).includes('Log truncated') && !output(steps[0]).includes('Four'), 'long result shown inline');
      check(output(steps[1]) === 'No pages found.', 'short result changed');
      check(output(steps[2]).length <= 320 && output(steps[2]).endsWith('...'), 'long line was not clipped');
      const detailStore = (await import('/components/modals/process-step-detail/step-detail-store.js')).store;
      const show = detailStore.showStepDetail;
      let detail;
      detailStore.showStepDetail = data => detail = data;
      try {
        steps[0].querySelector('.action-detail').click();
        check(detail?.content === content && detail?.kvps.tool_name === tool, 'original MCP result or name lost');
      } finally {
        detailStore.showStepDetail = show;
      }
    }""")


def test_speak_button_acknowledges_click_before_playback_finishes(page):
    page.evaluate("""async () => {
      const {createActionButton} = await import('/components/messages/action-buttons/simple-action-buttons.js');
      let finish;
      const pending = new Promise(resolve => { finish = resolve; });
      const speak = createActionButton('speak', '', () => pending);
      const copy = createActionButton('copy', '', () => pending);
      speak.click();
      copy.click();
      if (speak.querySelector('x-icon').name !== 'check') throw Error('Speak click was silent');
      if (copy.querySelector('x-icon').name !== 'content_copy') throw Error('Premature copy confirmation');
      finish();
      await pending;
      if (copy.querySelector('x-icon').name !== 'check') throw Error('Missing copy confirmation');
    }""")


def test_action_buttons_keep_order_and_mounted_nodes_during_updates(page):
    page.evaluate("""async () => {
      const {createActionButton, syncActionButtons} = await import(
        '/components/messages/action-buttons/simple-action-buttons.js');
      const bar = document.createElement('div');
      const expand = document.createElement('button');
      expand.className = 'expand-btn';
      const plugin = document.createElement('button');
      bar.append(expand, plugin);
      document.body.append(bar);
      const buttons = names => names.map(name => createActionButton(name));
      const order = () => [...bar.querySelectorAll('.action-button')]
        .map(button => button.dataset.actionKey.split(':')[0]).join(',');
      try {
        syncActionButtons(bar, buttons(['detail', 'copy', 'speak']));
        check(order() === 'detail,copy,speak', 'new action bar reversed its actions');
        const mounted = [...bar.querySelectorAll('.action-button')];
        mounted[1].focus();
        const observer = new MutationObserver(() => {});
        observer.observe(bar, {childList:true});
        syncActionButtons(bar, buttons(['detail', 'copy', 'speak']));
        check(observer.takeRecords().length === 0, 'stream update remounted unchanged buttons');
        observer.disconnect();
        check(document.activeElement === mounted[1], 'stream update lost button focus');
        syncActionButtons(bar, buttons(['detail', 'other', 'speak']));
        check(order() === 'detail,other,speak', 'replacement moved behind a retained action');
        check(bar.querySelector('.action-speak') === mounted[2], 'unchanged trailing action was remounted');
        syncActionButtons(bar, buttons(['copy', 'speak']));
        check(order() === 'copy,speak', 'omitting an action changed the remaining order');
        check(expand.parentNode === bar && plugin.parentNode === bar, 'extension or collapse action was removed');
        check(bar.lastChild === plugin, 'standard actions moved behind the plugin action');
      } finally {
        bar.remove();
      }
    }""")


@pytest.mark.parametrize("prompt", ["bash>", "PS>", "python> ", "node> "])
def test_code_execution_copy_restores_command_without_expanding_preview(page, prompt):
    command = (
        "first  line " + "long-command " * 30
        + "\n\n\tsecond '$& $1 $$' §§secret(TOKEN)\nlast line — END\n"
    )
    preview = " ".join(command[:250].split())[:97] + "..."
    page.evaluate("""async ({command, prompt, preview}) => {
      msgs.resetMessageRenderState();
      prefs.detailMode = 'expanded';
      window.originalExecCommand = document.execCommand;
      document.execCommand = () => {
        window.copiedOutput = document.querySelector('textarea').value;
        return true;
      };
      window.originalOpenModal = window.openModal;
      window.openModal = () => {};
      await msgs.setMessages([row(1, 'code_exe', {
        heading: 'icon://terminal code_execution_tool',
        content: prompt + preview + '\\n\\n',
        kvps: {runtime: 'terminal', session: 0, code: command},
      })]);
    }""", {"command": command, "prompt": prompt, "preview": preview})
    try:
        for output in ("", "first output\n", "first output\nlast output\n"):
            content = prompt + preview + "\n\n" + output
            page.evaluate("""async ({command, content}) => {
              await msgs.setMessage(row(1, 'code_exe', {
                heading: 'icon://terminal code_execution_tool', content,
                kvps: {runtime: 'terminal', session: 0, code: command},
              }));
            }""", {"command": command, "content": content})
            assert page.locator(".terminal-output").text_content() == content
            page.get_by_role("button", name="Copy Output", exact=True).click()
            expected = prompt + command + "\n\n" + output
            assert page.evaluate("window.copiedOutput") == expected

        page.get_by_role("button", name="Copy Command", exact=True).click()
        assert page.evaluate("window.copiedOutput") == command
        page.get_by_role("button", name="View details", exact=True).click()
        copied_detail = page.evaluate("""async () => {
          const {store} = await import('/components/modals/process-step-detail/step-detail-store.js');
          return store.getStepPrimaryContent(store.selectedStepForDetail);
        }""")
        assert copied_detail == expected
    finally:
        page.evaluate("""() => {
          document.execCommand = window.originalExecCommand;
          window.openModal = window.originalOpenModal;
        }""")


@pytest.mark.parametrize("code", [["echo first", "echo second"], {"command": "echo first"}, 42, None])
@pytest.mark.parametrize("replay", [False, True])
def test_code_execution_malformed_code_does_not_block_following_response(page, code, replay):
    page.evaluate("""async ({code, replay}) => {
      msgs.resetMessageRenderState();
      prefs.detailMode = 'expanded';
      const logs = [row(0, 'user'), row(1, 'code_exe', {
        heading: 'icon://terminal code_execution_tool - terminal',
        content: '', kvps: {runtime: 'terminal', session: 0, code},
      }), row(2, 'warning', {content: 'code must be a string'}),
      row(3, 'response', {content: 'Recovered successfully', kvps: {finished: true}})];
      if (replay) await msgs.setMessages(logs);
      else for (const log of logs) await msgs.setMessages([log]);
      check(historyEl.querySelector('#process-step-code_exe-row-1'), 'execution log missing');
      check(historyEl.querySelector('.process-group-response')?.textContent.includes('Recovered successfully'),
        'malformed code prevented the following response from rendering');
      check(JSON.stringify(logs[1].kvps.code) === JSON.stringify(code), 'rendering changed the stored arguments');
    }""", {"code": code, "replay": replay})


def test_code_execution_detail_shows_destination_and_session(page):
    page.evaluate("""async () => {
      msgs.resetMessageRenderState();
      prefs.detailMode = 'expanded';
      window.originalOpenModal = window.openModal;
      window.openModal = () => {};
      await msgs.setMessages([row(1, 'code_exe', {
        kvps: {runtime: 'terminal', execution_destination: 'Sandbox work', session: 0},
      })]);
    }""")
    try:
        page.get_by_role("button", name="View details", exact=True).click()
        labels = page.evaluate("""async () => {
          const {store} = await import('/components/modals/process-step-detail/step-detail-store.js');
          return store.selectedStepForDetail.headerLabels.map(item => item.label);
        }""")
        assert labels == ["terminal", "Sandbox work", "Session 0"]
    finally:
        page.evaluate("() => { window.openModal = window.originalOpenModal; }")


def test_code_execution_copy_preserves_output_without_a_matching_preview(page):
    page.evaluate("""async () => {
      const original = document.execCommand;
      let copied;
      document.execCommand = () => {
        copied = document.querySelector('textarea').value;
        return true;
      };
      try {
        for (const [command, content] of [
          [undefined, 'bash>old command...\\n\\noutput'],
          ['echo expected', 'bash>different command...\\n\\noutput'],
          ['echo expected', 'plain output\\n\\nmore output'],
          ['echo expected', 'bash>echo expected'],
          ['first\\nsecond', 'bash>first\\nsecond\\n\\noutput'],
        ]) {
          msgs.resetMessageRenderState();
          prefs.detailMode = 'expanded';
          await msgs.setMessages([row(1, 'code_exe', {
            content, kvps: {code: command},
          })]);
          await document.querySelector('[aria-label="Copy Output"]').__actionHandler();
          check(copied === content, 'copy rewrote output without a matching command preview');
        }
      } finally {
        document.execCommand = original;
      }
    }""")


@pytest.mark.parametrize("replay", [False, True])
def test_free_text_between_tools_stays_in_one_process_group(page, replay):
    from types import SimpleNamespace

    from extensions.python._functions.agent.Agent.hist_add_ai_response.end._10_log_plain_responses import (
        LogPlainResponses,
    )
    from helpers.llm_result import LLMResult
    from helpers.log import Log

    log = Log()
    log.log(type="user", id="question", content="Check the sources")
    log.log(type="agent", id="start", thoughts=["Starting the check"])
    log.log(type="code_exe", id="lookup", content="First source found")
    progress = log.log(type="agent", id="progress")
    agent = SimpleNamespace(loop_data=SimpleNamespace(
        params_temporary={"log_item_generating": progress},
    ))
    result = LLMResult(response="Checking a second source.")
    LogPlainResponses(agent).execute(data={
        "args": (agent, result.response), "kwargs": {"llm_result": result},
    })
    log.log(type="code_exe", id="check", content="Sources agree")
    log.log(type="response", id="answer", content="Verified answer", finished=True)
    records = [{key: getattr(item, key) for key in (
        "no", "id", "type", "heading", "content", "kvps", "agentno",
    )} for item in log.logs]

    page.evaluate("""async ({records, replay}) => {
      msgs.resetMessageRenderState();
      prefs.detailMode = 'expanded';
      if (replay) {
        await msgs.setMessages(records);
      } else {
        for (const record of records.slice(0, -1)) {
          await msgs.setMessages([record]);
          check(!historyEl.querySelector('.process-group-response'),
            'progress text became a final response');
        }
        await msgs.setMessages([records.at(-1)]);
      }
      check(historyEl.querySelectorAll('.process-group').length === 1,
        'free text split the process group');
      check(historyEl.querySelectorAll('.process-group-response').length === 1,
        'only the response tool should create an answer bubble');
      check(historyEl.textContent.includes('Checking a second source.'),
        'progress thoughts disappeared');
      check(historyEl.textContent.includes('Verified answer'), 'final answer disappeared');
    }""", {"records": records, "replay": replay})


def test_preset_switch_preserves_composer_and_saved_chat_draft(page):
    page.evaluate("""async () => {
      const input = (await import('/components/chat/input/input-store.js')).store;
      const chats = (await import('/components/sidebar/chats/chats-store.js')).store;
      const {switcherState, switcherMethods} = await import('/plugins/_model_config/webui/switcher-mixin.js');
      const previousFetch = window.fetch, previousAlpine = window.Alpine, previousChat = chats.selected;
      const requests = [];
      const editor = document.createElement('textarea');
      editor.id = 'chat-input';
      document.body.append(editor);
      try {
        chats.selected = 'draft-chat';
        window.fetch = async (url, options) => {
          if (url === '/api/csrf_token') return new Response(JSON.stringify({ok:true, token:'fixture'}));
          requests.push(JSON.parse(options.body));
          return new Response(JSON.stringify({ok:true, preset_name:'Fast'}));
        };
        input.mountEditor(editor);
        input.message = 'An unfinished prompt\\nwith a second line';
        const draft = input.message;
        window.Alpine = {store: name => name === 'chats' ? {selected:'draft-chat'} : undefined};
        const switcher = {...switcherState, ...switcherMethods,
          loadSwitcherState: async () => ({allowed:true, presets:[{name:'Fast'}],
            override:{preset_name:'Fast'}, configuredPreset:'Default', effectivePreset:'Fast'})};
        check(await switcher.selectPresetSwitch('draft-chat', 'Fast'), 'preset switch failed');
        await switcher.refreshSwitcher('draft-chat');
        check(switcher.switcherEffectivePreset === 'Fast', 'preset selection did not change');
        check(requests[0].context_id === 'draft-chat', 'preset switch targeted another chat');
        check(input.message === draft && editor.value === draft, 'preset switch cleared the composer');
        check(sessionStorage.getItem('a0:chat-draft:draft-chat') === draft, 'preset switch erased session recovery');
      } finally {
        window.fetch = previousFetch;
        window.Alpine = previousAlpine;
        input.unmountEditor(editor);
        chats.selected = previousChat;
        editor.remove();
      }
    }""")


@pytest.mark.parametrize("mode", ["collapsed", "current", "expanded"])
@pytest.mark.parametrize("replay", [False, True])
@pytest.mark.parametrize("enabled", [False, True])
def test_plugin_declarations_match_live_and_replayed_dom(page, mode, replay, enabled):
    page.evaluate("""async ({mode, replay, enabled}) => {
      const cache = await import('/js/cache.js');
      const extensions = await import('/js/extensions.js');
      const area = 'frontend_extensions_js(extensions)(plugins)';
      const handlers = await extensions.loadJsExtensions('get_message_handler');
      const declarations = await extensions.loadJsExtensions('get_process_step_types');
      const custom = {path: 'test-plugin', module: {
        default(data) {
          if (['custom_step', 'second_custom_step'].includes(data.type)) {
            data.handler = log => msgs.drawProcessStep({
              id: log.id, title: log.heading, code: 'TEST', content: log.content, log,
            });
          } else if (data.type === 'custom_note') {
            data.handler = msgs.drawMessageDefault;
          }
        },
      }};
      try {
        extensions.clearCache();
        cache.add(area, 'get_message_handler', enabled ? [...handlers, custom] : []);
        cache.add(area, 'get_process_step_types', enabled ? [...declarations, {
          path: 'test-types', module: { default({processStepTypes}) {
            for (const type of ['custom_step', 'second_custom_step', 'unhandled_step']) processStepTypes.add(type);
          }},
        }] : []);
        prefs.detailMode = mode;
        prefs.showUtils = false;
        for (const type of ['code_exe', 'text_editor', 'custom_step', 'second_custom_step', 'unhandled_step', 'custom_note', 'unknown']) {
          const isStep = !(enabled && type === 'custom_note');
          msgs.resetMessageRenderState();
          const logs = [row(0, 'user'), row(1, 'agent'), row(2, type)];
          if (replay) logs.push(row(3, 'util'));
          await msgs.setMessages(logs);
          if (!replay) await msgs.setMessages([row(3, 'util')]);
          const group = historyEl.querySelector('.process-group');
          check(visible(group), `${type}: memory search hid previous process group`);
          check(!!group.querySelector(`#process-step-${type}-row-2`) === isStep, `${type}: classification disagrees with renderer`);
          check(!!group.querySelector('#process-step-util-row-3') === isStep, `${type}: utility crossed standalone boundary`);
          prefs.showUtils = true;
          check(visible(historyEl.querySelector('#process-step-util-row-3')), `${type}: utility toggle`);
          prefs.showUtils = false;
          await msgs.setMessages([row(4, 'response', {kvps: {finished: true}})]);
          check(historyEl.textContent.includes('response content'), `${type}: root response missing`);
        }
      } finally {
        cache.add(area, 'get_message_handler', handlers);
        cache.add(area, 'get_process_step_types', declarations);
      }
    }""", {"mode": mode, "replay": replay, "enabled": enabled})


def test_plugin_types_refresh_after_extension_cache_invalidation(page):
    page.evaluate("""async () => {
      const extensions = await import('/js/extensions.js');
      const manifest = runtimeInfo.webuiExtensions.js;
      const paths = manifest.get_message_handler;
      const typePaths = manifest.get_process_step_types;
      try {
        for (const enabled of [true, false, true]) {
          manifest.get_message_handler = enabled ? paths : [];
          manifest.get_process_step_types = enabled ? typePaths : [];
          extensions.clearCache();
          msgs.resetMessageRenderState();
          await msgs.setMessages([row(0, 'util'), row(1, 'text_editor')]);
          const group = historyEl.querySelector('.process-group:not(.utility-only)');
          check(group && visible(group), 'disabled plugin fallback lost process grouping');
          check(group.querySelector('#process-step-util-row-0'), 'utility lookahead missed plugin or fallback type');
          check(!!group.querySelector('.TXT') === enabled, 'stale handler survived extension invalidation');
        }
      } finally {
        manifest.get_message_handler = paths;
        manifest.get_process_step_types = typePaths;
        extensions.clearCache();
      }
    }""")


@pytest.mark.parametrize("step_type", ["text_editor", "unknown_step"])
def test_process_group_paging_preserves_hidden_utilities(page, step_type):
    page.evaluate("""async (stepType) => {
      prefs.showUtils = false;
      msgs.resetMessageRenderState();
      const logs = [row(0, 'user'), row(1, 'util')];
      for (let no = 2; no < 126; no++) logs.push(row(no, stepType));
      await msgs.setMessages(logs);
      await msgs.setMessages([row(126, 'util')]);
      const group = historyEl.querySelector('.process-group');
      check(visible(group), 'capped plugin group became hidden');
      check(group.querySelectorAll('.process-step').length === 50, 'process step cap');
    }""", step_type)
    page.locator('.process-group-show-more').click()
    page.wait_for_function("document.querySelectorAll('.process-step').length === 100")
    page.locator('.process-group-show-more').click()
    page.wait_for_function("document.querySelectorAll('.process-step').length === 126")
    page.evaluate("""async () => {
      await msgs.setMessages([row(127, 'response', {kvps: {finished: true}})]);
      await msgs.setMessages([row(128, 'util')]);
      const group = historyEl.querySelector('.process-group');
      check(visible(group) && group.querySelector('.process-group-response'), 'completion disappeared');
      check(!group.querySelector('#process-step-util-row-128'), 'post-response utility reopened group');
    }""")


def test_subordinate_response_with_shared_gen_id_preserves_gen_step(page):
    page.evaluate("""async () => {
      for (const replay of [false, true]) {
        msgs.resetMessageRenderState();
        const logs = [row(0, 'user'), row(1, 'agent', {content: 'thinking out loud'}),
          row(1, 'response', {agentno: 1, heading: 'A1: Responding', content: 'subordinate answer'})];
        if (replay) await msgs.setMessages(logs);
        else { await msgs.setMessages(logs.slice(0, 2)); await msgs.setMessages([logs[2]]); }
        const gen = historyEl.querySelector('#process-step-agent-row-1');
        const res = historyEl.querySelector('#process-step-response-row-1');
        check(gen && gen.textContent.includes('agent heading'), 'GEN step was wiped by the shared-id response');
        check(res && res.textContent.includes('A1:'), 'subordinate response step missing');
        check(gen !== res, 'shared id collapsed GEN and response into one step');
      }
    }""")


def test_context_reset_during_plugin_module_loading(page):
    page.route('**/plugins/delayed-handler.js', lambda route: route.fulfill(
        content_type='text/javascript', body='''
        await new Promise(resolve => { globalThis.releasePlugin = resolve; });
        export default function ({processStepTypes}) { processStepTypes.add('delayed_step'); }
        '''))
    page.evaluate("""async () => {
      window.extensions = await import('/js/extensions.js');
      window.originalHandlerPaths = runtimeInfo.webuiExtensions.js.get_process_step_types;
      runtimeInfo.webuiExtensions.js.get_process_step_types = ['/plugins/delayed-handler.js'];
      extensions.clearCache();
      msgs.resetMessageRenderState();
      window.pendingRender = msgs.setMessages([row(0, 'agent')]);
    }""")
    page.wait_for_function('typeof releasePlugin === "function"')
    page.evaluate("""async () => {
      try {
        msgs.resetMessageRenderState();
        releasePlugin();
        await pendingRender;
        check(!historyEl.querySelector('.message-container'), 'old chat rendered after context reset');
        check(msgs.getMessageWindowState().total === 0, 'old chat leaked into raw-log cache');
      } finally {
        runtimeInfo.webuiExtensions.js.get_process_step_types = originalHandlerPaths;
        extensions.clearCache();
      }
    }""")



def test_context_reset_during_fallback_resolution(page):
    page.evaluate("""async () => {
      window.handlerCache = await import('/js/cache.js');
      const extensions = await import('/js/extensions.js');
      window.originalHandlers = await extensions.loadJsExtensions('get_message_handler');
      handlerCache.add('frontend_extensions_js(extensions)(plugins)', 'get_message_handler', [
        ...originalHandlers, {path: 'delayed-fallback', module: {default: async data => {
          if (data.type === 'delayed_fallback') await new Promise(resolve => { window.releaseFallback = resolve; });
        }}},
      ]);
      msgs.resetMessageRenderState();
      window.pendingRender = msgs.setMessages([row(0, 'delayed_fallback')]);
    }""")
    page.wait_for_function('typeof releaseFallback === "function"')
    page.evaluate("""async () => {
      try {
        msgs.resetMessageRenderState();
        releaseFallback();
        await pendingRender;
        check(msgs.getMessageWindowState().total === 0, 'stale fallback resolution repopulated cache');
        check(!historyEl.querySelector('.message-container'), 'stale fallback resolution rendered old chat');
        await msgs.setMessages([row(0, 'user')]);
        check(historyEl.querySelector('#message-row-0'), 'new chat did not resume');
      } finally {
        handlerCache.add('frontend_extensions_js(extensions)(plugins)', 'get_message_handler', originalHandlers);
      }
    }""")


@pytest.mark.parametrize("mode", ["collapsed", "current", "expanded"])
@pytest.mark.parametrize("replay", [False, True])
def test_utility_group_promotion_keeps_one_visible_group_and_unique_id(page, mode, replay):
    page.evaluate("""async ({mode, replay}) => {
      prefs.detailMode = mode;
      prefs.showUtils = false;
      for (const type of ['agent', 'text_editor', 'code_exe', 'unknown_step']) {
        msgs.resetMessageRenderState();
        const logs = [row(0, 'user'), row(1, 'util'), row(2, type)];
        if (replay) await msgs.setMessages(logs);
        else {
          await msgs.setMessages(logs.slice(0, 2));
          check(!visible(historyEl.querySelector('.process-group')), 'utility-only group should start hidden');
          await msgs.setMessages([logs[2]]);
        }
        const group = historyEl.querySelector('.process-group');
        check(visible(group), `${type}: first substantive step did not reveal utility group`);
        check(historyEl.querySelectorAll('.process-group').length === 1, `${type}: promotion split the group`);
        check(historyEl.querySelectorAll(`[id="${group.id}"]`).length === 1, 'process group ID belongs to multiple nodes');
        check(document.getElementById(group.id) === group, 'ID lookup must return the process group itself');
        await msgs.setMessages([row(2, type, {heading: 'Updated step'}), row(3, 'util')]);
        check(visible(group), 'streaming update hid the promoted group');
        await msgs.setMessages([row(4, 'response')]);
        check(group.querySelector('.process-group-response'), 'response detached from promoted group');
      }
    }""", {"mode": mode, "replay": replay})


@pytest.mark.parametrize("replay", [False, True])
@pytest.mark.parametrize("boundary", ["user", "error", "hint", "model_setup_gate", "custom_note"])
def test_process_group_lookup_stops_at_standalone_tail(page, replay, boundary):
    page.evaluate("""async ({replay, boundary}) => {
      const cache = await import('/js/cache.js');
      const extensions = await import('/js/extensions.js');
      const area = 'frontend_extensions_js(extensions)(plugins)';
      const handlers = await extensions.loadJsExtensions('get_message_handler');
      cache.add(area, 'get_message_handler', [...handlers, {path: 'standalone-test', module: {
        default(data) { if (data.type === 'custom_note') data.handler = msgs.drawMessageDefault; },
      }}]);
      try {
        prefs.showUtils = false;
        for (const nextType of ['util', 'agent', 'warning', 'rate_limit', 'response']) {
          msgs.resetMessageRenderState();
          const logs = [row(0, 'user'), row(1, 'agent'), row(2, boundary), row(3, nextType)];
          if (replay) await msgs.setMessages(logs);
          else for (const log of logs) await msgs.setMessages([log]);
          const first = historyEl.querySelector('#process-step-agent-row-1').closest('.process-group');
          const next = historyEl.querySelector('#process-step-util-row-3, #process-step-agent-row-3, #process-step-warning-row-3, #process-step-rate_limit-row-3, #message-row-3');
          check(visible(first), `${boundary} -> ${nextType}: hid previous process group`);
          check(next && !first.contains(next), `${boundary} -> ${nextType}: crossed standalone boundary`);
          const boundaryElement = historyEl.querySelector('#message-row-2');
          check(boundaryElement.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING,
            `${boundary} -> ${nextType}: reordered messages`);
        }
      } finally {
        cache.add(area, 'get_message_handler', handlers);
      }
    }""", {"replay": replay, "boundary": boundary})

import json
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager, suppress

from plugins._telegram_integration.helpers.sandbox import Bot, TelegramEvent as TgMessage, TelegramEvent as CallbackQuery

from agent import AgentContext, UserMessage
from helpers import files, projects, subagents
from helpers import message_queue as mq
from helpers.notification import NotificationManager, NotificationType, NotificationPriority
from helpers.persist_chat import save_tmp_chat
from helpers.print_style import PrintStyle
from helpers.errors import format_error
from helpers.security import safe_filename
from initialize import initialize_agent

from plugins._telegram_integration.helpers import telegram_client as tc
from plugins._telegram_integration.helpers import command_ui
from plugins._telegram_integration.helpers import slash_commands
from plugins._telegram_integration.helpers import reply_routing, scopes
from plugins._telegram_integration.helpers.bot_manager import get_bot
from plugins._telegram_integration.helpers.constants import (
    DOWNLOAD_FOLDER,
    STATE_FILE,
    CTX_TG_BOT,
    CTX_TG_CHAT_ID,
    CTX_TG_CHAT_TYPE,
    CTX_TG_USER_ID,
    CTX_TG_USERNAME,
    CTX_TG_TYPING_STOP,
    CTX_TG_REPLY_TO,
    CTX_TG_THREAD_ID,
    CTX_TG_ATTACHMENTS,
    CTX_TG_KEYBOARD,
)

# Chat mapping: (bot_name, tg_user_id) → AgentContext ID

_chat_map_lock = threading.Lock()


def _load_state() -> dict:
    path = files.get_abs_path(STATE_FILE)
    if os.path.isfile(path):
        try:
            return json.loads(files.read_file(path))
        except Exception:
            return {}
    return {}


def _save_state(state: dict):
    path = files.get_abs_path(STATE_FILE)
    files.make_dirs(path)
    files.write_file(path, json.dumps(state))


def _map_key(bot_name: str, user_id: int, chat_id: int) -> str:
    return f"{bot_name}:{user_id}:{chat_id}"


def cleanup_old_attachments(bots_cfg: dict):
    """Remove downloaded attachment files older than per-bot max age. 0 = keep forever."""
    total_removed = 0
    upload_dir = files.get_abs_path(DOWNLOAD_FOLDER)
    if not os.path.isdir(upload_dir):
        return
    for bot_name, bot_cfg in bots_cfg.items():
        if not bot_name:
            continue
        max_age_hours = bot_cfg.get("attachment_max_age_hours", 0)
        if not max_age_hours or max_age_hours <= 0:
            continue
        prefix = safe_filename(f"tg_{bot_name}_")
        if not prefix:
            continue
        cutoff = time.time() - max_age_hours * 3600
        for name in os.listdir(upload_dir):
            if not name.startswith(prefix):
                continue
            path = os.path.join(upload_dir, name)
            try:
                if os.path.isfile(path) and os.path.getmtime(path) < cutoff:
                    os.remove(path)
                    total_removed += 1
            except OSError:
                pass
    if total_removed:
        PrintStyle.info(f"Telegram: cleaned up {total_removed} old attachment(s)")

# Access control

def _matches_users(entries, user_id: int, username: str | None) -> bool:
    for entry in entries or []:
        entry_str = str(entry).strip()
        if entry_str.startswith("@"):
            if username and f"@{username}" == entry_str:
                return True
        else:
            try:
                if int(entry_str) == user_id:
                    return True
            except ValueError:
                if username and entry_str.lower() == username.lower():
                    return True
    return False


def _is_allowed(bot_cfg: dict, user_id: int, username: str | None) -> bool:
    allowed = bot_cfg.get("allowed_users") or []
    return not allowed or _matches_users(allowed, user_id, username)


def _is_admin(bot_cfg: dict, user_id: int, username: str | None) -> bool:
    """Administrative access is explicit; an empty list grants nobody access."""
    return _matches_users(bot_cfg.get("admin_users"), user_id, username)


def _get_project(bot_cfg: dict, user_id: int) -> str:
    user_projects = bot_cfg.get("user_projects") or {}
    project = user_projects.get(str(user_id), "")
    if not project:
        project = bot_cfg.get("default_project", "")
    return project

# Message handlers for events forwarded by the Telegram worker

async def handle_start(message: TgMessage, bot_name: str, bot_cfg: dict):
    """Handle /start command."""
    user = message.from_user
    if not user:
        return

    if not _is_allowed(bot_cfg, user.id, user.username):
        await message.reply("You are not authorized to use this bot.")
        return

    instance = get_bot(bot_name)
    if not instance:
        return

    await _send_with_temp_bot(
        instance.bot.token, message.chat.id,
        f"\U0001f44b Hello {user.first_name}! I'm connected to Agent Zero.\n\n"
        "Send me a message and I'll process it.\n"
        "Use /clear to reset the conversation.\n"
        "Use /project, /model, /agent, or /send to control the current chat.",
        parse_mode=None,
        reply_to_message_id=message.message_id,
    )

    # Ensure a chat context exists
    await _get_or_create_context(bot_name, bot_cfg, message)


async def handle_message(message: TgMessage, bot_name: str, bot_cfg: dict):
    """Handle incoming user message."""
    user = message.from_user
    if not user:
        return

    if not _is_allowed(bot_cfg, user.id, user.username):
        return

    instance = get_bot(bot_name)
    if not instance:
        return

    text = _extract_message_content(message)
    context = await _get_or_create_context(bot_name, bot_cfg, message)
    if not context:
        await _send_with_temp_bot(
            instance.bot.token, message.chat.id,
            "Failed to create chat session.",
            parse_mode=None,
        )
        return
    context.data[CTX_TG_CHAT_TYPE] = str(message.chat.type or "")

    text = _normalize_bot_command(text, instance)
    if text is None:
        return
    text = await slash_commands.handle(
        context, instance.bot.token, message.chat.id, message.message_id, text,
        is_admin=_is_admin(bot_cfg, user.id, user.username),
    )
    if text is None:
        return
    if not scopes.context_config(context):
        return

    # Use temp bot for downloads (cross-event-loop safe)
    async with _temp_bot(instance.bot.token) as dl_bot:
        attachments = await _download_attachments(dl_bot, message, bot_name=bot_name)

    # Build user message with prompt
    agent = context.agent0
    user_msg = agent.read_prompt(
        "fw.telegram.user_message.md",
        sender=_format_user(user),
        body=text,
    )

    if context.is_running():
        # Keep this message's quote target and topic on the queue until its turn.
        item = mq.add(
            context, user_msg, attachments,
            context_updates=reply_routing.message_target(message),
        )
        save_tmp_chat(context)
        await _send_with_temp_bot(
            instance.bot.token,
            message.chat.id,
            f"Queued message #{item.get('seq', len(mq.get_queue(context)))}. Use /send to flush queued work, or /steer <message> to interrupt the active run.",
            parse_mode=None,
            reply_to_message_id=message.message_id,
        )
        return

    context.data.update(reply_routing.message_target(message))

    # Start persistent typing indicator (thread-based, works across event loops)
    typing_stop = _start_typing(instance.bot.token, message.chat.id)

    # Store stop event so send_telegram_reply can cancel typing
    context.data[CTX_TG_TYPING_STOP] = typing_stop

    msg_id = str(uuid.uuid4())
    mq.log_user_message(context, user_msg, attachments, message_id=msg_id, source=" (telegram)")
    context.communicate(UserMessage(
        message=user_msg,
        attachments=attachments,
        id=msg_id,
    ))

    save_tmp_chat(context)

    # Send notification
    if bot_cfg.get("notify_messages", False):
        username_str = f"@{user.username}" if user.username else str(user.id)
        preview = (text[:80] + "...") if len(text) > 80 else text
        NotificationManager.send_notification(
            type=NotificationType.INFO,
            priority=NotificationPriority.HIGH,
            title="Telegram: new message",
            message=f"From {username_str}: {preview}",
            display_time=10,
            group="telegram",
        )


async def handle_callback_query(query: CallbackQuery, bot_name: str, bot_cfg: dict):
    """Handle inline keyboard button press."""
    user = query.from_user
    if not user or not query.message:
        return

    if not _is_allowed(bot_cfg, user.id, user.username):
        await query.answer("Not authorized.")
        return

    await query.answer()

    # Treat callback data as a user message
    text = query.data or ""
    if not text:
        return

    context = await _get_or_create_context_from_user(
        bot_name, bot_cfg, user.id, user.username, query.message.chat.id, str(query.message.chat.type or ""),
        reply_routing.forum_topic(query.message),
    )
    if not context:
        return

    instance = get_bot(bot_name)
    handled = False
    if instance:
        try:
            handled, command_text = await slash_commands.handle_callback(
                context, instance.bot.token, query.message.chat.id,
                query.message.message_id, text,
                is_admin=_is_admin(bot_cfg, user.id, user.username),
            )
            if handled:
                if command_text is None:
                    return
                text = command_text
            if await command_ui.handle_callback(
                context,
                instance.bot.token,
                query.message.chat.id,
                query.message.message_id,
                text,
            ):
                return
        except Exception as e:
            PrintStyle.error(f"Telegram callback failed: {format_error(e)}")
            if text.startswith(("tg:", "a0:")):
                await slash_commands.reply(instance.bot.token, query.message.chat.id,
                    query.message.message_id, f"Command failed: {e}")
                return
    if text.startswith(("tg:", "a0:")):
        return

    if instance and not handled:
        text = _normalize_bot_command(text, instance)
        if text is None:
            return

        text = await slash_commands.handle(context, instance.bot.token,
            query.message.chat.id, query.message.message_id, text,
            is_admin=_is_admin(bot_cfg, user.id, user.username))
        if text is None:
            return

    if not scopes.context_config(context):
        return

    agent = context.agent0
    user_msg = agent.read_prompt(
        "fw.telegram.user_message.md",
        sender=_format_user(user),
        body=f"[Button pressed: {text}]",
    )

    msg_id = str(uuid.uuid4())
    if context.is_running():
        mq.add(
            context, user_msg, [],
            context_updates=reply_routing.message_target(query.message),
        )
        save_tmp_chat(context)
        if instance:
            await slash_commands.reply(instance.bot.token, query.message.chat.id,
                query.message.message_id, "Message queued. Use /send to flush it or /steer to intervene.")
        return
    context.data.update(reply_routing.message_target(query.message))
    mq.log_user_message(context, user_msg, [], message_id=msg_id, source=" (telegram)")
    context.communicate(UserMessage(message=user_msg, id=msg_id))
    save_tmp_chat(context)


async def handle_new_members(message: TgMessage, bot_name: str, bot_cfg: dict):
    """Send welcome message when new members join a group."""
    if not bot_cfg.get("welcome_enabled", False):
        return

    new_members = message.new_chat_members or []
    if not new_members:
        return

    instance = get_bot(bot_name)
    if not instance:
        return

    template = bot_cfg.get("welcome_message", "").strip()
    if not template:
        template = "Welcome, {name}!"

    for member in new_members:
        if member.is_bot:
            continue
        name = member.full_name or member.first_name or str(member.id)
        text = template.replace("{name}", name)
        await _send_with_temp_bot(instance.bot.token, message.chat.id, text, parse_mode=None)

# Context management

def get_bound_context(bot_name: str, user_id: int, chat_id: int):
    ctx_id = _load_state().get("chats", {}).get(_map_key(bot_name, user_id, chat_id))
    context = AgentContext.get(ctx_id) if ctx_id else None
    if context and all(context.data.get(key) == value for key, value in (
        (CTX_TG_BOT, bot_name), (CTX_TG_USER_ID, user_id), (CTX_TG_CHAT_ID, chat_id),
    )):
        return context
    return None

async def _get_or_create_context(
    bot_name: str,
    bot_cfg: dict,
    message: TgMessage,
) -> AgentContext | None:
    user = message.from_user
    if not user:
        return None
    return await _get_or_create_context_from_user(
        bot_name, bot_cfg, user.id, user.username, message.chat.id, str(message.chat.type or ""),
        reply_routing.forum_topic(message),
    )


async def _get_or_create_context_from_user(
    bot_name: str,
    bot_cfg: dict,
    user_id: int,
    username: str | None,
    chat_id: int,
    chat_type: str = "",
    thread_id: int | None = None,
) -> AgentContext | None:
    key = _map_key(bot_name, user_id, chat_id)

    with _chat_map_lock:
        state = _load_state()
        chats = state.setdefault("chats", {})
        # Check if existing context is still alive
        ctx = get_bound_context(bot_name, user_id, chat_id)
        if ctx:
            ctx.data[CTX_TG_CHAT_TYPE] = chat_type or ctx.data.get(CTX_TG_CHAT_TYPE, "")
            if not ctx.is_running():
                ctx.data[CTX_TG_THREAD_ID] = thread_id
            ctx.data[CTX_TG_USERNAME] = username or ""
            scopes.remember_config(ctx, bot_cfg)
            return ctx
        chats.pop(key, None)

        # Create new context
        try:
            project, profile = bot_cfg.get("_initial_scope", (_get_project(bot_cfg, user_id), ""))
            if profile and profile not in subagents.get_available_agents_dict(project or None):
                raise ValueError("The configured Telegram agent profile is unavailable in its project.")
            config = initialize_agent(override_settings={"agent_profile": profile}) if profile else initialize_agent()
            display_name = f"@{username}" if username else str(user_id)
            ctx = AgentContext(config, name=f"Telegram: {display_name}")

            ctx.data[CTX_TG_BOT] = bot_name
            scopes.remember_config(ctx, bot_cfg)
            ctx.data[CTX_TG_CHAT_ID] = chat_id
            ctx.data[CTX_TG_THREAD_ID] = thread_id
            ctx.data[CTX_TG_CHAT_TYPE] = chat_type
            ctx.data[CTX_TG_USER_ID] = user_id
            ctx.data[CTX_TG_USERNAME] = username or ""

            if project:
                projects.activate_project(ctx.id, project)

            if not scopes.context_config(ctx):
                return None

            # Inherit model override from an existing context in the same project
            _inherit_model_override(ctx)

            chats[key] = ctx.id
            _save_state(state)

            PrintStyle.success(
                f"Telegram ({bot_name}): new chat {ctx.id} for user {display_name}"
            )
            return ctx

        except Exception as e:
            PrintStyle.error(f"Telegram: failed to create context: {format_error(e)}")
            return None

# Message content extraction

def _normalize_bot_command(text: str, instance) -> str | None:
    """Remove this bot's command suffix; ignore commands addressed to other bots."""
    import re

    match = re.match(r"^(\s*/[^\s@]+)@([^\s]+)([\s\S]*)$", text)
    if not match:
        return text
    username = getattr(instance.bot_info, "username", "") or ""
    if match.group(2).casefold() != username.casefold():
        return None
    return match.group(1) + match.group(3)

def _extract_message_content(message: TgMessage) -> str:
    parts = []

    if message.text:
        parts.append(message.text)
    elif message.caption:
        parts.append(message.caption)

    if message.location:
        loc = message.location
        parts.append(f"[Location: {loc.latitude}, {loc.longitude}]")

    if message.contact:
        c = message.contact
        parts.append(f"[Contact: {c.first_name} {c.last_name or ''} phone={c.phone_number}]")

    if message.sticker:
        parts.append(f"[Sticker: {message.sticker.emoji or ''}]")

    # Simple attachment indicators
    for attr, label in [("voice", "Voice message"), ("video_note", "Video note")]:
        if getattr(message, attr, None):
            parts.append(f"[{label} — see attachment]")

    return "\n".join(parts) if parts else "[No text content]"


async def _download_attachments(bot, message: TgMessage, bot_name: str = "") -> list[str]:
    """Download photos, documents, audio, voice, video from message."""
    paths: list[str] = []
    tg_prefix = f"tg_{bot_name}_" if bot_name else "tg_"
    # Host-local path for actual file I/O
    download_dir = files.get_abs_path(DOWNLOAD_FOLDER)
    os.makedirs(download_dir, exist_ok=True)
    # Docker-style path for agent references
    download_dir_ref = files.get_abs_path_dockerized(DOWNLOAD_FOLDER)

    async def _dl(file_id: str, filename: str) -> str | None:
        safe_name = safe_filename(f"{tg_prefix}{uuid.uuid4().hex[:8]}_{filename}")
        if not safe_name:
            return None
        dest = os.path.join(download_dir, safe_name)
        result = await tc.download_file(bot, file_id, dest)
        if result:
            return os.path.join(download_dir_ref, safe_name)
        return None

    # Photo: get largest resolution
    if message.photo:
        photo = message.photo[-1]
        path = await _dl(photo.file_id, f"photo_{photo.file_unique_id}.jpg")
        if path:
            paths.append(path)

    # Other attachment types: (attr, default_prefix, default_ext)
    _types = [
        ("document",   "file",      None),
        ("audio",      "audio",     ".mp3"),
        ("voice",      "voice",     ".ogg"),
        ("video",      "video",     ".mp4"),
        ("video_note", "videonote", ".mp4"),
    ]
    for attr, prefix, ext in _types:
        obj = getattr(message, attr, None)
        if not obj:
            continue
        fname = getattr(obj, "file_name", None) or f"{prefix}_{obj.file_unique_id}{ext or ''}"
        path = await _dl(obj.file_id, fname)
        if path:
            paths.append(path)

    return paths

# Reply sending (called from process_chain_end extension)

@reply_routing.for_response
async def send_telegram_reply(
    context: AgentContext,
    response_text: str,
    attachments: list[str] | None = None,
    keyboard: list[list[dict]] | None = None,
) -> str | None:
    """Send reply to Telegram user. Returns error string or None on success."""
    bot_name = context.data.get(CTX_TG_BOT)
    if not bot_name:
        return "No Telegram bot configured on context"

    instance = scopes.authorized_bot(context)
    if not instance:
        return "Telegram delivery is disabled or no longer authorized for this chat"

    chat_id = context.data.get(CTX_TG_CHAT_ID)
    if not chat_id:
        return "No chat_id on context"

    reply_to = context.data.get(CTX_TG_REPLY_TO)

    try:
        async with _temp_bot(instance.bot.token, parse_mode="HTML") as reply_bot:
            if attachments:
                for path in attachments:
                    local_path = files.fix_dev_path(path)
                    if tc.is_image_file(local_path):
                        await tc.send_photo(reply_bot, chat_id, local_path, reply_to_message_id=reply_to)
                    elif tc.is_voice_file(local_path):
                        await tc.send_voice(reply_bot, chat_id, local_path, reply_to_message_id=reply_to)
                    elif tc.is_audio_file(local_path):
                        await tc.send_audio(reply_bot, chat_id, local_path, reply_to_message_id=reply_to)
                    elif tc.is_video_file(local_path):
                        await tc.send_video(reply_bot, chat_id, local_path, reply_to_message_id=reply_to)
                    else:
                        await tc.send_file(reply_bot, chat_id, local_path, reply_to_message_id=reply_to)

            if response_text:
                from plugins._telegram_integration.helpers import draft_stream

                parts = tc.split_markdown(response_text)
                for index, part in enumerate(parts):
                    buttons = keyboard if index == len(parts) - 1 else None
                    # A streamed preview becomes the first message
                    if index == 0 and await draft_stream.finalize_response(context, part, buttons):
                        continue
                    html_text = tc.md_to_telegram_html(part)
                    if buttons:
                        sent = await tc.send_text_with_keyboard(reply_bot, chat_id, html_text, buttons, reply_to_message_id=reply_to)
                    else:
                        sent = await tc.send_text(reply_bot, chat_id, html_text, reply_to_message_id=reply_to)
                    if not sent:
                        break  # Later parts would leave a gap in the answer

        return None

    except Exception as e:
        error = format_error(e)
        PrintStyle.error(f"Telegram reply failed: {error}")
        return error

# Helpers

@asynccontextmanager
async def _temp_bot(token: str, **kwargs):
    """Create a temporary Bot, yield it, and ensure the session is closed."""
    bot = Bot(token=token, **kwargs)
    try:
        yield bot
    finally:
        with suppress(Exception):
            await bot.session.close()


async def _send_with_temp_bot(
    token: str,
    chat_id: int,
    text: str,
    parse_mode: str | None = None,
    reply_to_message_id: int | None = None,
):
    """Send text using a temporary Bot to avoid cross-event-loop session issues."""
    async with _temp_bot(token) as bot:
        await tc.send_text(
            bot,
            chat_id,
            text,
            reply_to_message_id=reply_to_message_id,
            parse_mode=parse_mode,
        )


def _start_typing(token: str, chat_id: int) -> threading.Event:
    """Spawn a daemon thread that sends typing every 4s. Returns a stop Event."""
    stop = threading.Event()

    def _run():
        import asyncio

        async def _loop():
            async with _temp_bot(token) as bot:
                while not stop.is_set():
                    await tc.send_typing(bot, chat_id)
                    for _ in range(8):
                        if stop.is_set():
                            return
                        await asyncio.sleep(0.5)

        try:
            asyncio.run(_loop())
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()
    return stop


def _format_user(user) -> str:
    name = user.first_name or ""
    if user.last_name:
        name += f" {user.last_name}"
    if user.username:
        name += f" (@{user.username})"
    return name.strip() or str(user.id)


def _inherit_model_override(ctx: AgentContext):
    """Copy chat_model_override from the most recent sibling context in the same project."""
    project = ctx.get_data("project")
    if not project:
        return
    try:
        from plugins._model_config.helpers.model_config import is_chat_override_allowed
        if not is_chat_override_allowed(ctx.agent0):
            return
    except Exception:
        return
    source = max(
        (c for c in AgentContext.all()
         if c.id != ctx.id and c.get_data("project") == project and c.get_data("chat_model_override")),
        key=lambda c: c.last_message,
        default=None,
    )
    if source:
        ctx.set_data("chat_model_override", source.get_data("chat_model_override"))

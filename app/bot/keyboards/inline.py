"""Inline keyboards. Menu/content keyboards are generated dynamically from the database.

Bot API 9.4: buttons support `style` (primary=blue, success=green, danger=red)
and `icon_custom_emoji_id` (animated Premium emoji icon, shown when the bot
owner has Telegram Premium or a purchased username).
"""
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.core.config import settings
from app.database.models import MenuItem, User

from app.bot import texts
from app.bot.keyboards.reply import BTN_MAIN_MENU

CB_VERIFY = "verify"
CB_MAIN_MENU = "main_menu"
CB_CONTENT_MENU = "content_menu"
CB_HOWTO = "howto"
CB_PROFILE = "profile"
CB_REFERS = "refers"
CB_SUPPORT_START = "support_start"
CB_SUPPORT_CANCEL = "support_cancel"
CB_MENU_ITEM = "menu:"
CB_BACK_CONTENT = "back_content"


def _btn(text: str, *, style: str | None = None, icon: str | None = None, **kwargs) -> InlineKeyboardButton:
    """Button with Bot API 9.4 styling; icon = premium-emoji map key."""
    icon_id = texts.icon(icon) if icon else None
    return InlineKeyboardButton(
        text=text,
        style=style,
        icon_custom_emoji_id=icon_id,
        **kwargs,
    )


def channel_join_keyboard(channels: list[dict] | None = None) -> InlineKeyboardMarkup:
    """Join buttons for every channel that has an invite link, then Verify."""
    rows: list[list[InlineKeyboardButton]] = []
    for ch in channels or []:
        if ch.get("link"):
            label = f"✈️ Join {ch.get('name') or 'Channel'}"
            rows.append([InlineKeyboardButton(text=label, url=ch["link"])])
    if not rows and settings.private_channel_invite_link:
        rows.append(
            [InlineKeyboardButton(text="🔐 Join Private Channel", url=settings.private_channel_invite_link)]
        )
    rows.append([_btn("✅ I've Joined — Verify", style="success", callback_data=CB_VERIFY)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def main_menu_inline() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("Content", style="primary", icon="basket", callback_data=CB_CONTENT_MENU),
                _btn("My Account", style="primary", icon="card", callback_data=CB_PROFILE),
            ],
            [
                _btn("Refers", style="success", icon="gift", callback_data=CB_REFERS),
                _btn("Support", style="success", icon="gear", callback_data=CB_SUPPORT_START),
            ],
            [_btn("How to Use", style="danger", icon="book", callback_data=CB_HOWTO)],
        ]
    )


def content_menu_keyboard(items: list[MenuItem], user: User) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for item in items:
        locked = user.points < item.required_points or (
            item.content is not None and user.points < item.content.required_points
        )
        label = f"{item.emoji or '•'} {item.title}"
        if locked and "🔒" not in label:
            label = f"🔒 {label}"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"{CB_MENU_ITEM}{item.id}")])
    rows.append([_btn("⬅️ Main Menu", style="primary", callback_data=CB_MAIN_MENU)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def locked_content_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("🎁 My Referral Link", style="success", callback_data=CB_REFERS)],
            [_btn("👤 My Profile", style="primary", callback_data=CB_PROFILE)],
            [_btn("⬅️ Back", style="danger", callback_data=CB_CONTENT_MENU)],
        ]
    )


def after_content_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("📚 Content Menu", style="primary", callback_data=CB_BACK_CONTENT),
                _btn(BTN_MAIN_MENU, style="primary", callback_data=CB_MAIN_MENU),
            ]
        ]
    )


def profile_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("🎁 Refer Friends", style="success", callback_data=CB_REFERS)],
            [_btn("⬅️ Back", style="danger", callback_data=CB_MAIN_MENU)],
        ]
    )


def referral_keyboard(referral_link: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    "📤 Share Link",
                    style="success",
                    url=f"https://t.me/share/url?url={referral_link}&text=Join me!",
                )
            ],
            [_btn("⬅️ Back", style="danger", callback_data=CB_MAIN_MENU)],
        ]
    )


def support_cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("❌ Cancel", style="danger", callback_data=CB_SUPPORT_CANCEL)]]
    )


def back_to_main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("⬅️ Main Menu", style="primary", callback_data=CB_MAIN_MENU)]]
    )
